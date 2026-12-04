r"""Run: .venv-airsim\Scripts\python.exe -m drone_bridge.bridge (one worker)."""
import hmac
import json
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from starlette.responses import JSONResponse, Response

from .mav import (
    AirSimCamera, AirSimTruth, AirSimTransport, CAMERA_MAP, CameraUnavailableError, GLITCH,
    IdentityError, MavLink, OperationError, degrees_for_metres,
)

ROOT = Path(__file__).resolve().parents[1]


_ENV_KEYS = (
    'BRIDGE_TOKEN', 'BRIDGE_HOST', 'BRIDGE_PORT',
    'BRIDGE_SCENE_YAW_DEG', 'BRIDGE_SCENE_FOG', 'BRIDGE_SCENE_DUST', 'BRIDGE_SCENE_TOD',
    'BRIDGE_SCENE_TRACES', 'BRIDGE_AIRSIM_SERIALIZE',
    'BRIDGE_SCENE_DRESSING', 'BRIDGE_SCENE_DEBRIS',
)


def settings():
    values = {}
    env = ROOT/'.env'
    if env.exists():
        for line in env.read_text(encoding='utf-8-sig').splitlines():
            key, sep, value = line.partition('=')
            if sep and key.strip() in _ENV_KEYS:
                values[key.strip()] = value.strip().strip('\"\'')
    for key in _ENV_KEYS:
        if key in os.environ:
            values[key] = os.environ[key]
    return values


class Audit:
    def __init__(self, directory, token):
        self.directory, self.token = Path(directory), token
        self.directory.mkdir(parents=True,exist_ok=True)
        self.lock = threading.Lock()

    def __call__(self, **record):
        record['utc'] = datetime.now(timezone.utc).isoformat()
        line = json.dumps(record,default=str,allow_nan=False)
        if self.token:
            line = line.replace(self.token,'[REDACTED]')
        with self.lock:
            path = self.directory/f'bridge-{datetime.now().astimezone():%Y%m%d}.jsonl'
            with path.open('a',encoding='utf-8') as f:
                f.write(line+'\n')


class Service:
    def __init__(self, link, truth, audit, directory, step_period=1, camera=None, scene_cfg=None):
        self.link, self.truth, self.audit = link,truth,audit
        self.camera = camera if camera is not None else AirSimCamera()
        cfg = scene_cfg or {}
        self.scene_yaw_deg = float(cfg.get('yaw_deg', 0.0))
        self.scene_fog = float(cfg.get('fog', 0.08))
        self.scene_dust = float(cfg.get('dust', 0.05))
        self.scene_tod = str(cfg.get('tod', 'on')).strip().lower() not in ('off', '0', 'false', 'no')
        self.scene_dressing = str(cfg.get('dressing', 'off')).strip().lower()
        if self.scene_dressing not in ('off', 'ruin'):
            raise ValueError('BRIDGE_SCENE_DRESSING must be off or ruin')
        self.scene_debris = str(cfg.get('debris', 'off')).strip().lower() in ('on', '1', 'true', 'yes')
        self.stability_flags = dict(
            traces=cfg.get('traces', 'on'),
            serialize=cfg.get('serialize', 'off'),
            dressing=self.scene_dressing,
            debris='on' if self.scene_debris else 'off',
        )
        self.hover_ned = None
        self.first_boot_home_ned = None
        self.op = threading.RLock()
        self.ramp_lock = threading.Lock()
        self.ramp_stop = threading.Event()
        self.ramp_thread = None
        self.active = False
        self.glitch_m = 0.0
        self.ramp_error = None
        self.step_period = step_period
        self.db = sqlite3.connect(Path(directory)/'bridge-state.db',check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, result TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS disturbance (id INTEGER PRIMARY KEY, original REAL NOT NULL)')
        self.db.commit()
        row = self.db.execute('SELECT original FROM disturbance WHERE id=1').fetchone()
        self.original = row[0] if row else None

    def ensure(self):
        self.link.verify_identity()

    def state(self):
        self.ensure()
        s = self.link.snapshot()
        t = self.truth.snapshot()
        if self.first_boot_home_ned is None and isinstance(t.get('true_ned'), list) and len(t['true_ned']) == 3:
            self.first_boot_home_ned = list(t['true_ned'])
        sp = self.truth.scene_points() if hasattr(self.truth, 'scene_points') else {}
        return {k:s[k] for k in ('sitl_ok','mode','armed','relative_alt_m','heading_deg','rc3_override','last_statustext','telemetry_age_s') if k in s} | t | dict(
            glitch_m=self.glitch_m,disturbance_active=self.active,disturbance_error=self.ramp_error,
            heartbeat_age_s=s.get('heartbeat_age_s', s.get('telemetry_age_s')),
            pending_restore=self.original is not None, stability_flags=self.stability_flags,
            scene=dict(corridor_a=sp.get('corridor_a'), corridor_b=sp.get('corridor_b'),
                       ew_center=sp.get('ew_center'), ew_radius_m=sp.get('ew_radius_m'),
                       hover_ned=self.hover_ned, first_boot_home_ned=self.first_boot_home_ned))

    def mode(self, mode, proposal_id):
        with self.op:
            self.ensure()
            row = self.db.execute('SELECT result FROM proposals WHERE id=?',(proposal_id,)).fetchone()
            if row:
                self.audit(event='mode_idempotent',proposal_id=proposal_id)
                result = json.loads(row[0])
                if not result['sent']:
                    raise IdentityError(result['error'])
                return result
            # Reserve BEFORE dispatch: a crash never permits a duplicate command.
            pending = dict(sent=True,ack_result=None,ack_ms=None,observed_mode=None,
                           observed_ms=None,error='previous dispatch incomplete; outcome unknown')
            self.db.execute('INSERT INTO proposals VALUES (?,?)',(proposal_id,json.dumps(pending)))
            self.db.commit()
            try:
                result = self.link.set_mode(mode,proposal_id)
            except IdentityError:
                result = dict(pending,sent=False,error='SITL identity unavailable before dispatch')
            except Exception as exc:
                result = dict(pending,error=str(exc))
            self.db.execute('UPDATE proposals SET result=? WHERE id=?',(json.dumps(result),proposal_id))
            self.db.commit()
            self.audit(event='mode_result',proposal_id=proposal_id,mode=mode,result=result)
            if not result['sent']:
                raise IdentityError(result['error'])
            return result

    def disturbance_start(self, run_id, scenario_id):
        with self.op:
            self.ensure()
            if self.active:
                return dict(ok=True,already=True)
            if self.original is not None:
                return dict(ok=False,error='restore previous disturbance before restarting')
            original = self.link.get_param(GLITCH)
            self.db.execute('INSERT OR REPLACE INTO disturbance VALUES (1,?)',(original,))
            self.db.commit()
            self.original = original
            self.active, self.ramp_error = True,None
            self.ramp_stop.clear()
            self.audit(event='disturbance_started',run_id=run_id,scenario_id=scenario_id,original=original)
            if hasattr(self.truth, 'set_ew_ring'):
                try:
                    anchor = self.hover_ned or self.truth.snapshot()['true_ned']
                    self.truth.set_ew_ring(anchor, self.scene_yaw_deg)
                except Exception:
                    pass
            self.ramp_thread = threading.Thread(target=self._ramp,name='gps-ramp',daemon=True)
            self.ramp_thread.start()
            return dict(ok=True,error=None)

    def _ramp(self):
        try:
            for step in range(1,31):
                if self.ramp_stop.wait(self.step_period):
                    return
                with self.ramp_lock:
                    if self.ramp_stop.is_set():
                        return
                    value = self.original+degrees_for_metres(step*0.5)
                    self.link.set_param(GLITCH,value)
                    self.glitch_m = step*0.5
                    self.audit(event='disturbance_step',metres=self.glitch_m,parameter_degrees=value)
            self.audit(event='disturbance_holding',metres=self.glitch_m)
        except Exception as exc:
            self.ramp_error = str(exc)
            self.active = False
            self.audit(event='disturbance_error',error=self.ramp_error)

    def disturbance_stop(self):
        with self.op:
            self.ensure()
            self.ramp_stop.set()
            if self.ramp_thread:
                self.ramp_thread.join(8)
                if self.ramp_thread.is_alive():
                    return dict(ok=False,restored=False)
            with self.ramp_lock:
                if self.original is not None:
                    try:
                        self.link.set_param(GLITCH,self.original)
                    except Exception as exc:
                        self.ramp_error = str(exc)
                        return dict(ok=False,restored=False)
                    self.db.execute('DELETE FROM disturbance WHERE id=1')
                    self.db.commit()
                    self.original = None
                self.active, self.glitch_m = False,0.0
                if hasattr(self.truth, 'clear_ew_ring'):
                    self.truth.clear_ew_ring()
                self.audit(event='disturbance_restored')
                return dict(ok=True,restored=True)

    @staticmethod
    def accepted(result):
        if result.get('ack_result') != 0:
            raise OperationError(result.get('error') or 'command not accepted')
        return result

    def prepare(self):
        with self.op:
            self.ensure()
            self.truth.snapshot()  # require finite fresh sensing BEFORE arm
            s = self.link.snapshot()
            if s['armed']:
                if s['mode']=='LOITER' and abs((s['relative_alt_m'] or 0)-20)<=1:
                    return dict(ok=True,already=True,state=self.state())
                raise OperationError('already armed; operator must reset before prepare')
            self.truth.flush()
            guided = self.accepted(self.link.set_mode('GUIDED'))
            if guided['observed_mode'] != 'GUIDED':
                raise OperationError('GUIDED heartbeat not observed')
            self.accepted(self.link.arm())  # normal arm once; NEVER force/retry bypass
            deadline = time.perf_counter()+15
            while not self.link.snapshot()['armed']:
                if time.perf_counter()>deadline:
                    raise OperationError('armed heartbeat timeout')
                time.sleep(0.1)
            self.accepted(self.link.takeoff())
            deadline = time.perf_counter()+60
            while True:
                s = self.link.snapshot()
                if s['telemetry_age_s'] is not None and s['telemetry_age_s']<3 and abs((s['relative_alt_m'] or 0)-20)<=1:
                    break
                if time.perf_counter()>deadline:
                    raise OperationError('20 m takeoff timeout')
                time.sleep(0.2)
            # Cosmetic heading alignment in GUIDED before switching to LOITER.
            if hasattr(self.link, 'set_yaw'):
                target_yaw = self.scene_yaw_deg % 360.0
                self.accepted(self.link.set_yaw(target_yaw))
                yaw_deadline = time.perf_counter()+15
                while time.perf_counter()<yaw_deadline:
                    hdg = self.link.snapshot().get('heading_deg')
                    if hdg is None:
                        break
                    diff = abs(((hdg - target_yaw + 180.0) % 360.0) - 180.0)
                    if diff <= 5.0:
                        break
                    time.sleep(0.2)
            loiter = self.accepted(self.link.set_mode('LOITER'))
            if loiter['observed_mode'] != 'LOITER':
                raise OperationError('LOITER heartbeat not observed')
            st = self.state()
            self.hover_ned = st.get('true_ned')
            self.truth.flush()
            if self.hover_ned and hasattr(self.truth, 'set_corridor'):
                self.truth.set_corridor(self.hover_ned, self.scene_yaw_deg)
            if hasattr(self.truth, 'apply_scene_cosmetics'):
                if self.scene_dressing != 'off' or self.scene_debris:
                    self.truth.apply_scene_cosmetics(
                        self.scene_tod, self.scene_fog, self.scene_dust,
                        dressing=self.scene_dressing, debris=self.scene_debris,
                        hover_ned=self.hover_ned, corridor_yaw_deg=self.scene_yaw_deg,
                    )
                else:
                    self.truth.apply_scene_cosmetics(self.scene_tod, self.scene_fog, self.scene_dust)
            return dict(ok=True,state=st)

    def reset(self):
        with self.op:
            self.ensure()
            restored = self.disturbance_stop()
            self.link.set_rc3(False)
            if self.link.snapshot()['armed']:
                self.accepted(self.link.set_mode('LAND'))
            deadline = time.perf_counter()+60
            while self.link.snapshot()['armed']:
                if time.perf_counter()>deadline:
                    raise OperationError('disarm timeout; no force-disarm attempted')
                time.sleep(0.25)
            self.hover_ned = None
            if hasattr(self.truth, 'reset_scene_cosmetics'):
                self.truth.reset_scene_cosmetics()
            return dict(ok=restored['ok'],restored=restored['restored'],armed=False)

    def camera_frame(self, name):
        if name not in CAMERA_MAP:
            raise HTTPException(404, f'unknown camera {name}')
        return self.camera.get_frame(name, self)

    def close(self):
        self.ramp_stop.set()
        try:
            if self.original is not None:
                self.disturbance_stop()
        except Exception:
            pass  # pending original remains on disk for next operator reset
        self.camera.close()
        self.truth.close()
        self.link.close()
        if self.ramp_thread:
            self.ramp_thread.join(8)
        self.db.close()


class TokenAuditMiddleware:
    def __init__(self, app, owner):
        self.app, self.owner = app,owner

    async def __call__(self, scope, receive, send):
        if scope['type']!='http':
            return await self.app(scope,receive,send)
        audit = self.owner.state.audit
        token = self.owner.state.token
        supplied = dict(scope.get('headers',[])).get(b'x-bridge-token',b'')
        if not hmac.compare_digest(supplied,token.encode()):
            audit(event='http',method=scope['method'],path=scope['path'],status=401,
                  request=None,result={'detail':'bridge token required'})
            return await JSONResponse({'detail':'bridge token required'},401)(scope,receive,send)
        request, response = bytearray(),bytearray()
        status = 500
        async def recv():
            m = await receive()
            if m['type']=='http.request' and len(request)<65536:
                request.extend(m.get('body',b'')[:65536-len(request)])
            return m
        async def emit(m):
            nonlocal status
            if m['type']=='http.response.start':
                status = m['status']
            elif m['type']=='http.response.body' and len(response)<65536:
                response.extend(m.get('body',b'')[:65536-len(response)])
            await send(m)
        def decode(value):
            try:
                return json.loads(value) if value else None
            except ValueError:
                return '[non-JSON or truncated]'
        try:
            await self.app(scope,recv,emit)
        finally:
            audit(event='http',method=scope['method'],path=scope['path'],status=status,
                  request=decode(request),result=decode(response))


class ModeRequest(BaseModel):
    mode: str = ''
    proposal_id: str = ''


class DisturbanceRequest(BaseModel):
    run_id: str
    scenario_id: str


def create_app(link=None, truth=None, token=None, log_dir=None, step_period=1, camera=None, scene_cfg=None):
    @asynccontextmanager
    async def lifespan(app):
        config = settings()
        key = token if token is not None else config.get('BRIDGE_TOKEN','')
        if not key:
            raise RuntimeError('BRIDGE_TOKEN must be set; refusing to start')
        directory = Path(log_dir or ROOT/'logs')
        audit = Audit(directory,key)
        live = link if link is not None else MavLink(audit)
        scfg = scene_cfg if scene_cfg is not None else {
            'yaw_deg': config.get('BRIDGE_SCENE_YAW_DEG', 0),
            'fog': config.get('BRIDGE_SCENE_FOG', 0.08),
            'dust': config.get('BRIDGE_SCENE_DUST', 0.05),
            'tod': config.get('BRIDGE_SCENE_TOD', 'on'),
            'traces': config.get('BRIDGE_SCENE_TRACES', 'on'),
            'serialize': config.get('BRIDGE_AIRSIM_SERIALIZE', 'off'),
            'dressing': config.get('BRIDGE_SCENE_DRESSING', 'off'),
            'debris': config.get('BRIDGE_SCENE_DEBRIS', 'off'),
        }
        if scfg.get('serialize', 'off') not in ('on', 'off'):
            raise ValueError('BRIDGE_AIRSIM_SERIALIZE must be on or off')
        transport = AirSimTransport(scfg.get('serialize', 'off') == 'on', audit)
        sensing = truth if truth is not None else AirSimTruth(live, transport, scfg.get('traces', 'on'))
        imaging = camera if camera is not None else AirSimCamera(transport=transport)
        app.state.token, app.state.audit = key,audit
        app.state.service = Service(live,sensing,audit,directory,step_period,camera=imaging,scene_cfg=scfg)
        live.start()
        sensing.start()
        try:
            yield
        finally:
            app.state.service.close()

    app = FastAPI(title='drone-bridge (SITL only)',lifespan=lifespan)
    app.add_middleware(TokenAuditMiddleware,owner=app)

    @app.exception_handler(IdentityError)
    async def identity_error(request, exc):
        return JSONResponse({'detail':str(exc)},503)

    @app.exception_handler(CameraUnavailableError)
    async def camera_error(request, exc):
        return JSONResponse({'detail':str(exc)},503)

    @app.exception_handler(OperationError)
    async def operation_error(request, exc):
        return JSONResponse({'error':str(exc),'last_statustext':app.state.service.link.snapshot()['last_statustext']},409)

    @app.post('/mode')
    def mode(req: ModeRequest):
        if req.mode not in ('ALT_HOLD','LAND'):
            raise HTTPException(400,'only ALT_HOLD and LAND are allowed')
        if not req.proposal_id.strip() or len(req.proposal_id)>200:
            raise HTTPException(400,'proposal_id required (maximum 200 characters)')
        return app.state.service.mode(req.mode,req.proposal_id)

    @app.get('/state')
    def state():
        return app.state.service.state()

    @app.post('/disturbance/start')
    def start(req: DisturbanceRequest):
        return app.state.service.disturbance_start(req.run_id,req.scenario_id)

    @app.post('/disturbance/stop')
    def stop():
        return app.state.service.disturbance_stop()

    @app.post('/prepare')
    def prepare():
        return app.state.service.prepare()

    @app.post('/reset')
    def reset():
        return app.state.service.reset()

    @app.get('/camera/{name}')
    def camera_png(name: str):
        png, _ = app.state.service.camera_frame(name)
        return Response(content=png, media_type='image/png', headers={'Cache-Control': 'no-store'})

    @app.get('/camera/{name}/frame')
    def camera_frame(name: str):
        png, meta = app.state.service.camera_frame(name)
        meta_json = json.dumps(meta, separators=(',', ':'))
        return Response(
            content=png,
            media_type='image/png',
            headers={
                'Cache-Control': 'no-store',
                'X-Frame-Meta': meta_json,
                'Access-Control-Expose-Headers': 'X-Frame-Meta',
            },
        )

    return app


app = create_app()

if __name__=='__main__':
    import uvicorn
    config = settings()
    if not config.get('BRIDGE_TOKEN'):
        raise SystemExit('BRIDGE_TOKEN must be set; refusing to start')
    uvicorn.run(app,host=config.get('BRIDGE_HOST','127.0.0.1'),port=int(config.get('BRIDGE_PORT',8700)),workers=1)
