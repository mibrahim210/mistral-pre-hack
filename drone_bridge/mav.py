"""One MAVLink reader; serialized sends. No arbitrary parameter/flight API."""
import json
import math
import threading
import time
from collections import deque


GLITCH = 'SIM_GPS1_GLTCH_X'


class IdentityError(RuntimeError):
    pass


class OperationError(RuntimeError):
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
            return dict(sitl_ok=ok, mode=names.get(h[1].custom_mode) if h else None,
                armed=bool(h[1].base_mode & 128) if h else False,
                relative_alt_m=g[1].relative_alt/1000 if g else None,
                lat=g[1].lat/1e7 if g else None, lon=g[1].lon/1e7 if g else None,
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


class AirSimTruth:
    """All AirSim RPCs live on this one thread; never used for flight control."""
    def __init__(self, link):
        self.link = link
        self.stop_event, self.flush_event = threading.Event(), threading.Event()
        self.lock = threading.Lock()
        self.value = None
        self.ground_z = None
        self.thread = threading.Thread(target=self._run,name='airsim-truth',daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop_event.set()
        self.thread.join(5)

    def flush(self):
        self.flush_event.set()

    def snapshot(self):
        with self.lock:
            if not self.value or time.perf_counter()-self.value[0]>4:
                raise OperationError('fresh AirSim ground truth unavailable')
            return dict(self.value[1])

    def _run(self):
        import airsim
        client = None
        previous = None
        while not self.stop_event.is_set():
            try:
                if client is None:
                    client = airsim.MultirotorClient(ip='127.0.0.1',port=41451,timeout_value=2)
                    origin = json.loads(client.getSettingsString())['OriginGeopoint']
                    lat, lon = origin['Latitude'],origin['Longitude']
                    if not all(math.isfinite(x) for x in (lat,lon,origin['Altitude'])):
                        raise OperationError('non-finite AirSim OriginGeopoint')
                s = self.link.snapshot()
                p = client.simGetGroundTruthKinematics(vehicle_name='Drone1').position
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
                    previous = None
                    self.flush_event.clear()
                if s['armed'] and reported:
                    if previous:
                        client.simPlotLineStrip([airsim.Vector3r(*previous[0]),airsim.Vector3r(*true)],
                                               [1,0,0,1],20,is_persistent=True)
                        client.simPlotLineStrip([airsim.Vector3r(*previous[1]),airsim.Vector3r(*reported)],
                                               [0,0.5,1,1],20,is_persistent=True)
                    previous = (true,reported)
                else:
                    previous = None
                with self.lock:
                    self.value = (time.perf_counter(),dict(true_ned=true,reported_ned=reported,separation_m=separation))
            except Exception:
                if client is not None:
                    try:
                        client.client.close()
                    except Exception:
                        pass
                client = None
                previous = None
            self.stop_event.wait(1)
