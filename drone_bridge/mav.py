"""One MAVLink reader; serialized sends. No arbitrary parameter/flight API."""
import json
import math
import struct
import threading
import time
import itertools
from contextlib import nullcontext
from collections import deque
from pathlib import Path


GLITCH = 'SIM_GPS1_GLTCH_X'
CAMERA_MAP = {'overview': 'overview', 'chase': 'chase', 'front': '0'}
EXTERNAL_CAMERAS = {'overview'}


class AirSimTransport:
    """Optional shared RPC serialization; method-only forensic audit, never arguments."""
    def __init__(self, serialize=False, audit=lambda **kw: None):
        self.serialize = bool(serialize)
        self.lock = threading.RLock()
        self.audit = audit
        self.ids = itertools.count(1)

    def wrap(self, client, role):
        transport = self

        class Client:
            def __getattr__(self, name):
                value = getattr(client, name)
                if not callable(value):
                    return value

                def invoke(*args, **kwargs):
                    with transport.lock if transport.serialize else nullcontext():
                        ident = next(transport.ids)
                        start = time.perf_counter()
                        points = len(args[0]) if name == 'simPlotLineStrip' and args else None
                        transport.audit(event='airsim_rpc_begin', rpc_id=ident, role=role,
                                        method=name, points=points)
                        outcome = 'ok'
                        try:
                            return value(*args, **kwargs)
                        except Exception as exc:
                            outcome = type(exc).__name__
                            raise
                        finally:
                            transport.audit(event='airsim_rpc_end', rpc_id=ident, role=role,
                                            method=name, outcome=outcome,
                                            duration_ms=(time.perf_counter()-start)*1000)
                return invoke
        return Client()


class IdentityError(RuntimeError):
    pass


class OperationError(RuntimeError):
    pass


class CameraUnavailableError(RuntimeError):
    pass


def degrees_for_metres(metres):
    return math.degrees(metres / 6378137)


class MavLink:
    def __init__(self, audit=lambda **kw: None):
        from pymavlink import mavutil
        self.util = mavutil
        self.wire = mavutil.mavlink_connection('udpin:0.0.0.0:14550', source_system=255)
        self.audit = audit
        self.lock = threading.RLock()
        self.cv = threading.Condition()
        self.latest = {}
        self.acks, self.params = deque(maxlen=200), deque(maxlen=3000)
        self.status = deque(maxlen=20)
        self.stop_event = threading.Event()
        self.rc3_override = False
        self.last_rc = 0.0
        self.thread = threading.Thread(target=self._read, name='mav-reader', daemon=True)
        self.keeper = threading.Thread(target=self._keeper, name='rc-keeper', daemon=True)

    def start(self):
        self.thread.start()
        self.keeper.start()

    def close(self):
        try:
            if self.rc3_override:
                self.set_rc3(False)
        except IdentityError:
            pass
        self.stop_event.set()
        self.thread.join(3)
        self.keeper.join(3)
        self.wire.close()

    def verify_identity(self):
        with self.cv:
            now = time.perf_counter()
            h = self.latest.get('HEARTBEAT')
            v = self.latest.get('AUTOPILOT_VERSION')
            if (not h or not v or now-h[0] > 3 or now-v[0] > 15
                    or v[1].vendor_id != 0 or v[1].product_id != 0):
                raise IdentityError('fresh SITL identity required (vendor_id=0, product_id=0); '
                    f'heartbeat_age_s={now-h[0] if h else None}, version_age_s={now-v[0] if v else None}')
            return True

    def _read(self):
        # This is deliberately the ONLY recv_match call in the entire bridge.
        last_identity, last_stream = 0.0, 0.0
        while not self.stop_event.is_set():
            try:
                msg = self.wire.recv_match(blocking=True, timeout=0.1)
                now = time.perf_counter()
                if msg and msg.get_srcSystem() == self.wire.target_system:
                    kind = msg.get_type()
                    if kind == 'HEARTBEAT' and msg.type == self.util.mavlink.MAV_TYPE_GCS:
                        continue
                    with self.cv:
                        if kind in ('HEARTBEAT','AUTOPILOT_VERSION','GLOBAL_POSITION_INT','GPS_RAW_INT','RC_CHANNELS'):
                            self.latest[kind] = (now, msg)
                        elif kind == 'COMMAND_ACK':
                            self.acks.append((now, msg))
                        elif kind == 'PARAM_VALUE':
                            self.params.append((now, msg))
                        elif kind == 'STATUSTEXT':
                            self.status.append(str(msg.text))
                        self.cv.notify_all()
                # Identity discovery is read-only and necessarily precedes verification.
                # Never block the reader behind a command waiting for this same reader.
                if self.wire.target_system and self.lock.acquire(blocking=False):
                    try:
                        if now-last_identity > 5:
                            self.wire.mav.command_long_send(self.wire.target_system, self.wire.target_component,
                                self.util.mavlink.MAV_CMD_REQUEST_MESSAGE, 0,
                                self.util.mavlink.MAVLINK_MSG_ID_AUTOPILOT_VERSION,0,0,0,0,0,0)
                            last_identity = now
                        if now-last_stream > 5:
                            try:
                                self.verify_identity()
                            except IdentityError:
                                continue
                            self.wire.mav.request_data_stream_send(self.wire.target_system,self.wire.target_component,
                                self.util.mavlink.MAV_DATA_STREAM_ALL,5,1)
                            last_stream = now
                    finally:
                        self.lock.release()
            except Exception as exc:
                self.audit(event='reader_error', error=type(exc).__name__)
                self.stop_event.wait(0.5)

    def snapshot(self):
        with self.cv:
            now = time.perf_counter()
            h = self.latest.get('HEARTBEAT')
            g = self.latest.get('GLOBAL_POSITION_INT')
            try:
                ok = self.verify_identity()
            except IdentityError:
                ok = False
            names = {v:k for k,v in (self.wire.mode_mapping() or {}).items()}
            hdg = getattr(g[1], 'hdg', 65535) if g else 65535
            return dict(sitl_ok=ok, mode=names.get(h[1].custom_mode) if h else None,
                armed=bool(h[1].base_mode & 128) if h else False,
                relative_alt_m=g[1].relative_alt/1000 if g else None,
                lat=g[1].lat/1e7 if g else None, lon=g[1].lon/1e7 if g else None,
                heading_deg=hdg/100.0 if hdg != 65535 else None,
                heartbeat_age_s=now-h[0] if h else None,
                telemetry_age_s=max(now-h[0],now-g[0]) if h and g else None,
                rc3_override=self.rc3_override, last_statustext=list(self.status))

    def _rc_tick(self):
        if self.rc3_override and self.snapshot()['mode'] in ('LOITER','ALT_HOLD'):
            if time.perf_counter()-self.last_rc >= 0.5:
                self.verify_identity()
                self._send_rc(1500)

    def _keeper(self):
        while not self.stop_event.wait(0.1):
            if self.lock.acquire(blocking=False):
                try:
                    self._rc_tick()
                except IdentityError:
                    pass
                finally:
                    self.lock.release()

    def _send_rc(self, value):
        self.wire.mav.rc_channels_override_send(self.wire.target_system,self.wire.target_component,
            65535,65535,value,65535,65535,65535,65535,65535)
        self.last_rc = time.perf_counter()

    def set_rc3(self, enabled):
        with self.lock:
            self.verify_identity()
            self.rc3_override = enabled
            self._send_rc(1500 if enabled else 0)
            self.audit(event='rc3_override', value=1500 if enabled else 0)

    def _wait(self, predicate, timeout):
        end = time.perf_counter()+timeout
        while True:
            with self.cv:
                result = predicate()
                if result is not None:
                    return result
                left = end-time.perf_counter()
                if left <= 0:
                    return None
                self.cv.wait(min(left,0.1))
            # Keep neutral throttle even while the command owner holds the lock.
            self._rc_tick()

    def command(self, command, values, mode=None, operation_id='operator'):
        with self.lock:
            self.verify_identity()
            start = time.perf_counter()
            self.wire.mav.command_long_send(self.wire.target_system,self.wire.target_component,
                command,0,*(list(values)+[0]*(7-len(values))))
            self.audit(event='mav_command_sent', command=command, mode=mode, operation_id=operation_id)
            result = dict(sent=True, ack_result=None, ack_ms=None, observed_mode=None,observed_ms=None,error=None)
            try:
                ack = self._wait(lambda: next(((t,x) for t,x in self.acks
                    if t>=start and x.command==command),None),3)
                if ack:
                    result.update(ack_result=int(ack[1].result),ack_ms=(ack[0]-start)*1000)
                else:
                    result['error'] = 'ack timeout'
                if mode:
                    target = self.wire.mode_mapping()[mode]
                    def observed():
                        h = self.latest.get('HEARTBEAT')
                        return h if h and h[0]>=start and h[1].custom_mode==target else None
                    h = self._wait(observed,3)
                    if h:
                        result.update(observed_mode=mode,observed_ms=(h[0]-start)*1000)
                if ack and ack[1].result != 0:
                    with self.cv:
                        self.cv.wait(0.4)  # status text can follow the ACK
                    result['error'] = '; '.join(self.snapshot()['last_statustext'][-8:]) or 'command rejected'
                return result
            except Exception as exc:
                # Once sent, never turn uncertainty into a pre-dispatch 503.
                result['error'] = str(exc)
                return result

    def set_mode(self, mode, operation_id='operator'):
        with self.lock:
            self.verify_identity()
            if mode in ('ALT_HOLD','LOITER'):
                self.set_rc3(True)
            elif mode == 'LAND':
                self.set_rc3(False)  # before COMMAND_LONG, serialized with keeper
            return self.command(self.util.mavlink.MAV_CMD_DO_SET_MODE,
                [self.util.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,self.wire.mode_mapping()[mode]],
                mode,operation_id)

    def get_param(self, name):
        if name != GLITCH:
            raise OperationError('parameter not allowed')
        with self.lock:
            self.verify_identity()
            start = time.perf_counter()
            self.wire.mav.param_request_read_send(self.wire.target_system,self.wire.target_component,name.encode(),-1)
            found = self._wait(lambda: next((x.param_value for t,x in self.params
                if t>=start and x.param_id==name),None),3)
            if found is None:
                raise OperationError('parameter read timeout')
            return float(found)

    def set_param(self, name, value):
        if name != GLITCH or not math.isfinite(value):
            raise OperationError('parameter not allowed')
        with self.lock:
            self.verify_identity()
            start = time.perf_counter()
            self.wire.mav.param_set_send(self.wire.target_system,self.wire.target_component,name.encode(),
                value,self.util.mavlink.MAV_PARAM_TYPE_REAL32)
            found = self._wait(lambda: next((x for t,x in self.params if t>=start and x.param_id==name
                and math.isclose(x.param_value,value,rel_tol=1e-5,abs_tol=1e-9)),None),3)
            if found is None:
                raise OperationError('parameter confirmation timeout')
            self.audit(event='parameter_confirmed', name=name, value=float(found.param_value))

    def arm(self):
        return self.command(self.util.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,[1])

    def takeoff(self):
        return self.command(self.util.mavlink.MAV_CMD_NAV_TAKEOFF,[0,0,0,0,0,0,20])

    def set_yaw(self, heading_deg):
        return self.command(self.util.mavlink.MAV_CMD_CONDITION_YAW,[float(heading_deg)%360.0,30.0,0,0,0,0,0])


class AirSimTruth:
    """All AirSim RPCs live on this one thread; never used for flight control."""
    def __init__(self, link, transport=None, traces='on'):
        self.link = link
        if traces not in ('on', 'throttled', 'off'):
            raise ValueError('BRIDGE_SCENE_TRACES must be on, throttled or off')
        self.transport = transport or AirSimTransport()
        self.traces_mode = traces
        self._last_trace_redraw = float('-inf')
        self.stop_event, self.flush_event = threading.Event(), threading.Event()
        self.wake_event = threading.Event()
        self.lock = threading.Lock()
        self.value = None
        self.ground_z = None
        self.corridor_a = None
        self.corridor_b = None
        self.ew_center = None
        self.ew_radius_m = None
        self._scene_ops = deque()
        self._traces = deque(maxlen=60 if traces == 'throttled' else 500)
        self._spawned_debris = []
        self.thread = threading.Thread(target=self._run,name='airsim-truth',daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop_event.set()
        self.wake_event.set()
        self.thread.join(5)

    def flush(self):
        self.flush_event.set()
        self.wake_event.set()

    def scene_points(self):
        with self.lock:
            return dict(
                corridor_a=list(self.corridor_a) if self.corridor_a is not None else None,
                corridor_b=list(self.corridor_b) if self.corridor_b is not None else None,
                ew_center=list(self.ew_center) if self.ew_center is not None else None,
                ew_radius_m=self.ew_radius_m,
            )

    TRACE_THICKNESS = 10

    def set_corridor(self, hover_ned, heading_deg, length_m=150.0):
        rad = math.radians(float(heading_deg))
        with self.lock:
            gz = self.ground_z if self.ground_z is not None else float(hover_ned[2]) + 20.0
            z = float(gz) - 0.3  # ground level + 0.3 m (NED: -Z is up)
            a = [float(hover_ned[0]), float(hover_ned[1]), z]
            b = [a[0] + length_m * math.cos(rad), a[1] + length_m * math.sin(rad), z]
            self.corridor_a, self.corridor_b = a, b
            self._scene_ops.append(('corridor', a, b))
        self.wake_event.set()

    def set_ew_ring(self, hover_ned, heading_deg, radius_m=25.0, ahead_m=40.0):
        rad = math.radians(float(heading_deg))
        with self.lock:
            gz = self.ground_z if self.ground_z is not None else float(hover_ned[2]) + 20.0
            center = [float(hover_ned[0]) + ahead_m * math.cos(rad),
                      float(hover_ned[1]) + ahead_m * math.sin(rad), float(gz)]
            self.ew_center, self.ew_radius_m = center, float(radius_m)
            self._scene_ops.append(('ew_ring', center, float(radius_m)))
        self.wake_event.set()

    def clear_ew_ring(self):
        with self.lock:
            self.ew_center, self.ew_radius_m = None, None
            self._scene_ops.append(('clear_ew_ring',))
        self.wake_event.set()

    def apply_scene_cosmetics(self, tod_on=True, fog=0.08, dust=0.05,
                              dressing='off', debris=False, hover_ned=None, corridor_yaw_deg=0.0):
        with self.lock:
            self._scene_ops.append((
                'cosmetics_on', bool(tod_on), float(fog), float(dust),
                str(dressing).strip().lower(), bool(debris),
                list(hover_ned) if hover_ned is not None else None,
                float(corridor_yaw_deg),
            ))
        self.wake_event.set()

    def reset_scene_cosmetics(self):
        with self.lock:
            self.corridor_a = self.corridor_b = None
            self.ew_center = self.ew_radius_m = None
            self._traces.clear()
            self._scene_ops.append(('cosmetics_off',))
        self.wake_event.set()

    def snapshot(self):
        with self.lock:
            if not self.value or time.perf_counter()-self.value[0]>4:
                raise OperationError('fresh AirSim ground truth unavailable')
            return dict(self.value[1])

    @staticmethod
    def _plot_corridor(client, airsim, a, b):
        client.simPlotLineStrip([airsim.Vector3r(*a), airsim.Vector3r(*b)],
                                [0.02, 0.65, 0.35, 1.0], 25, is_persistent=True)

    @staticmethod
    def _plot_ew_ring(client, airsim, center, radius_m, segments=48):
        pts = []
        for i in range(segments + 1):
            ang = 2.0 * math.pi * i / segments
            pts.append(airsim.Vector3r(center[0] + radius_m * math.cos(ang),
                                       center[1] + radius_m * math.sin(ang), center[2]))
        client.simPlotLineStrip(pts, [0.85, 0.14, 0.09, 1.0], 22, is_persistent=True)

    def _drain_scene_ops(self, client, airsim):
        while True:
            with self.lock:
                if not self._scene_ops:
                    return
                op = self._scene_ops.popleft()
                corridor = (self.corridor_a, self.corridor_b)
                traces = list(self._traces)
            kind = op[0]
            if kind == 'corridor':
                self._plot_corridor(client, airsim, op[1], op[2])
            elif kind == 'ew_ring':
                self._plot_ew_ring(client, airsim, op[1], op[2])
            elif kind == 'clear_ew_ring':
                if self.traces_mode == 'throttled':
                    # The bounded scene is replaced by the next <=1 Hz redraw.
                    continue
                client.simFlushPersistentMarkers()
                if corridor[0] and corridor[1]:
                    self._plot_corridor(client, airsim, corridor[0], corridor[1])
                for t0, t1, r0, r1 in traces if self.traces_mode == 'on' else ():
                    client.simPlotLineStrip([airsim.Vector3r(*t0), airsim.Vector3r(*t1)],
                                            [1, 0, 0, 1], self.TRACE_THICKNESS, is_persistent=True)
                    client.simPlotLineStrip([airsim.Vector3r(*r0), airsim.Vector3r(*r1)],
                                            [0, 0.5, 1, 1], self.TRACE_THICKNESS, is_persistent=True)
            elif kind == 'cosmetics_on':
                tod_on, fog, dust = op[1], op[2], op[3]
                dressing = op[4] if len(op) > 4 else 'off'
                debris = op[5] if len(op) > 5 else False
                hover_ned = op[6] if len(op) > 6 else None
                corridor_yaw_deg = op[7] if len(op) > 7 else 0.0
                if dressing == 'ruin':
                    # Part 4a: overcast dusk + dust/fog tuned to pass overview luminance/contrast gate
                    client.simSetTimeOfDay(True, start_datetime='2025-09-17 18:15:00',
                                           is_start_datetime_dst=False, celestial_clock_speed=1,
                                           update_interval_secs=60, move_sun=False)
                    client.simEnableWeather(True)
                    client.simSetWeatherParameter(airsim.WeatherParameter.Fog, 0.06)
                    client.simSetWeatherParameter(airsim.WeatherParameter.Dust, 0.20)
                    # Part 4b: re-texture 10 objects visible in the overview frame (once in /prepare)
                    assets_dir = Path(__file__).resolve().parents[1] / 'm8_out' / 'scene_assets'
                    tex_map = [
                        ('BP_FerrisWheel_2601', 'rusted_metal.png'),
                        ('SM_Ferris_Buttom_Prefab_Broken_8', 'soot_metal.png'),
                        ('SM_CarouselA_2', 'rusted_metal.png'),
                        ('BP_DaisyTop_Rotating_536', 'soot_metal.png'),
                        ('BP_Boats_10021', 'charred_wood.png'),
                        ('SM_FenceLargeCircle_36', 'cracked_concrete.png'),
                        ('SM_DaisyStage_2', 'cracked_concrete.png'),
                        ('SM_Fence2', 'rusted_metal.png'),
                        ('SM_Asphalt_Plane2', 'scorched_earth.png'),
                        ('SM_Asphalt_Plane3', 'scorched_earth.png'),
                        ('SM_Asphalt_Plane4', 'scorched_earth.png'),
                    ]
                    if hasattr(client, 'simSetObjectMaterialFromTexture'):
                        for obj_name, tex_file in tex_map:
                            tpath = assets_dir / tex_file
                            if tpath.exists():
                                try:
                                    client.simSetObjectMaterialFromTexture(obj_name, str(tpath.resolve()))
                                except Exception:
                                    pass
                    # Part 4c: seeded debris >= 15 m from hover & outside 10 m-wide corridor (physics off)
                    if debris and hasattr(client, 'simSpawnObject'):
                        import random as _rnd
                        rng = _rnd.Random(8025)
                        hx = float(hover_ned[0]) if hover_ned else 0.0
                        hy = float(hover_ned[1]) if hover_ned else 0.0
                        gz = float(self.ground_z) if self.ground_z is not None else (float(hover_ned[2]) + 20.0 if hover_ned else 3.2)
                        rad = math.radians(corridor_yaw_deg)
                        ux, uy = math.cos(rad), math.sin(rad)
                        debris_assets = [
                            'SM_Wood_Plank_01', 'SM_Wood_Plank_02', 'SM_Wood_Plank_03',
                            'SM_Asphalt_Broken_02', 'SM_Fence', 'SM_FencePole', 'SM_SupportPole',
                        ]
                        spawned = 0
                        attempts = 0
                        while spawned < 14 and attempts < 120:
                            attempts += 1
                            x = hx + rng.uniform(-10.0, 55.0)
                            y = hy + rng.uniform(-28.0, 28.0)
                            dx, dy = x - hx, y - hy
                            if math.hypot(dx, dy) < 15.0:
                                continue
                            # Perpendicular distance to corridor centerline (must be outside 10 m wide -> >= 6 m)
                            perp = abs(dx * (-uy) + dy * ux)
                            if perp < 6.0:
                                continue
                            asset = debris_assets[spawned % len(debris_assets)]
                            yaw_r = rng.uniform(0, 2 * math.pi)
                            pose = airsim.Pose(
                                airsim.Vector3r(x, y, gz),
                                airsim.Quaternionr(0.0, 0.0, math.sin(yaw_r / 2.0), math.cos(yaw_r / 2.0)),
                            )
                            scale = airsim.Vector3r(1.0, 1.0, 1.0)
                            try:
                                name = client.simSpawnObject(f'm8v_debris_{spawned}', asset, pose, scale, physics_enabled=False)
                                if name:
                                    self._spawned_debris.append(name)
                                    spawned += 1
                            except Exception:
                                pass
                else:
                    if tod_on:
                        client.simSetTimeOfDay(True, start_datetime='2025-09-17 16:45:00',
                                               is_start_datetime_dst=False, celestial_clock_speed=1,
                                               update_interval_secs=60, move_sun=True)
                    client.simEnableWeather(True)
                    client.simSetWeatherParameter(airsim.WeatherParameter.Fog, fog)
                    client.simSetWeatherParameter(airsim.WeatherParameter.Dust, dust)
            elif kind == 'cosmetics_off':
                if self._spawned_debris and hasattr(client, 'simDestroyObject'):
                    for name in list(self._spawned_debris):
                        try:
                            client.simDestroyObject(name)
                        except Exception:
                            pass
                    self._spawned_debris.clear()
                client.simEnableWeather(False)
                client.simSetTimeOfDay(False)
                client.simFlushPersistentMarkers()

    def _render_traces(self, client, airsim, previous, true, reported):
        if self.traces_mode == 'off':
            return
        if previous:
            if self.traces_mode == 'on':
                client.simPlotLineStrip([airsim.Vector3r(*previous[0]), airsim.Vector3r(*true)],
                                       [1, 0, 0, 1], self.TRACE_THICKNESS, is_persistent=True)
                client.simPlotLineStrip([airsim.Vector3r(*previous[1]), airsim.Vector3r(*reported)],
                                       [0, 0.5, 1, 1], self.TRACE_THICKNESS, is_persistent=True)
            with self.lock:
                self._traces.append((previous[0], true, previous[1], reported))
        now = time.perf_counter()
        if self.traces_mode != 'throttled' or now-self._last_trace_redraw < 1:
            return
        self._last_trace_redraw = now
        with self.lock:
            traces = list(self._traces)
            corridor = (self.corridor_a, self.corridor_b)
            center, radius = self.ew_center, self.ew_radius_m
        client.simFlushPersistentMarkers()
        if corridor[0] and corridor[1]:
            self._plot_corridor(client, airsim, *corridor)
        if center is not None:
            self._plot_ew_ring(client, airsim, center, radius)
        if traces:
            for first, last, color in [(0, 1, [1, 0, 0, 1]), (2, 3, [0, 0.5, 1, 1])]:
                points = [airsim.Vector3r(*traces[0][first])]
                points.extend(airsim.Vector3r(*segment[last]) for segment in traces)
                client.simPlotLineStrip(points, color, self.TRACE_THICKNESS, is_persistent=True)

    def _run(self):
        import airsim
        client = None
        previous = None
        while not self.stop_event.is_set():
            try:
                if client is None:
                    client = self.transport.wrap(airsim.MultirotorClient(
                        ip='127.0.0.1',port=41451,timeout_value=2), 'truth')
                    origin = json.loads(client.getSettingsString())['OriginGeopoint']
                    lat, lon = origin['Latitude'],origin['Longitude']
                    if not all(math.isfinite(x) for x in (lat,lon,origin['Altitude'])):
                        raise OperationError('non-finite AirSim OriginGeopoint')
                s = self.link.snapshot()
                kin = client.simGetGroundTruthKinematics(vehicle_name='Drone1')
                p = kin.position
                true = [p.x_val,p.y_val,p.z_val]
                if not all(math.isfinite(x) for x in true):
                    raise OperationError('non-finite ground truth')
                if (self.ground_z is None and not s['armed'] and s['mode'] is not None
                        and s['relative_alt_m'] is not None and s['telemetry_age_s']<3):
                    # Preserve the home-height reference even after landing on raised
                    # scenery or restarting the bridge there. Separation stays horizontal.
                    self.ground_z = p.z_val+s['relative_alt_m']
                reported = None
                separation = None
                if s['lat'] is not None and s['telemetry_age_s'] is not None and s['telemetry_age_s']<3:
                    n = math.radians(s['lat']-lat)*6378137
                    e = math.radians(s['lon']-lon)*6378137*math.cos(math.radians(lat))
                    reported = [n,e,(self.ground_z or 0)-s['relative_alt_m']]
                    separation = math.hypot(n-p.x_val,e-p.y_val)
                if self.flush_event.is_set():
                    client.simFlushPersistentMarkers()
                    with self.lock:
                        self._traces.clear()
                    previous = None
                    self.flush_event.clear()
                self._drain_scene_ops(client, airsim)
                if s['armed'] and reported:
                    self._render_traces(client, airsim, previous, true, reported)
                    previous = (true,reported)
                else:
                    previous = None
                with self.lock:
                    v = getattr(kin, 'linear_velocity', None)
                    self.value = (time.perf_counter(),dict(true_ned=true,reported_ned=reported,
                        separation_m=separation, velocity_ned=[v.x_val, v.y_val, v.z_val] if v is not None else None))
            except Exception:
                if client is not None:
                    try:
                        client.client.close()
                    except Exception:
                        pass
                client = None
                previous = None
            self.stop_event.wait(1)


def _r3(vec):
    return [round(float(vec[0]), 4), round(float(vec[1]), 4), round(float(vec[2]), 4)]


class AirSimCamera:
    """Dedicated AirSim RPC client for camera PNGs and frame metadata (<= 4 fps/camera)."""
    def __init__(self, client_factory=None, min_interval_s=0.25, transport=None):
        self._client_factory = client_factory
        self.transport = transport or AirSimTransport()
        self._min_interval_s = float(min_interval_s)
        self.lock = threading.Lock()
        self._client = None
        self._cache = {}  # name -> (perf_ts, png_bytes, meta_dict)

    def close(self):
        with self.lock:
            if self._client is not None:
                try:
                    self._client.client.close()
                except Exception:
                    pass
                self._client = None

    def _ensure_client(self):
        if self._client is None:
            if self._client_factory is not None:
                self._client = self.transport.wrap(self._client_factory(), 'camera')
            else:
                import airsim
                self._client = self.transport.wrap(airsim.MultirotorClient(
                    ip='127.0.0.1', port=41451, timeout_value=2), 'camera')
        return self._client

    def get_frame(self, name, service):
        if name not in CAMERA_MAP:
            raise KeyError(name)
        cam_id = CAMERA_MAP[name]
        is_ext = name in EXTERNAL_CAMERAS
        with self.lock:
            now = time.perf_counter()
            cached = self._cache.get(name)
            if cached is not None and (now - cached[0]) < self._min_interval_s:
                return cached[1], cached[2]
            try:
                client = self._ensure_client()
                if is_ext:
                    png = client.simGetImage(cam_id, 0, vehicle_name='', external=True)
                    if not png or len(png) < 24 or not png.startswith(b'\x89PNG'):
                        raise CameraUnavailableError('AirSim returned invalid PNG')
                    info = client.simGetCameraInfo(cam_id, vehicle_name='', external=True)
                else:
                    png = client.simGetImage(cam_id, 0, vehicle_name='Drone1')
                    if not png or len(png) < 24 or not png.startswith(b'\x89PNG'):
                        raise CameraUnavailableError('AirSim returned invalid PNG')
                    info = client.simGetCameraInfo(cam_id, vehicle_name='Drone1')
                kin = client.simGetGroundTruthKinematics(vehicle_name='Drone1')
            except CameraUnavailableError:
                raise
            except Exception as exc:
                if self._client is not None:
                    try:
                        self._client.client.close()
                    except Exception:
                        pass
                    self._client = None
                raise CameraUnavailableError(f'AirSim camera unavailable: {type(exc).__name__}') from exc

            width, height = struct.unpack('>II', png[16:24])
            cp = info.pose.position
            cq = info.pose.orientation
            kp = kin.position
            true_ned = [float(kp.x_val), float(kp.y_val), float(kp.z_val)]
            reported_ned = None
            separation_m = None
            try:
                t = service.truth.snapshot()
                reported_ned = t.get('reported_ned')
                separation_m = t.get('separation_m')
            except Exception:
                pass
            sp = service.truth.scene_points() if hasattr(service.truth, 'scene_points') else {}
            s = service.link.snapshot()
            rel_alt = s.get('relative_alt_m')
            meta = {
                'ts': round(time.time(), 3),
                'width': int(width),
                'height': int(height),
                'fov_deg': round(float(info.fov), 3),
                'camera': {
                    'position': [round(float(cp.x_val), 4), round(float(cp.y_val), 4), round(float(cp.z_val), 4)],
                    'orientation': [round(float(cq.w_val), 6), round(float(cq.x_val), 6),
                                    round(float(cq.y_val), 6), round(float(cq.z_val), 6)],
                },
                'points': {
                    'true': _r3(true_ned),
                    'reported': _r3(reported_ned) if reported_ned is not None else None,
                    'ew_center': _r3(sp['ew_center']) if sp.get('ew_center') is not None else None,
                    'ew_radius_m': sp.get('ew_radius_m'),
                    'corridor_a': _r3(sp['corridor_a']) if sp.get('corridor_a') is not None else None,
                    'corridor_b': _r3(sp['corridor_b']) if sp.get('corridor_b') is not None else None,
                },
                'separation_m': round(float(separation_m), 3) if separation_m is not None else None,
                'relative_alt_m': round(float(rel_alt), 3) if rel_alt is not None else None,
                'heading_deg': round(float(s['heading_deg']), 1) if s.get('heading_deg') is not None else None,
                'disturbance_active': bool(service.active),
            }
            self._cache[name] = (time.perf_counter(), png, meta)
            return png, meta
