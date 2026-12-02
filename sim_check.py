"""SimpleFlight smoke test; simulation only. Run with .venv-airsim Python."""
import argparse
import json
import time
from pathlib import Path

import airsim


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=41451)
    p.add_argument('--vehicle', default='Drone1')
    p.add_argument('--out', type=Path, default=Path('m4_out'))
    p.add_argument('--route-height', type=float, default=60)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    c = airsim.MultirotorClient(ip=a.host, port=a.port, timeout_value=60)
    evidence = {'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'vehicle': a.vehicle, 'events': []}

    def record(label):
        s = c.getMultirotorState(vehicle_name=a.vehicle)
        pos = s.kinematics_estimated.position
        collision = c.simGetCollisionInfo(vehicle_name=a.vehicle)
        row = dict(event=label, elapsed_s=round(time.monotonic()-start, 3),
                   x=pos.x_val, y=pos.y_val, z=pos.z_val,
                   landed_state=int(s.landed_state),
                   collision=bool(collision.has_collided and collision.time_stamp > flight_start_ns),
                   collision_timestamp=collision.time_stamp,
                   collision_object=collision.object_name)
        evidence['events'].append(row)
        print(json.dumps(row), flush=True)
        return row

    start = time.monotonic()
    armed = False
    flight_start_ns = 0
    try:
        c.confirmConnection()
        # A reset spawns the vehicle slightly above the ground; let it settle.
        settle_deadline = time.monotonic()+15
        while True:
            v = c.getMultirotorState(vehicle_name=a.vehicle).kinematics_estimated.linear_velocity
            if v.get_length() < 0.1:
                time.sleep(1)
                v = c.getMultirotorState(vehicle_name=a.vehicle).kinematics_estimated.linear_velocity
                if v.get_length() < 0.1:
                    break
            if time.monotonic() > settle_deadline:
                raise TimeoutError('Spawn motion did not settle')
            time.sleep(0.5)
        evidence['fps_cap_command_accepted'] = c.simRunConsoleCommand('t.MaxFPS 30')
        c.simRunConsoleCommand('r.SetRes 960x900w')
        c.simFlushPersistentMarkers()
        c.simRunConsoleCommand('stat fps')
        c.enableApiControl(True, vehicle_name=a.vehicle)
        ground_z = c.getMultirotorState(vehicle_name=a.vehicle).kinematics_estimated.position.z_val
        evidence['ground_z'] = ground_z
        if not c.armDisarm(True, vehicle_name=a.vehicle):
            raise RuntimeError('Arm rejected')
        armed = True
        flight_start_ns = c.getMultirotorState(vehicle_name=a.vehicle).timestamp
        c.takeoffAsync(timeout_sec=30, vehicle_name=a.vehicle).get()
        c.moveToZAsync(-20, 3, timeout_sec=30, vehicle_name=a.vehicle).get()
        row = record('at_20m')
        if abs(row['z']+20) > 2:
            raise RuntimeError('20 m altitude not reached')
        x, y = row['x'], row['y']
        z = -a.route_height
        c.moveToZAsync(z, 3, timeout_sec=45, vehicle_name=a.vehicle).get()
        record('corridor_height')
        for side in (-5, 5):
            c.simPlotLineStrip([airsim.Vector3r(x, y+side, z),
                                airsim.Vector3r(x+100, y+side, z)],
                               [0, 1, 0, 1], thickness=25, is_persistent=True)
        c.simPlotLineStrip([airsim.Vector3r(x, y-5, z),
                            airsim.Vector3r(x, y+5, z)],
                           [0, 1, 0, 1], thickness=25, is_persistent=True)
        time.sleep(2)
        picture = c.simGetImage('0', airsim.ImageType.Scene, vehicle_name=a.vehicle)
        if not picture:
            raise RuntimeError('Empty corridor camera image')
        (a.out / 'corridor.png').write_bytes(picture)
        # Unreal's own viewport capture includes the chase view and debug lines.
        c.simRunConsoleCommand('Shot showui')
        c.moveToPositionAsync(x+100, y, z, 5, timeout_sec=45,
                              vehicle_name=a.vehicle).get()
        row = record('after_100m')
        if abs(row['x']-(x+100)) > 3 or abs(row['z']-z) > 2:
            raise RuntimeError('100 m corridor endpoint not reached')
        c.hoverAsync(vehicle_name=a.vehicle).get()
        time.sleep(5)
        record('hover')
        c.moveToPositionAsync(x, y, z, 5, timeout_sec=45,
                              vehicle_name=a.vehicle).get()
        record('returned_home')
        c.moveToZAsync(-3, 5, timeout_sec=30, vehicle_name=a.vehicle).get()
        record('landing_approach')
        landing_deadline = time.monotonic()+60
        evidence['landing_attempts'] = []
        while c.getMultirotorState(vehicle_name=a.vehicle).landed_state != airsim.LandedState.Landed:
            if time.monotonic() > landing_deadline:
                raise TimeoutError('Landed state not observed within 60 seconds')
            result = c.landAsync(timeout_sec=15, vehicle_name=a.vehicle).get()
            evidence['landing_attempts'].append(dict(elapsed_s=time.monotonic()-start,
                                                      rpc_result=result))
            time.sleep(1)
            state = c.getMultirotorState(vehicle_name=a.vehicle)
            contact = c.simGetCollisionInfo(vehicle_name=a.vehicle)
            if (contact.has_collided and contact.time_stamp > flight_start_ns
                    and contact.normal.z_val < -0.7
                    and abs(state.kinematics_estimated.position.z_val-ground_z) < 0.4
                    and state.kinematics_estimated.linear_velocity.get_length() < 0.1):
                record('ground_contact_before_disarm')
                # This SimpleFlight build keeps Flying set while armed on ground.
                if not c.armDisarm(False, vehicle_name=a.vehicle):
                    raise RuntimeError('Ground disarm rejected')
                time.sleep(1)
        row = record('landed')
        if row['landed_state'] != int(airsim.LandedState.Landed):
            raise RuntimeError('Landing not observed')
        if any(e['collision'] for e in evidence['events']
               if e['event'] not in ('landed', 'ground_contact_before_disarm')):
            raise RuntimeError('Collision reported during flight')
        evidence['result'] = 'PASS'
    except Exception as exc:
        evidence.update(result='FAIL', error=repr(exc))
        raise
    finally:
        if armed:
            try:
                if c.getMultirotorState(vehicle_name=a.vehicle).landed_state != airsim.LandedState.Landed:
                    c.landAsync(timeout_sec=30, vehicle_name=a.vehicle).get()
                if c.getMultirotorState(vehicle_name=a.vehicle).landed_state == airsim.LandedState.Landed:
                    c.armDisarm(False, vehicle_name=a.vehicle)
                    c.enableApiControl(False, vehicle_name=a.vehicle)
                else:
                    evidence['cleanup_error'] = 'Landing not confirmed; vehicle left armed for recovery'
            except Exception as exc:
                evidence['cleanup_error'] = repr(exc)
        (a.out/'simpleflight.json').write_text(json.dumps(evidence, indent=2)+'\n')


if __name__ == '__main__':
    main()
