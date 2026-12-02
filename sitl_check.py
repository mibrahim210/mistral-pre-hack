"""ArduCopter/AirSim SITL probe; accept only observed live-run evidence.

Use only a dedicated SITL endpoint. Ground truth NED and GLOBAL_POSITION_INT
(an estimator output, NOT raw GPS) are logged separately from GPS_RAW_INT.
"""
import argparse
import csv
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import airsim
from pymavlink import mavutil


def utc():
    return datetime.now(timezone.utc).isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', default='udpin:0.0.0.0:14550')
    parser.add_argument('--airsim-host', default='127.0.0.1')
    parser.add_argument('--vehicle', default='Drone1')
    parser.add_argument('--out', type=Path, default=Path('m4_out'))
    parser.add_argument('--run-sitl-flight', action='store_true',
                        help='Explicitly authorize the simulated flight and GPS ramp')
    a = parser.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    m = mavutil.mavlink_connection(a.endpoint, source_system=255)
    hb = m.wait_heartbeat(timeout=30)
    if hb is None:
        raise RuntimeError('No SITL heartbeat within 30 seconds')
    # Never use this probe against arbitrary hardware: require SITL version identity.
    m.mav.command_long_send(m.target_system, m.target_component,
        mavutil.mavlink.MAV_CMD_REQUEST_MESSAGE, 0,
        mavutil.mavlink.MAVLINK_MSG_ID_AUTOPILOT_VERSION, 0, 0, 0, 0, 0, 0)
    version = m.recv_match(type='AUTOPILOT_VERSION', blocking=True, timeout=10)
    if version is None or version.vendor_id != 0 or version.product_id != 0:
        raise RuntimeError('Expected SITL identity (vendor/product 0); refusing flight')
    params = {}
    m.mav.param_request_list_send(m.target_system, m.target_component)
    deadline = time.monotonic()+40
    while time.monotonic() < deadline:
        msg = m.recv_match(type='PARAM_VALUE', blocking=True, timeout=1)
        if msg:
            name = msg.param_id
            if isinstance(name, bytes):
                name = name.decode().rstrip('\0')
            params[name] = msg.param_value
            if len(params) >= msg.param_count:
                break
    gps = {k: v for k, v in params.items() if k.startswith('SIM_GPS')}
    (a.out/'sitl_gps_params.json').write_text(json.dumps(gps, indent=2)+'\n')
    print(json.dumps(gps, indent=2), flush=True)
    if not a.run_sitl_flight:
        print('Discovery only. Add --run-sitl-flight for the simulated flight.')
        return
    if not gps:
        raise RuntimeError('No SIM_GPS parameters: flight is restricted to SITL')
    glitch = next((k for k in ('SIM_GPS1_GLTCH_X', 'SIM_GPS_GLITCH_X') if k in gps), None)
    if not glitch:
        raise RuntimeError('No recognized X glitch parameter; inspect sitl_gps_params.json')
    c = airsim.MultirotorClient(ip=a.airsim_host, timeout_value=10)
    c.confirmConnection()
    c.simRunConsoleCommand('t.MaxFPS 30')
    c.simRunConsoleCommand('r.SetRes 960x900w')
    c.simFlushPersistentMarkers()
    # ArduCopter's AirSim getHomeGeoPoint returns NaN in this prebuilt binary.
    # Local NED is referenced to the server's explicitly configured origin.
    settings = json.loads(c.getSettingsString())
    origin = settings.get('OriginGeopoint')
    if not origin:
        raise RuntimeError('Explicit server OriginGeopoint required for NED comparison')
    origin_lat, origin_lon = origin['Latitude'], origin['Longitude']
    if not (math.isfinite(origin_lat) and math.isfinite(origin_lon)):
        raise RuntimeError('Non-finite server origin; refusing flight')
    ground_z = c.simGetGroundTruthKinematics(vehicle_name=a.vehicle).position.z_val
    (a.out/'experiment_config.json').write_text(json.dumps(dict(
        origin=origin, origin_source='AirSim server getSettingsString',
        ground_z=ground_z, glitch_parameter=glitch, glitch_parameter_unit='degrees latitude',
        ramp_step_m=0.5, ramp_seconds=30, earth_radius_m=6378137,
        loiter_alt_hold_throttle_pwm=1500,
        original_glitch_value=gps[glitch]), indent=2)+'\n')
    events = []

    def command(cmd, *values):
        # Drain stale ACKs before measuring this command.
        while m.recv_match(type='COMMAND_ACK', blocking=False):
            pass
        t0, wall = time.perf_counter(), utc()
        m.mav.command_long_send(m.target_system, m.target_component, cmd, 0,
                               *(list(values)+[0]*(7-len(values))))
        while time.perf_counter()-t0 < 10:
            ack = m.recv_match(type='COMMAND_ACK', blocking=True, timeout=0.5)
            if ack and ack.command == cmd:
                row = dict(command=cmd, sent_utc=wall, ack_utc=utc(),
                           ack_result=ack.result, ack_latency_s=time.perf_counter()-t0)
                events.append(row)
                if ack.result != mavutil.mavlink.MAV_RESULT_ACCEPTED:
                    raise RuntimeError(f'Command rejected: {row}')
                return t0, row
        raise TimeoutError(f'No ACK for command {cmd}')

    def mode(name):
        # COMMAND_LONG DO_SET_MODE provides COMMAND_ACK; SET_MODE does not.
        t0, row = command(mavutil.mavlink.MAV_CMD_DO_SET_MODE,
                          mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,
                          m.mode_mapping()[name])
        row['mode'] = name
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            msg = m.recv_match(type='HEARTBEAT', blocking=True, timeout=1)
            if msg and msg.get_srcSystem() == m.target_system and msg.custom_mode == m.mode_mapping()[name]:
                row.update(observed_utc=utc(), heartbeat_latency_s=time.perf_counter()-t0)
                print(json.dumps(row), flush=True)
                return
        raise TimeoutError(f'{name} not observed in HEARTBEAT')

    def set_param(name, value):
        m.mav.param_set_send(m.target_system, m.target_component, name.encode(),
                             value, mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
        deadline = time.monotonic()+5
        while time.monotonic() < deadline:
            msg = m.recv_match(type='PARAM_VALUE', blocking=True, timeout=0.5)
            if msg:
                key = msg.param_id.decode().rstrip('\0') if isinstance(msg.param_id, bytes) else msg.param_id
                if key == name and math.isclose(msg.param_value, value, rel_tol=1e-5, abs_tol=1e-9):
                    return
        raise TimeoutError(f'Parameter write not confirmed: {name}')

    rows, true_path, reported_path = [], [], []
    latest = {}
    start = time.monotonic()
    neutral_throttle = False

    def throttle_override(value):
        m.mav.rc_channels_override_send(m.target_system, m.target_component,
                                       65535, 65535, value, 65535,
                                       65535, 65535, 65535, 65535)

    def wait_armed(expected, timeout):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            hb = m.recv_match(type='HEARTBEAT', blocking=True, timeout=1)
            if hb and hb.get_srcSystem() == m.target_system:
                armed = bool(hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                if armed == expected:
                    return
        raise TimeoutError(f'Armed state {expected} not observed')

    def sample(phase, seconds, ramp=False):
        for i in range(seconds):
            tick = time.monotonic()
            if neutral_throttle:
                throttle_override(1500)
            if ramp:
                # SIM_GPS1_GLTCH_X/Y are degree offsets; Z is metres on this build.
                set_param(glitch, gps[glitch]+math.degrees((i+1)*0.5/6378137))
            until = tick+1
            while time.monotonic() < until:
                msg = m.recv_match(type=['GLOBAL_POSITION_INT', 'GPS_RAW_INT'], blocking=True, timeout=0.1)
                if msg:
                    latest[msg.get_type()] = (msg, time.monotonic())
            if 'GLOBAL_POSITION_INT' not in latest:
                raise RuntimeError('No GLOBAL_POSITION_INT telemetry')
            g, received = latest['GLOBAL_POSITION_INT']
            if time.monotonic()-received > 3:
                raise RuntimeError('Stale GLOBAL_POSITION_INT telemetry')
            pos = c.simGetGroundTruthKinematics(vehicle_name=a.vehicle).position
            north = math.radians(g.lat/1e7-origin_lat)*6378137
            east = math.radians(g.lon/1e7-origin_lon)*6378137*math.cos(math.radians(origin_lat))
            row = dict(utc=utc(), elapsed_s=time.monotonic()-start, phase=phase,
                       actual_mode=m.flightmode,
                       rc3_input_pwm=getattr(m.messages.get('RC_CHANNELS'), 'chan3_raw', None),
                       true_n=pos.x_val, true_e=pos.y_val, true_d=pos.z_val,
                       reported_n=north, reported_e=east, relative_alt_m=g.relative_alt/1000,
                       reported_lat=g.lat/1e7, reported_lon=g.lon/1e7,
                       separation_horizontal_m=math.hypot(north-pos.x_val, east-pos.y_val),
                       telemetry_age_s=time.monotonic()-received,
                       glitch_x_m=(i+1)*0.5 if ramp else None,
                       glitch_x_parameter_deg=gps[glitch]+math.degrees((i+1)*0.5/6378137) if ramp else None)
            if 'GPS_RAW_INT' in latest:
                raw, raw_received = latest['GPS_RAW_INT']
                row.update(raw_gps_lat=raw.lat/1e7, raw_gps_lon=raw.lon/1e7,
                           raw_gps_age_s=time.monotonic()-raw_received)
                raw_n = math.radians(raw.lat/1e7-origin_lat)*6378137
                raw_e = math.radians(raw.lon/1e7-origin_lon)*6378137*math.cos(math.radians(origin_lat))
                row['raw_separation_horizontal_m'] = math.hypot(raw_n-pos.x_val, raw_e-pos.y_val)
            # Keep each real sample even if the session/process is interrupted.
            with (a.out/'drift_samples.jsonl').open('a') as checkpoint:
                checkpoint.write(json.dumps(row, allow_nan=False)+'\n')
            rows.append(row)
            true_path.append(airsim.Vector3r(pos.x_val, pos.y_val, pos.z_val))
            reported_path.append(airsim.Vector3r(north, east, ground_z-g.relative_alt/1000))
            if len(true_path) > 1:
                c.simPlotLineStrip(true_path[-2:], [1, 0, 0, 1], 20, is_persistent=True)
                c.simPlotLineStrip(reported_path[-2:], [0, 0.5, 1, 1], 20, is_persistent=True)
            print(json.dumps(row), flush=True)

    try:
        m.mav.request_data_stream_send(m.target_system, m.target_component,
                                       mavutil.mavlink.MAV_DATA_STREAM_ALL, 5, 1)
        mode('GUIDED')
        command(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 1)
        wait_armed(True, 15)
        command(mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, 20)
        sample('takeoff', 30)
        if abs(rows[-1]['true_d']-(ground_z-20)) > 3:
            raise RuntimeError('20 m takeoff not reached')
        # LOITER and ALT_HOLD use pilot throttle for altitude. The SITL default
        # of 1000 commands descent; centre RC3 to perform the requested hover.
        neutral_throttle = True
        throttle_override(1500)
        mode('LOITER')
        sample('baseline', 5)
        sample('glitch_ramp', 30, ramp=True)
        image = c.simGetImage('0', airsim.ImageType.Scene, vehicle_name=a.vehicle)
        if image:
            (a.out/'drift.png').write_bytes(image)
        c.simRunConsoleCommand('Shot showui')
        mode('ALT_HOLD')
        sample('alt_hold', 5)
        neutral_throttle = False
        throttle_override(0)
        mode('LAND')
        sample('land', 45)
        wait_armed(False, 30)
    finally:
        (a.out/'mode_changes.json').write_text(json.dumps(events, indent=2)+'\n')
        if rows:
            fields = list(dict.fromkeys(k for row in rows for k in row))
            with (a.out/'drift.csv').open('w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
        try:
            set_param(glitch, gps[glitch])
        finally:
            throttle_override(0)
            if m.motors_armed():
                mode('LAND')
        # Observe both true and fused positions; visual drift still needs UI review.


if __name__ == '__main__':
    main()
