# Repository & Environment Snapshot

Generated: 2026-12-02 (Europe/Paris)  
Project root: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack`

---

## 1. Project Root Folder Tree (3 levels deep)

Skipped directories (exist, contents omitted): `.venv`, `.venv-airsim`, `__pycache__`, `m4_out/__pycache__`. (`node_modules`, `.git`, and `model-cache` do not exist in the project root.)

Dataset directories (subfolders omitted; total size shown):
- `Jamming/` — 25 files, 267,734,410 B (255.33 MB / 0.249 GB)
- `Meaconing/` — 10 files, 108,350,940 B (103.33 MB / 0.101 GB)
- `Multiple_vectors/` — 25 files, 182,322,085 B (173.88 MB / 0.170 GB)
- `Spoofing/` — 30 files, 238,664,199 B (227.61 MB / 0.222 GB)
- `Unintentional_RFI/` — 10 files, 77,506,722 B (73.92 MB / 0.072 GB)

```text
mistral-pre-hack/
├── [DIR] .venv/ (skipped)
├── [DIR] .venv-airsim/ (skipped)
├── [DIR] __pycache__/ (skipped)
├── [DIR] backend/
│   ├── [DIR] app/
│   │   ├── __init__.py (0 B / 0 KB)
│   │   ├── agent.py (3754 B / 3.67 KB)
│   │   ├── alerts.py (4326 B / 4.22 KB)
│   │   ├── bus.py (841 B / 0.82 KB)
│   │   ├── config.py (1829 B / 1.79 KB)
│   │   ├── copilot.py (2455 B / 2.4 KB)
│   │   ├── db.py (3043 B / 2.97 KB)
│   │   ├── drone.py (2780 B / 2.71 KB)
│   │   ├── engine.py (14248 B / 13.91 KB)
│   │   ├── executor.py (3789 B / 3.7 KB)
│   │   ├── forecast.py (1484 B / 1.45 KB)
│   │   ├── main.py (9782 B / 9.55 KB)
│   │   ├── store.py (5866 B / 5.73 KB)
│   │   └── tracing.py (1009 B / 0.99 KB)
│   ├── [DIR] tests/
│   │   ├── test_core.py (4171 B / 4.07 KB)
│   │   └── test_flow.py (3265 B / 3.19 KB)
│   ├── Dockerfile (495 B / 0.48 KB)
│   └── requirements.txt (225 B / 0.22 KB)
├── [DIR] Jamming/ (dataset folder: 25 files, 255.33 MB)
├── [DIR] librechat/
│   └── librechat.yaml (1054 B / 1.03 KB)
├── [DIR] m1_out/
│   ├── [DIR] holdout_logs/
│   │   ├── 2.1.2.txt (8650948 B / 8448.19 KB)
│   │   └── 3.3.1.txt (14948704 B / 14598.34 KB)
│   ├── JT25_1.8.1_J_MF_m1.parquet (83449 B / 81.49 KB)
│   ├── JT25_1.8.1_J_MF_m1.png (167822 B / 163.89 KB)
│   ├── JT25_2.1.1_S_MF_m1.parquet (47077 B / 45.97 KB)
│   ├── JT25_2.1.1_S_MF_m1.png (148616 B / 145.13 KB)
│   ├── JT25_2.1.2_J_L1_m1.parquet (21052 B / 20.56 KB)
│   ├── JT25_2.1.2_J_L1_m1.png (136649 B / 133.45 KB)
│   ├── JT25_3.3.1_M_MF_m1.parquet (46269 B / 45.18 KB)
│   └── JT25_3.3.1_M_MF_m1.png (191189 B / 186.71 KB)
├── [DIR] m3_out/
│   ├── final.csv (1898 B / 1.85 KB)
│   ├── m3_1.8.1_20261202T052133-5a3242.png (122134 B / 119.27 KB)
│   ├── m3_1.8.1_20261202T055544-d771f3.png (159574 B / 155.83 KB)
│   ├── m3_1.8.1_20261202T064344-edf34c.png (150057 B / 146.54 KB)
│   ├── m3_1.8.1_20261202T064559-33c8cb.png (150430 B / 146.9 KB)
│   ├── m3_2.1.1_20261202T052032-a1462f.png (104748 B / 102.29 KB)
│   ├── m3_2.1.1_20261202T055440-8ccc23.png (127615 B / 124.62 KB)
│   ├── m3_2.1.1_20261202T064104-4e6b90.png (124466 B / 121.55 KB)
│   ├── m3_2.1.1_20261202T064235-840c75.png (120266 B / 117.45 KB)
│   ├── m3_2.1.2_20261202T064816-a45c16.png (95373 B / 93.14 KB)
│   ├── m3_2.1.2_20261202T064840-b69c47.png (99408 B / 97.08 KB)
│   ├── m3_3.3.1_20261202T064859-5c4e08.png (160223 B / 156.47 KB)
│   ├── m3_3.3.1_20261202T065018-e61234.png (163134 B / 159.31 KB)
│   ├── sweep.csv (4952 B / 4.84 KB)
│   └── sweep2.csv (3621 B / 3.54 KB)
├── [DIR] m4_out/
│   ├── [DIR] __pycache__/ (skipped)
│   ├── [DIR] attempt3-mode-a/
│   │   └── sitl_gps_params.json (930 B / 0.91 KB)
│   ├── [DIR] attempt3-run1/
│   │   ├── corridor.png (90871 B / 88.74 KB)
│   │   ├── corridor-viewport.png (1806312 B / 1763.98 KB)
│   │   └── simpleflight.json (622 B / 0.61 KB)
│   ├── [DIR] attempt3-run2/
│   │   ├── corridor.png (71603 B / 69.92 KB)
│   │   ├── corridor-viewport.png (970498 B / 947.75 KB)
│   │   ├── fps-viewport.png (854381 B / 834.36 KB)
│   │   └── simpleflight.json (2091 B / 2.04 KB)
│   ├── [DIR] attempt3-run3/
│   │   ├── corridor.png (71622 B / 69.94 KB)
│   │   └── simpleflight.json (2434 B / 2.38 KB)
│   ├── [DIR] attempt3-run4/
│   │   ├── corridor.png (71664 B / 69.98 KB)
│   │   ├── corridor-viewport.png (969058 B / 946.35 KB)
│   │   └── simpleflight.json (2127 B / 2.08 KB)
│   ├── [DIR] attempt3-run5/
│   │   └── simpleflight.json (372 B / 0.36 KB)
│   ├── [DIR] attempt3-run6/
│   │   ├── corridor.png (71740 B / 70.06 KB)
│   │   └── simpleflight.json (4187 B / 4.09 KB)
│   ├── [DIR] attempt3-run7/
│   │   ├── corridor.png (71559 B / 69.88 KB)
│   │   ├── corridor-viewport.png (961322 B / 938.79 KB)
│   │   ├── fps-viewport.png (777695 B / 759.47 KB)
│   │   └── simpleflight.json (3012 B / 2.94 KB)
│   ├── [DIR] attempt4-mode-a-run1/
│   │   ├── mode_changes.json (520 B / 0.51 KB)
│   │   └── sitl_gps_params.json (930 B / 0.91 KB)
│   ├── [DIR] attempt4-mode-a-run2/
│   │   ├── mode_changes.json (520 B / 0.51 KB)
│   │   └── sitl_gps_params.json (930 B / 0.91 KB)
│   ├── [DIR] attempt4-mode-a-run3/
│   │   ├── drift.png (87081 B / 85.04 KB)
│   │   └── sitl_gps_params.json (931 B / 0.91 KB)
│   ├── [DIR] attempt4-mode-a-run4/
│   │   ├── experiment_config.json (395 B / 0.39 KB)
│   │   ├── mode_changes.json (538 B / 0.53 KB)
│   │   └── sitl_gps_params.json (931 B / 0.91 KB)
│   ├── [DIR] attempt4-mode-a-run5/
│   │   ├── drift.csv (32530 B / 31.77 KB)
│   │   ├── drift.png (83308 B / 81.36 KB)
│   │   ├── drift_samples.jsonl (70340 B / 68.69 KB)
│   │   ├── experiment_config.json (395 B / 0.39 KB)
│   │   ├── mode_changes.json (1696 B / 1.66 KB)
│   │   └── sitl_gps_params.json (931 B / 0.91 KB)
│   ├── [DIR] attempt4-mode-a-run6/
│   │   ├── baseline-viewport.png (1054060 B / 1029.36 KB)
│   │   ├── drift.csv (33883 B / 33.09 KB)
│   │   ├── drift.png (76323 B / 74.53 KB)
│   │   ├── drift_samples.jsonl (75807 B / 74.03 KB)
│   │   ├── drift-viewport.png (1044353 B / 1019.88 KB)
│   │   ├── experiment_config.json (436 B / 0.43 KB)
│   │   ├── mode_changes.json (1695 B / 1.66 KB)
│   │   └── sitl_gps_params.json (931 B / 0.91 KB)
│   ├── attempt2_dll_probe.json (669 B / 0.65 KB)
│   ├── attempt2_docker_ps.txt (772 B / 0.75 KB)
│   ├── attempt2_error_dialog.json (416 B / 0.41 KB)
│   ├── attempt2_gpu_preference.json (339 B / 0.33 KB)
│   ├── attempt2_launcher_pid.txt (6 B / 0.01 KB)
│   ├── attempt2_prerequisites.json (1128 B / 1.1 KB)
│   ├── attempt3_ardupilot_clone.txt (2044 B / 2 KB)
│   ├── attempt3_installed_runtimes.json (636 B / 0.62 KB)
│   ├── attempt3_launcher_pid.txt (7 B / 0.01 KB)
│   ├── attempt3_mode_a_console.txt (35618 B / 34.78 KB)
│   ├── attempt3_mode_a_console2.txt (3642 B / 3.56 KB)
│   ├── attempt3_mode_a_discovery.txt (1992 B / 1.95 KB)
│   ├── attempt3_mode_a_launcher_pid.txt (7 B / 0.01 KB)
│   ├── attempt3_mode_a_started.txt (35 B / 0.03 KB)
│   ├── attempt3_paused_at.txt (72 B / 0.07 KB)
│   ├── attempt3_paused_docker_ps.txt (772 B / 0.75 KB)
│   ├── attempt3_prerequisites.txt (482692 B / 471.38 KB)
│   ├── attempt3_resource_summary.json (1160 B / 1.13 KB)
│   ├── attempt3_sitl_build.txt (259614 B / 253.53 KB)
│   ├── attempt3_ubuntu22_packages.txt (33914 B / 33.12 KB)
│   ├── attempt3_ubuntu22_python.txt (521 B / 0.51 KB)
│   ├── attempt3_udp_probe.txt (542 B / 0.53 KB)
│   ├── attempt3_wsl_install.txt (610 B / 0.6 KB)
│   ├── attempt3-resources.json (3868 B / 3.78 KB)
│   ├── attempt3-run1-console.txt (2224 B / 2.17 KB)
│   ├── attempt3-run2-console.txt (4498 B / 4.39 KB)
│   ├── attempt3-run3-console.txt (5186 B / 5.06 KB)
│   ├── attempt3-run4-console.txt (4660 B / 4.55 KB)
│   ├── attempt3-run5-console.txt (2440 B / 2.38 KB)
│   ├── attempt3-run6-console.txt (4604 B / 4.5 KB)
│   ├── attempt3-run7-console.txt (4092 B / 4 KB)
│   ├── attempt3-run7-resources.json (4199 B / 4.1 KB)
│   ├── attempt4_actual_timing_params.json (109 B / 0.11 KB)
│   ├── attempt4_arm_status.txt (1506 B / 1.47 KB)
│   ├── attempt4_clean_console.txt (5960 B / 5.82 KB)
│   ├── attempt4_clean_launcher_pid.txt (7 B / 0.01 KB)
│   ├── attempt4_clean_prearm.txt (1698 B / 1.66 KB)
│   ├── attempt4_final_state.json (691 B / 0.67 KB)
│   ├── attempt4_gps_delay_check.txt (2432 B / 2.38 KB)
│   ├── attempt4_gps_delay_summary.txt (264 B / 0.26 KB)
│   ├── attempt4_gps_rate_before.json (52 B / 0.05 KB)
│   ├── attempt4_gps_rate_check.txt (2472 B / 2.41 KB)
│   ├── attempt4_gps_timing_log.txt (4816 B / 4.7 KB)
│   ├── attempt4_launcher_pid.txt (6 B / 0.01 KB)
│   ├── attempt4_mode_a_console.txt (15780 B / 15.41 KB)
│   ├── attempt4_mode_a_flight1.txt (4718 B / 4.61 KB)
│   ├── attempt4_mode_a_flight2.txt (4718 B / 4.61 KB)
│   ├── attempt4_mode_a_flight2_resources.json (4180 B / 4.08 KB)
│   ├── attempt4_mode_a_flight3.txt (69636 B / 68 KB)
│   ├── attempt4_mode_a_flight4.txt (4758 B / 4.65 KB)
│   ├── attempt4_mode_a_flight5.txt (144940 B / 141.54 KB)
│   ├── attempt4_mode_a_flight5_resources.json (4179 B / 4.08 KB)
│   ├── attempt4_mode_a_flight6.txt (155806 B / 152.15 KB)
│   ├── attempt4_mode_a_flight6_resources.json (4182 B / 4.08 KB)
│   ├── attempt4_mode_a_resources.json (4170 B / 4.07 KB)
│   ├── attempt4_origin_recovery.txt (2758 B / 2.69 KB)
│   ├── attempt4_prearm_100hz.txt (2276 B / 2.22 KB)
│   ├── attempt4_prearm_check.txt (47812 B / 46.69 KB)
│   ├── attempt4_resume.json (202 B / 0.2 KB)
│   ├── attempt4_rpc_probe.txt (214 B / 0.21 KB)
│   ├── attempt4_time_probe.txt (1674 B / 1.63 KB)
│   ├── attempt4_timing_console.txt (42378 B / 41.38 KB)
│   ├── attempt4_timing_launcher_pid.txt (7 B / 0.01 KB)
│   ├── completed_at.txt (72 B / 0.07 KB)
│   ├── corridor.png (961322 B / 938.79 KB)
│   ├── drift.csv (33883 B / 33.09 KB)
│   ├── drift.png (1044353 B / 1019.88 KB)
│   ├── drift_plot.png (145926 B / 142.51 KB)
│   ├── drift_plot.svg (82633 B / 80.7 KB)
│   ├── final_docker_ps.txt (778 B / 0.76 KB)
│   ├── fps-viewport.png (777695 B / 759.47 KB)
│   ├── launch_failure.json (1372 B / 1.34 KB)
│   ├── launch_mode_a.sh (617 B / 0.6 KB)
│   ├── launcher_pid.txt (7 B / 0.01 KB)
│   ├── mode_a_summary.json (9554 B / 9.33 KB)
│   ├── mode_changes.json (1695 B / 1.66 KB)
│   ├── mode-a-timing.parm (299 B / 0.29 KB)
│   ├── plot_mode_a.py (2044 B / 2 KB)
│   ├── reference-Api.hpp (18991 B / 18.55 KB)
│   ├── reference-Settings.hpp (69107 B / 67.49 KB)
│   ├── settings-mode-a.json (790 B / 0.77 KB)
│   ├── settings-mode-b.json (127 B / 0.12 KB)
│   ├── setup_ubuntu22.sh (769 B / 0.75 KB)
│   ├── simpleflight.json (3012 B / 2.94 KB)
│   ├── sitl_gps_params.json (931 B / 0.91 KB)
│   └── summarize_mode_a.py (3977 B / 3.88 KB)
├── [DIR] Meaconing/ (dataset folder: 10 files, 103.33 MB)
├── [DIR] Multiple_vectors/ (dataset folder: 25 files, 173.88 MB)
├── [DIR] Spoofing/ (dataset folder: 30 files, 227.61 MB)
├── [DIR] Unintentional_RFI/ (dataset folder: 10 files, 73.92 MB)
├── .env (113 B / 0.11 KB)
├── .env.example (1897 B / 1.85 KB)
├── .gitignore (106 B / 0.1 KB)
├── DATA_PREPARATION.md (5860 B / 5.72 KB)
├── DATASET_NOTES.md (19460 B / 19 KB)
├── docker-compose.yml (2981 B / 2.91 KB)
├── forecast_probe.py (15281 B / 14.92 KB)
├── ground_truth_static.csv (299 B / 0.29 KB)
├── Hackathon Plan GNSS Jamming Forecast & Human-Gated Response.md (33630 B / 32.84 KB)
├── JT_25_static_antenna.log (1616 B / 1.58 KB)
├── load_clickhouse.py (5675 B / 5.54 KB)
├── m1_check.py (9223 B / 9.01 KB)
├── M4_AGENT_HANDOFF.txt (9045 B / 8.83 KB)
├── m4_resources.ps1 (1050 B / 1.03 KB)
├── M4_SIMULATOR_NOTES.md (48244 B / 47.11 KB)
├── README.md (3267 B / 3.19 KB)
├── requirements-airsim.txt (178 B / 0.17 KB)
├── sim_check.py (7510 B / 7.33 KB)
├── sitl_check.py (12494 B / 12.2 KB)
└── threshold_check.py (1419 B / 1.39 KB)
```

---

## 2. Location and Completeness of `forewarn` Files

The `forewarn` files were unpacked/copied **directly into the project root** (`mistral-pre-hack\`):

- `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\docker-compose.yml`
- `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\backend\app\main.py`
- `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\README.md`

### Multiple copies?
- **No second working copy** of `docker-compose.yml`, `backend/app/main.py`, or `README.md` exists in the parent directory `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse`.
- However, in `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\full_ui\`, there is:
  - `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\full_ui\forewarn.zip` (original archive)
  - `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\full_ui\forewarn\forewarn\` containing only `.gitignore` (leftover directory after moving files out).

### Completeness check (all 24 expected files)
Every expected file is **PRESENT** in `mistral-pre-hack\`:

| Expected File | Status |
| --- | --- |
| `docker-compose.yml` | EXISTS |
| `.env.example` | EXISTS |
| `.env` | EXISTS |
| `.gitignore` | EXISTS |
| `README.md` | EXISTS |
| `librechat/librechat.yaml` | EXISTS |
| `backend/Dockerfile` | EXISTS |
| `backend/requirements.txt` | EXISTS |
| `backend/tests/test_core.py` | EXISTS |
| `backend/tests/test_flow.py` | EXISTS |
| `backend/app/__init__.py` | EXISTS |
| `backend/app/config.py` | EXISTS |
| `backend/app/tracing.py` | EXISTS |
| `backend/app/db.py` | EXISTS |
| `backend/app/bus.py` | EXISTS |
| `backend/app/alerts.py` | EXISTS |
| `backend/app/forecast.py` | EXISTS |
| `backend/app/store.py` | EXISTS |
| `backend/app/agent.py` | EXISTS |
| `backend/app/drone.py` | EXISTS |
| `backend/app/engine.py` | EXISTS |
| `backend/app/executor.py` | EXISTS |
| `backend/app/copilot.py` | EXISTS |
| `backend/app/main.py` | EXISTS |

---

## 3. Requested File Contents

### 3.1 `sitl_check.py`
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\sitl_check.py`

```python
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
```

### 3.2 `sim_check.py`
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\sim_check.py`

```python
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
```

### 3.3 `m4_out/launch_mode_a.sh`
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\m4_out\launch_mode_a.sh`

```bash
#!/usr/bin/env bash
set -e
cd /home/ardu/ardupilot
. /home/ardu/.profile
WINDOWS_SIM_IP=$(ip route show default | awk '{print $3; exit}')
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cp "$SCRIPT_DIR/mode-a-timing.parm" /home/ardu/m4-mode-a-timing.parm
exec Tools/autotest/sim_vehicle.py -v ArduCopter -f airsim-copter \
  --console --no-rebuild --no-extra-ports \
  --add-param-file=/home/ardu/m4-mode-a-timing.parm \
  --sim-address="$WINDOWS_SIM_IP" \
  --out="udp:$WINDOWS_SIM_IP:14550" \
  -A "--sim-address=$WINDOWS_SIM_IP --sim-port-in=9003 --sim-port-out=9002" \
  --mavproxy-args="--daemon"
```

### 3.4 `m4_out/mode-a-timing.parm`
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\m4_out\mode-a-timing.parm`

```text
# The prebuilt AirSim bridge supplies about 333 Hz IMU data. Keep all arming
# checks enabled; run the SITL control loop below that sensor-feed limit.
SCHED_LOOP_RATE 100
# Match receiver output/rate and measured bridge message age (up to ~232 ms).
SIM_GPS1_HZ 10
GPS1_RATE_MS 100
GPS1_DELAY_MS 200
```

### 3.5 `M4_SIMULATOR_NOTES.md`
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\M4_SIMULATOR_NOTES.md`

````markdown
# M4 simulator spike — 2 December 2026 (Europe/Paris)

**FINAL DECISION: MODE A. A1–A6 PASS with the evidence and limitations in the
final Attempt 4 section below.** The corrected live run demonstrated normal
arming, 20 m takeoff/hover, GPS-induced drift, ALT_HOLD and LAND transitions.
All task simulator/SITL processes are now stopped. ClickHouse and MinIO remain
running. Earlier STOP/pause/pending decisions below are retained as history.
The original attempt and its evidence are retained unchanged below.

## Attempt 1 decision (historical)

**STOP — neither Mode A nor Mode B qualified on this machine in this session.**
Mode A prerequisites fail on the installed WSL environment. The correct Windows
AirSim binary fails A1: the launcher has an Error window and RPC 41451 never
opened within 60 seconds. Following the user's A1/A2 stop rule, no flight was
attempted and no Windows prerequisites were installed. Use the user-specified
**2D map fallback** for tonight unless a separate, authorized prerequisite fix
is undertaken. Gazebo was not installed or tested.

**A/B selection: Mode B is the fallback candidate, NOT a working/approved demo.**
It cannot be declared usable until A1 and A2 are rerun and pass. Mode A is closed
for this session; no further debugging or build attempts are pending.

The eventual Mode B demo must be called a **scripted workflow demo**, with no
ArduPilot, physical GPS-jamming, or measured autopilot-fallback claims. These
scripts are simulator probes, not the forecast/agent/Approve application.
The application still needs an explicit human Approve gate before commands.

## Versions and machine

- Windows 11; 16,856,203,264 bytes physical RAM; 8 logical processors.
- Intel Iris Xe and NVIDIA RTX 3070 Laptop GPU (8,192 MiB VRAM).
- AirSim requested release: **v1.8.1-windows**, release commit `9623514`.
  Asset `AbandonedPark.zip`, 1,269,678,666 bytes.
- Python **3.11.0**, separate `.venv-airsim`; data `.venv` untouched.
- airsim 1.8.1; numpy 1.26.4; opencv-contrib-python 4.11.0.86;
  msgpack-rpc-python 0.4.1; msgpack-python 0.5.6; tornado 4.5.3;
  pymavlink 2.4.50. Full resolved set: `requirements-airsim.txt`.
- WSL2 distro `Ubuntu-18.04`, Ubuntu 18.04.5, Python 3.6.9, default user root.
- ArduPilot shallow clone `/root/m4-ardupilot` at
  `ed68f4e6aa8e8657f524dfa33469372694758793`. **Not built or flown.**
- Docker container `clickhouse` running on host TCP 8123 and 9009.
  MinIO still uses 9000/9001; unrelated test services remain running.

## Networking and configuration

Existing WSL NAT chosen; no mirrored-networking change or WSL restart.
Windows WSL gateway: `172.17.240.1`; Ubuntu eth0: `172.17.244.191`.
These are session-specific; rediscover after WSL restarts with
`ip route show default` and `hostname -I` inside WSL.

| Purpose | Endpoint | Tested |
| --- | --- | --- |
| AirSim Python RPC | Windows 127.0.0.1 TCP 41451 | FAIL: did not open within 60 s |
| AirSim motor controls | Windows 172.17.240.1 UDP 9002 | No |
| SITL sensor data | WSL 172.17.244.191 UDP 9003 | No |
| Proposed MAVLink telemetry | Windows 172.17.240.1 UDP 14550 | No |

No Windows firewall rules, system packages, Visual Studio, Unreal source builds,
or `.wslconfig` changes were made.

Active settings: `C:\Users\mdibr\Documents\AirSim\settings.json`.
Existing settings, if present, were backed up with `.m4-backup-<timestamp>`.
Saved copies: `m4_out/settings-mode-b.json`, `m4_out/settings-mode-a.json`.

Mode B:

```json
{
  "SettingsVersion": 1.2,
  "SimMode": "Multirotor",
  "ViewMode": "SpringArmChase",
  "Vehicles": {"Drone1": {"VehicleType": "SimpleFlight"}}
}
```

Mode A configuration prepared, **not runtime validated**:

```json
{
  "SettingsVersion": 1.2,
  "SimMode": "Multirotor",
  "ViewMode": "SpringArmChase",
  "OriginGeopoint": {
    "Latitude": -35.363261, "Longitude": 149.165230, "Altitude": 583
  },
  "Vehicles": {
    "Drone1": {
      "VehicleType": "ArduCopter", "UseSerial": false,
      "LocalHostIp": "172.17.240.1", "UdpIp": "172.17.244.191",
      "UdpPort": 9003, "ControlPort": 9002
    }
  }
}
```

Field names and port directions were checked against
[ArduPilot's AirSim page](https://ardupilot.org/dev/docs/sitl-with-airsim.html).
That page is now archived. Its cross-machine invocation passes `--sim-address`
through **`-A`**, rather than directly as a sim_vehicle option.

## Exact setup and repeat commands

Run PowerShell from the project folder. Use the existing Python executable
directly: `py -0p` did not detect it in the initial environment.

```powershell
& 'C:\Users\mdibr\AppData\Local\Programs\Python\Python311\python.exe' -m venv .venv-airsim
& .\.venv-airsim\Scripts\python.exe -m pip install 'numpy<2' msgpack-rpc-python 'opencv-contrib-python<4.12'
& .\.venv-airsim\Scripts\python.exe -m pip install airsim==1.8.1 pymavlink
# For an identical package set on a fresh Python 3.11 environment:
# Install numpy/msgpack/OpenCV first as above, then:
& .\.venv-airsim\Scripts\python.exe -m pip install -r requirements-airsim.txt
```

The naive `pip install msgpack-rpc-python airsim` failed during metadata
generation with `ModuleNotFoundError: numpy`. Installing imported dependencies
first fixed it. Import, RPC client construction, `pip check`, script syntax,
and both `--help` interfaces passed. Python 3.10 was unnecessary at this stage.

Download from the **Windows** tag (the plain `v1.8.1` tag is Linux):

```powershell
$envDir = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows'
New-Item -ItemType Directory -Force $envDir
curl.exe -L --fail --retry 2 -o "$envDir\AbandonedPark.zip" https://github.com/microsoft/AirSim/releases/download/v1.8.1-windows/AbandonedPark.zip
& .\.venv-airsim\Scripts\python.exe -c "import zipfile; zipfile.ZipFile(r'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark.zip').extractall(r'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows')"
$binaryDir = "$envDir\AbandonedPark\WindowsNoEditor"
Start-Process -FilePath "$binaryDir\AbandonedPark.exe" -ArgumentList '-ResX=960','-ResY=900','-windowed','-log','-ExecCmds=t.MaxFPS 30' -WorkingDirectory $binaryDir -WindowStyle Hidden
```

Archive size verified as 1,269,678,666 bytes, 2,327,866,152 expanded bytes,
2,890 archive entries; extracted successfully. The bundled bootstrap launcher
and actual binary are respectively:

```text
C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark.exe
C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark\Binaries\Win64\AbandonedPark.exe
```

The bootstrap process PID 33620 exposed `MainWindowTitle=Error` and remained
at about 12 MiB working set. RPC readiness failed after 60 seconds.
One direct-binary attempt with `-ResX=960 -ResY=900 -windowed -log` created
PID 33616 at about 21 MiB working set, no useful title and no Saved/Logs output.
There was no evidence of a rendered world or flight. At 07:08 Europe/Paris,
both task-created processes were stopped after verifying their executable
paths belonged to the downloaded environment. ClickHouse remained running.

Existing DLL load probes: `vcruntime140.dll`, `vcruntime140_1.dll`, and
`msvcp140.dll` loaded. `xinput1_3.dll`, `X3DAudio1_7.dll`, `XAPOFX1_5.dll`,
and `D3DCompiler_43.dll` each raised `FileNotFoundError` (module or one of its
dependencies missing). **Inference:** missing legacy runtime components are
a likely prerequisite blocker, but the inaccessible Error dialog's text was
not read, so this is not a confirmed root cause. No installer was launched.

Do not invoke bundled prerequisites/installers without checking whether they
would install Windows-level software; those need user permission.

SimpleFlight run, with Mode B settings active and the environment launched:

```powershell
& .\.venv-airsim\Scripts\python.exe sim_check.py
```

The probe caps FPS with `t.MaxFPS 30`, enables `stat fps`, takes off to NED z=-20,
draws persistent green corridor boundaries, captures a camera image and asks
Unreal for a viewport `Shot`, flies 100 m, hovers 5 seconds and lands. Telemetry
and failure details go to `m4_out/simpleflight.json`. Cleanup attempts to land
and release API control. The default +X route must be assessed for obstacles
in the selected environment; a collision is not counted as a pass.

Resource collection (run concurrently in a separate PowerShell):

```powershell
.\m4_resources.ps1 -Seconds 90
```

It logs total CPU, GPU utilization/VRAM, Unreal working set/CPU time and
ClickHouse container CPU/RAM. It does not infer render FPS from RPC rate.

Mode A attempted WSL commands:

```bash
git clone --depth 1 https://github.com/ArduPilot/ardupilot.git ~/m4-ardupilot
cd ~/m4-ardupilot
git rev-parse HEAD
Tools/environment_install/install-prereqs-ubuntu.sh -y
```

Observed exit code **1**: `Please do not run this script as root; don't sudo it!`
Inspection of the same cloned script also confirms `bionic` is in the rejected
end-of-standard-support list. No regular UID 1000 user was present.
No bypasses, OS upgrades, or old-ArduPilot detours were attempted.

Future Mode A commands on a supported non-root WSL environment (NOT RUN):

```bash
git submodule update --init --recursive
Tools/environment_install/install-prereqs-ubuntu.sh -y
./waf configure --board sitl
./waf copter
# Launch AirSim with Mode A settings first. NAT IPs below must be rediscovered.
Tools/autotest/sim_vehicle.py -v ArduCopter -f airsim-copter --console --out=udp:172.17.240.1:14550 -A "--sim-address=172.17.240.1 --sim-port-in=9003 --sim-port-out=9002"
# MAVProxy console:
param show SIM_GPS*
```

On Windows, discovery first, then an explicitly authorized SITL flight:

```powershell
& .\.venv-airsim\Scripts\python.exe sitl_check.py
& .\.venv-airsim\Scripts\python.exe sitl_check.py --run-sitl-flight
```

`sitl_check.py` is **prepared, syntax/import checked, but not flight tested**.
It discovers runtime SIM_GPS names, confirms parameter writes, takes off in
GUIDED, ramps X offset by 0.5 m per second for 30 seconds in LOITER, logs true
NED and global estimator positions, draws true red/reported blue traces,
requests ALT_HOLD and LAND using COMMAND_LONG DO_SET_MODE, and records matching
COMMAND_ACK and HEARTBEAT latencies. It restores the original glitch parameter
and attempts LAND on cleanup. A 15 m offset is a test stimulus, not a guarantee
of visible drift: estimator rejection may prevent A4 from passing.

## Drift and mode-change evidence

No runtime GPS parameter listing, drift samples, or mode-change ACKs are
available because SITL did not build. Drift distance, visible Unreal drift,
ALT_HOLD latency and LAND latency are **not measured**, not zero.
Source inspection at the recorded commit finds GPS parameter groups `GLTCH`
and `JAM` in `libraries/SITL/SIM_GPS.cpp`; this is not a claim that a runtime
parameter listing was obtained. Runtime discovery must establish full names.

`GLOBAL_POSITION_INT` is the autopilot's fused global position, not raw GPS.
The prepared script also logs `GPS_RAW_INT` when available. It uses the
explicit AirSim origin and a local tangent-plane approximation for horizontal
separation; absolute/global height is not confused with relative NED height.

## Acceptance evidence

PASS means demonstrated, FAIL means the acceptance requirement was not met
in this session. Blocked/unexecuted checks are explicitly distinguished from
observed functional failures below.

| Check | Result | Evidence |
| --- | --- | --- |
| A1 windowed binary smooth at cap | **FAIL — observed launch blocker** | Correct Windows release extracted; bootstrap Error title; no RPC after 60 s; no render/FPS evidence. |
| A2 Python connection, visible corridor, takeoff/hover/land | **FAIL — blocked by A1** | Client imports/construction pass; live client/flight not exercised after stop rule. No corridor screenshot exists. |
| A3 SITL arm/takeoff/hover | **FAIL — prerequisite blocker** | Installer exits 1 under root; installed Ubuntu bionic is also explicitly unsupported. No SITL build. |
| A4 GPS separation with visible drift | **FAIL — blocked by A3** | No runtime SIM_GPS listing, drift log or drift screenshot; no visible-drift claim. |
| A5 ALT_HOLD/LAND ACK + observed mode + latency | **FAIL — blocked by A3** | Neither command sent. ACK results/latencies unavailable. |
| A6 acceptable performance with ClickHouse | **FAIL — not measurable** | ClickHouse running throughout; Unreal never rendered. GPU baseline/final 0%, 0 MiB NVIDIA usage; no Unreal FPS/CPU flight measurement. |

No screenshots are delivered because no simulator scene was available.
No drift.csv, mode_changes.json or simpleflight.json is presented as live
evidence. The scripts will create them on a subsequent successful run.
`m4_out/launch_failure.json` records this session's blocker evidence.

Verified locally: both script syntax checks and `--help`, imports, RPC client
construction and `pip check` pass. The PowerShell resource sampler parses.
Its live performance sampling was not run because A1 failed.

## Problems and changes

- Selected Linux `v1.8.1` initially. Archive inspection showed LinuxNoEditor,
  no Windows executable. Corrected to `v1.8.1-windows`; removed only the
  mistakenly created Linux download/extraction folder to reclaim space.
- Python urllib HTTPS verification failed in one archive probe. Used native
  curl/PowerShell HTTPS, retaining certificate verification.
- Desktop capture helper repeatedly failed: native pipe unavailable, OS error
  2, including after resetting the JS kernel. Alternate desktop entry point
  returned the same error. AirSim camera/Unreal Shot are the remaining evidence
  sources; no visual UI claim is inferred merely from a running process.
- No Windows-level installation performed. Python packages are isolated.
- `.gitignore` now excludes `.venv-airsim`, download names and WindowsNoEditor.
  The working directory itself is not a Git repository (`git status` reports
  no repository), so no commit/diff against Git is available.

## Primary references

- [AirSim v1.8.1 Windows release](https://github.com/microsoft/AirSim/releases/tag/v1.8.1-windows)
- [ArduPilot SITL with AirSim](https://ardupilot.org/dev/docs/sitl-with-airsim.html)
- [ArduPilot prerequisites at the cloned commit](https://github.com/ArduPilot/ardupilot/blob/ed68f4e6aa8e8657f524dfa33469372694758793/Tools/environment_install/install-prereqs-ubuntu.sh)

## Attempt 2 — 2 December 2026, 07:14–07:16 Europe/Paris

### Status and decision

**Stopped at the user-required administrator approval boundary.** Neither
simulator mode is qualified yet. The current demonstrated fallback remains
the 2D map; Mode B can be reconsidered after DirectX installation and an A1/A2
rerun. This is an interrupted repair attempt, not a claim that the authorized
DirectX repair failed. Part 2 and its two-hour clock have not started because
A2 has not passed.

### Exact observed error

AbandonedPark was launched **VISIBLE**, using `-WindowStyle Normal`, with
`-ResX=960 -ResY=900 -windowed`. Launcher PID: **6624**. PowerShell UI Automation
read the dialog, title `Error`, and this exact text (including the blank lines):

```text
The following component(s) are required to run this program:

DirectX Runtime

```

The remaining control label is `OK`. The raw UI Automation names, types and
IDs are preserved in `m4_out/attempt2_error_dialog.json`. This confirms that
the bootstrap launcher reports a DirectX prerequisite; it does not yet prove
that installing it is sufficient for all later simulator checks.

### Authorized changes and prepared installer

- The requested `Engine\Extras\Redist\en-us\UE4PrereqSetup_x64.exe` is absent.
  The original Windows ZIP was also inspected: no bundled prerequisite
  installer is present. Its existing XAudio2_9 redist DLL is not that installer.
- Downloaded **DirectX End-User Runtimes (June 2010)**, Microsoft Download Center
  product version **9.29.1974.1**, from the official page:
  <https://www.microsoft.com/en-us/download/details.aspx?id=8109>.
- Exact binary source (Microsoft domain only):
  <https://download.microsoft.com/download/8/4/a/84a35bf1-dafe-4ae8-82af-ad2ae20b6b14/directx_Jun2010_redist.exe>.
- Saved to
  `C:\Users\mdibr\Downloads\M4-DirectX-June2010\directx_Jun2010_redist.exe`.
  Size **100,275,120 bytes**. Authenticode **Valid**, Microsoft Corporation.
  SHA256:
  `053F76DCBB28802E23341B6A787E3B0791C0FA5C8D4D011B1044172DBF89C73B`.
- Extracted with `/Q /T:C:\Users\mdibr\Downloads\M4-DirectX-June2010\extracted`.
  Extraction exit code **0**. The extractor manifest is `asInvoker`.
- **Not installed.** The extracted `DXSETUP.exe`, file version **4.9.0.0904**,
  also has a **Valid** Microsoft Corporation signature. Its embedded manifest
  explicitly requests **requireAdministrator**. The current process is not
  an administrator. Per the user's instruction, installation was not launched
  and no UAC prompt was triggered or automated.
- Set the explicitly authorized per-app preference under
  `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`, value name
  `C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark\Binaries\Win64\AbandonedPark.exe`,
  REG_SZ value **`GpuPreference=2;`**. There was no prior value for this binary;
  the value was read back successfully. GPU use remains untested until launch.
  Prior/new values: `m4_out/attempt2_gpu_preference.json`.
- The four legacy DLL load probes still fail before installation. Exact
  exceptions: `m4_out/attempt2_dll_probe.json`.

Installer details/signatures/elevation evidence are preserved in
`m4_out/attempt2_prerequisites.json`. No Windows packages have been installed
in Attempt 2, and no WSL distro or firewall changes were made.

### Required user administrator step

Run the following file as administrator and approve the Windows UAC prompt
for the verified publisher **Microsoft Corporation**, then complete the
DirectX setup wizard:

```text
C:\Users\mdibr\Downloads\M4-DirectX-June2010\extracted\DXSETUP.exe
```

After the user reports completion, recheck all four DLLs, activate the saved
Mode B settings, relaunch visibly, allow 120 seconds for RPC, run
`Test-NetConnection 127.0.0.1 -Port 41451`, then run `sim_check.py` and the
requested second flight with concurrent `m4_resources.ps1 -Seconds 90`.
Part 2 is dependent on A2 passing; its installation/build was not started.

### Acceptance checks at this approval boundary

FAIL below means not demonstrated in this attempt; blocked checks were not
executed. None has been promoted to PASS from setup or source inspection.

| Check | Result | Attempt 2 evidence |
| --- | --- | --- |
| A1 | **FAIL — still blocked** | Visible launcher reports DirectX Runtime required. Repair awaits administrator step; post-repair 120 s test not yet run. |
| A2 | **FAIL — blocked by A1** | No client connection, flight or corridor screenshot attempted. |
| A3 | **FAIL — not started** | New Ubuntu-22.04 installation is gated on A2. Existing Ubuntu-18.04 untouched. |
| A4 | **FAIL — blocked by A3** | No GPS ramp, separation samples, drift screenshot or visible-drift observation. |
| A5 | **FAIL — blocked by A3** | ALT_HOLD/LAND commands not sent; ACK results and latencies unavailable. |
| A6 | **FAIL — not measured** | ClickHouse is running; no working Unreal scene for performance sampling. |

No drift summary or mode-change latency can be reported yet. No corridor or
drift screenshot exists. The existing probe scripts were not changed.

### Final service check

`docker ps` at approximately **07:16 Europe/Paris** reports `clickhouse Up 2
hours`, publishing 8123 and 9009. Both existing MinIO containers also remain
running. Full output: `m4_out/attempt2_docker_ps.txt`.
No `wsl --shutdown`, `.wslconfig` edit, data-venv/dataset change, or service
restart was performed.

## Attempt 3 — 2 December 2026, resumed 07:21 Europe/Paris

### DirectX repair verified

The user reported installation complete. All four DLLs now load successfully.
Observed System32 versions (`m4_out/attempt3_installed_runtimes.json`):

| DLL | File version |
| --- | --- |
| xinput1_3.dll | 9.18.944.0000 |
| X3DAudio1_7.dll | 9.28 (DXSDK_FEB10.100204-0932) |
| XAPOFX1_5.dll | 9.29 (DXSDK_JUN10.100602-0421) |
| D3DCompiler_43.dll | 9.29.952.3111 |

The installer name, Microsoft-only source URL, package version, signatures and
SHA256 remain recorded in Attempt 2. Installation was performed by the user,
not silently inferred from the downloaded file. No further Windows packages
were installed by this attempt.

### A1/A2: live SimpleFlight result

Activated the existing `m4_out/settings-mode-b.json` at
`C:\Users\mdibr\Documents\AirSim\settings.json`, then launched visibly:

```powershell
$binaryDir = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor'
Start-Process -FilePath "$binaryDir\AbandonedPark.exe" -ArgumentList '-ResX=960','-ResY=900','-windowed' -WorkingDirectory $binaryDir -WindowStyle Normal
Test-NetConnection 127.0.0.1 -Port 41451 -InformationLevel Detailed
```

Port 41451 opened within the 120-second window. `TcpTestSucceeded=True`.
Engine initialization completed in 12.90 s; the log explicitly selected
**NVIDIA GeForce RTX 3070 Laptop GPU**. Actual render initially used 1280x720;
`sim_check.py` now applies `r.SetRes 960x900w` after connecting. Saved viewport
images are 960x900 (with the environment's letterboxing).

Successful full run command:

```powershell
& .\.venv-airsim\Scripts\python.exe sim_check.py --out m4_out\attempt3-run7
# Concurrent sampler, in a separate PowerShell:
.\m4_resources.ps1 -Seconds 90 -OutputPath m4_out\attempt3-run7-resources.json
```

The final probe reports **PASS**, exit code 0. Evidence:
`m4_out/attempt3-run7/simpleflight.json` (also copied to
`m4_out/simpleflight.json`) and `m4_out/attempt3-run7-console.txt`.

| Event | Elapsed seconds | NED position / observation |
| --- | --- | --- |
| 20 m takeoff | 11.750 | x=0, y=0, z=-20.075 |
| Corridor height | 25.360 | x=0, y=0, z=-60.077 |
| 100 m endpoint | 49.344 | x=100.158, y approximately 0, z=-60.503 |
| Hover after 5 s | 54.344 | x=100.338, y approximately 0, z=-60.528 |
| Return home | 76.485 | x=-0.114, y approximately 0, z=-60.493 |
| Landing approach | 89.125 | z=-2.825 |
| Ground confirmed before disarm | 121.828 | x=-0.100, z=2.578, fresh ground contact and near-zero velocity |
| Landed after ground disarm | 122.828 | same position; landed_state=0 (Landed) |

Baseline settled ground z was 2.568. Ground contact is distinguished from a
collision during the aerial route. No new aerial collision was observed in
the successful run.

### Route and client problems fixed

The first low +X route hit **SM_Tree2** at x approximately 51.2, z approximately
-20.6. Its failure and image are retained in `attempt3-run1`. As authorized,
the route height was changed to **60 m**; the initial takeoff check remains
20 m. The route returns to the clear launch area before descending and landing,
instead of landing in the distant tree line. `--route-height` can override
the default. No collision setting, scene obstacle, or physics was disabled.

AirSim's collision report can retain a spawn/previous-contact record. The
probe now logs collision timestamps and object names and only treats contact
newer than flight start as a flight event. Actual endpoint errors still fail.
The probe also waits for spawn motion to settle before arming/takeoff.

**Landing limitation/workaround:** `landAsync` returned a successful result
while still above ground in earlier runs, then SimpleFlight kept
`landed_state=Flying` even when stationary on the ground while armed. The
final run logged three landing RPC results: true at 89.875 s, false at
110.375 s, true at 120.828 s. It uses bounded retries and requires fresh upward
ground-contact normal, height within 0.4 m of the settled launch ground, and
speed below 0.1 m/s before disarming. Only then does it require the reported
Landed state. It never counts an airborne disarm/drop as a passing landing.
Earlier failed runs and the transient reset-motion takeoff failure remain
under `attempt3-run1` through `attempt3-run6`.

The installed msgpack RPC Future `.join()` only waits; it does not propagate
RPC errors. Flight calls now use `.get()` and check observed position/state.
The final script completed a live flight after these changes.

Relevant upstream source inspected without building or changing AirSim:
[landing task](https://github.com/microsoft/AirSim/blob/v1.8.1/AirLib/src/vehicles/multirotor/api/MultirotorApiBase.cpp),
[SimpleFlight state detection](https://github.com/microsoft/AirSim/blob/v1.8.1/AirLib/include/vehicles/multirotor/firmwares/simple_flight/firmware/OffboardApi.hpp).
The measured behavior above is the acceptance evidence; source inspection
alone is not counted as a pass.

### Screenshots and performance

- `m4_out/corridor.png`: actual chase viewport with persistent green corridor;
  copied from the successful run's `corridor-viewport.png`.
- `m4_out/fps-viewport.png`: actual viewport showing **30.00 FPS / 33.33 ms**
  during the successful run. An earlier capped frame also shows 30 FPS in
  `attempt3-run4/corridor-viewport.png`.
- `attempt3-run7/corridor.png`: AirSim onboard camera image, separate from
  the chase viewport. No generated or synthetic evidence images were used.
- Resource sampler ran for the requested 90 s during the repeat flight:
  13 samples, 07:34:13–07:35:38. Summary in
  `m4_out/attempt3_resource_summary.json`.

| Resource | Minimum | Mean | Maximum |
| --- | --- | --- | --- |
| Total CPU | 35% | 55.2% | 76% |
| NVIDIA GPU | 26% | 57.8% | 100% |
| NVIDIA VRAM | 1016 MiB | 1016.8 MiB | 1017 MiB / 8192 |
| Unreal process working set | 442.0 MiB | 449.1 MiB | 465.8 MiB |

ClickHouse CPU samples ranged 5.42–45.89% in Docker's container CPU metric;
that is not directly the same scale as total host CPU. Docker reported
`RAM=0B / 0B`, which is treated as unavailable accounting, not zero usage.
Performance is acceptable for this 30 FPS SimpleFlight demo: the sampled
flight completed, capped frames were observed, and ClickHouse stayed running.
GPU reached 100% briefly; this does not establish performance headroom for
SITL or forecasting under simultaneous production-like load. Startup had one
GPU catch-up warning, before the capped flight.

The prebuilt scene displays `LIGHTING NEEDS TO BE REBUILT (10 unbuilt objects)`.
This is retained as a known visual warning; no Unreal source build was attempted.

### Mode A setup (in progress)

The two-hour Mode A time box began at approximately **07:36:27 Europe/Paris**,
deadline approximately **09:36:27**. After A2 passed, issued:

```powershell
wsl --install -d Ubuntu-22.04 --no-launch
```

Output is being preserved in `m4_out/attempt3_wsl_install.txt`. The existing
Ubuntu-18.04 and Docker distros have not been modified. No shutdown or global
networking change was requested.

Current acceptance status: A1 **PASS**, A2 **PASS**, A6 **PASS for measured
SimpleFlight workload**. A3–A5 are pending the new distro/setup, not passed.
No Mode A drift or mode-change latency is available yet. **Mode B is now a
working fallback**, described as a scripted workflow demo; the final A/B
decision is pending the bounded Mode A attempt.

Mode A setup progress through 07:54:

- `wsl --install -d Ubuntu-22.04 --no-launch` succeeded, no administrator/UAC
  prompt. New distro: Ubuntu 22.04.5, Python 3.10.12.
- Created `ardu` (UID 1000), with `ardu ALL=(ALL) NOPASSWD:ALL` in that
  distro's `/etc/sudoers.d/ardu` (0440; `visudo -cf` and `sudo -n true` passed).
  Set `[user] default=ardu` in its `/etc/wsl.conf`, preserving `[boot]`.
  Applied `wsl --manage Ubuntu-22.04 --set-default-user ardu`; a new
  `wsl -d Ubuntu-22.04 -- whoami` reports `ardu`. This is not `.wslconfig`.
- Recursive clone is `/home/ardu/ardupilot`, commit
  `ed68f4e6aa8e8657f524dfa33469372694758793`. The first checkout was interrupted;
  restored only this fresh task-created checkout with
  `git restore --source=HEAD --staged --worktree :/`, then completed
  `git submodule update --init --recursive`.
- `DO_AP_STM_ENV=0 Tools/environment_install/install-prereqs-ubuntu.sh -y`
  completed successfully. Only the unused STM32 hardware toolchain was
  skipped; GUI/MAVProxy and SITL dependencies were installed. Exact installed
  package inventories: `m4_out/attempt3_ubuntu22_packages.txt` and
  `m4_out/attempt3_ubuntu22_python.txt`. Installation transcript:
  `m4_out/attempt3_prerequisites.txt`. Cleared only this new distro's apt
  download cache after package installation to reuse space for compilation.
- NAT IPs remain Windows `172.17.240.1`, WSL `172.17.244.191`.
  Temporary Python UDP listeners on Windows received actual test datagrams
  from the new distro on **9002 and 14550**. Evidence:
  `m4_out/attempt3_udp_probe.txt`. Required ports were unoccupied and outside
  Windows' UDP exclusion ranges. No firewall changes were necessary for this
  test; no Private/Public profile was changed. WiFi is Public.
- One redundant WSL status command timed out (`Wsl/Service/0x8007274c`) during
  dependency unpacking. The running installer continued and subsequently
  completed; no WSL restart was used.
- Stopped only the completed, landed SimpleFlight simulator processes to
  free resources for the build. Active settings remain Mode B until the
  pending Mode A launch.
- Configuration passed using GCC **11.4.0**, native SITL toolchain; building
  ArduCopter with four jobs. Transcript: `m4_out/attempt3_sitl_build.txt`.

```bash
cd ~/ardupilot
. ~/.profile
./waf configure --board sitl
./waf copter -j4
```

### Mode A build/startup and user-requested pause — 08:08:53 Europe/Paris

**PAUSED at the user's explicit request: "can I pause for now and come back
later when possible?"** No autonomous continuation is scheduled. Resume only
when asked. The time box had used about **32 min 26 s**, leaving approximately
**87 min 34 s of active Mode A work**. The pre-pause 09:36 wall-clock deadline
is retained as history; do not count the requested pause as active work or
reset the remaining allowance to a fresh two hours on resume.

Build **PASS**, exit code 0, `copter finished successfully (9m5.861s)`.
Binary `/home/ardu/ardupilot/build/sitl/bin/arducopter`, approximately 6 MiB.
Commit remains `ed68f4e6aa8e8657f524dfa33469372694758793`.

Activated the Mode A settings with the rediscovered, unchanged NAT IPs, then
launched AirSim visibly before SITL. The first launch was unsuccessful:
the actual backend command included `--sim-address=172.17.240.1` followed by
`--sim-address=127.0.0.1`. Inspection of this ArduPilot commit shows that
sim_vehicle appends its top-level `--sim-address` after the `-A` arguments.
The archived documentation's `-A` example alone is insufficient on this build.
The nested PowerShell/bash invocation also did not preserve all intended port
arguments. MAVProxy then exited when its non-interactive input closed.

Fixed the launch using a reusable Bash script with preserved quoting,
top-level `--sim-address`, `--no-rebuild`, `--no-extra-ports`, and MAVProxy
`--daemon` (no interactive stdin needed, while the console module is loaded):

```powershell
wsl -d Ubuntu-22.04 -u ardu -- bash '/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'
```

The script discovers the Windows gateway and runs:

```bash
Tools/autotest/sim_vehicle.py -v ArduCopter -f airsim-copter \
  --console --no-rebuild --no-extra-ports \
  --sim-address="$WINDOWS_SIM_IP" --out="udp:$WINDOWS_SIM_IP:14550" \
  -A "--sim-address=$WINDOWS_SIM_IP --sim-port-in=9003 --sim-port-out=9002" \
  --mavproxy-args="--daemon"
```

Second startup detected vehicle **1:1**, mode **STABILIZE**, and downloaded
**1,415 parameters**. SITL PID 415 bound UDP 9003 and TCP 5760; AirSim PID
16148 bound Windows `172.17.240.1:9002`. These task PIDs were subsequently stopped.
Transcripts: `m4_out/attempt3_mode_a_console.txt` (failed first launch) and
`m4_out/attempt3_mode_a_console2.txt` (connected second launch).

Read-only discovery **PASS**, exit code 0:

```powershell
& .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\attempt3-mode-a
```

Actual runtime names include **SIM_GPS1_GLTCH_X/Y/Z**, **SIM_GPS1_JAM**,
**SIM_GPS1_GLTV_X/Y/Z**, and GPS1 enable/type/rate/noise fields. GPS1 is enabled;
GPS2/3/4 are disabled. Glitch and jam initial values are zero. Full real listing:
`m4_out/attempt3-mode-a/sitl_gps_params.json`; console evidence:
`m4_out/attempt3_mode_a_discovery.txt`. These are runtime findings, superseding
the earlier source-only inference.

**Not yet demonstrated:** Mode A arming/takeoff/hover, GPS disturbance, visible
drift, ALT_HOLD/LAND ACKs and mode latencies, Mode A performance. No Mode A arm
or flight command was sent. The ad-hoc AirSim RPC readiness/cap/ground-truth
probe had not yielded a result before the pause, so it is not counted as passed.

Issues to investigate after resuming:

- MAVProxy repeatedly logged `Warning, time moved backwards. Restarting timer.`
  after the second connection. Check AirSim/SITL simulation-time progression
  before flight, and confirm sensing RPC is responsive.
- MAVProxy emitted a Matplotlib Axes3D import warning and an SRTM file-list
  decoding warning. Heartbeat and parameter discovery nevertheless worked.
  Do not assume these warnings are the cause of the timing problem.

Pause cleanup: stopped only task-created AirSim and new-distro SITL/MAVProxy/
xterm processes (AirSim first). No WSL shutdown or distro restart. The Mode A
configuration remains active in Documents; on resume start AirSim first, then
`launch_mode_a.sh`, or restore the saved Mode B settings if selecting fallback.
ClickHouse and both MinIO containers were confirmed running with `docker ps`;
output saved in `m4_out/attempt3_paused_docker_ps.txt`.

Acceptance at pause: **A1 PASS, A2 PASS, A6 PASS for measured SimpleFlight**;
**A3/A4/A5 PENDING (unexecuted, explicitly paused)**. Current usable demo is
**Mode B, scripted workflow demo**. Final Mode A decision awaits resumed tests.
No drift log or mode-change latency is claimed.

## Attempt 4 — resumed and explicitly retried, 2 December 2026 — FINAL

### Decision and acceptance

**MODE A is the demo. A1–A5 passed, and A6 passed for the measured workload.**
Use the same prebuilt AirSim environment with ArduCopter SITL as the controller.
Mode B remains a verified fallback; if used, call it a scripted workflow demo.
The forecast/agent/human-Approve application is outside this simulator spike;
these authorized probe scripts do not implement that application gate.

| Check | Result | Final evidence |
| --- | --- | --- |
| A1 | **PASS** | Visible windowed AbandonedPark on RTX 3070; actual viewport shows 29.99–30.00 FPS at the cap. `m4_out/drift.png` and earlier FPS viewport. |
| A2 | **PASS** | SimpleFlight complete run7 exit 0: takeoff, visible persistent green corridor, 100 m flight, hover, return and observed landing/disarm. `m4_out/simpleflight.json`, `m4_out/corridor.png`. |
| A3 | **PASS** | Normal arm ACK accepted, GUIDED takeoff to 20 m above launch, then actual LOITER hover. Corrected Mode A run6 exit 0; baseline true height 19.991–19.995 m. |
| A4 | **PASS** | Actual LOITER throughout all 30 ramp samples, RC3=1500, height 19.978–20.015 m; true drift 14.340 m, final fused separation 14.652 m; actual Unreal red/blue traces and CSV. |
| A5 | **PASS** | ALT_HOLD and LAND ACK result 0 plus new mode observed in HEARTBEAT; measured latencies below. Actual mode recorded in every sample. LAND touched raised scene geometry and disarmed. |
| A6 | **PASS, measured case only** | Mode A plus running ClickHouse, 90 s sampler: mean CPU 57.2%, mean GPU 38.0%, ~850 MiB VRAM, viewport 29.99 FPS. This is not a forecast/LLM concurrency load test. |

The final qualifying run is **`m4_out/attempt4-mode-a-run6`**, console
`m4_out/attempt4_mode_a_flight6.txt`, process exit code **0**. Earlier failed or
invalid exploratory runs are retained and are not used to qualify A4.

### Versions, configuration and reproducible commands

- AirSim **v1.8.1-windows**, prebuilt AbandonedPark, release commit `9623514`;
  same binary as Mode B, no AirSim/Unreal source compilation.
- ArduPilot commit **`ed68f4e6aa8e8657f524dfa33469372694758793`**, built natively
  in Ubuntu-22.04 as `ardu`, GCC **11.4.0**. Wire firmware version
  **0x04080000 (4.8.0 development)**. `git describe` returns
  `ArduPilot-4.6.0-beta1-10212-ged68f4e6aa`; that old reachable tag is not the
  running firmware's semantic version. Firmware reply is preserved in
  `m4_out/attempt4_final_state.json`.
- Linux Python **3.10.12**, MAVProxy **1.8.75**, pymavlink **2.4.50**. Full
  package inventories remain linked in Attempt 3.
- Windows Python **3.11.0**, separate `.venv-airsim`, airsim **1.8.1**,
  pymavlink **2.4.50**; `requirements-airsim.txt` records the full lock.
- NAT IPs verified unchanged: Windows **172.17.240.1**, WSL **172.17.244.191**.
  AirSim receives motor controls on Windows UDP **9002**, sends sensors to WSL
  UDP **9003**; Windows MAVLink listener UDP **14550**; AirSim RPC TCP **41451**.
- No Windows firewall rule or network-profile change was required. Actual UDP
  reachability and live telemetry were observed; no mirrored networking or
  `.wslconfig` change. Existing Ubuntu-18.04 was not modified.

**Final AirSim settings** are `m4_out/settings-mode-a.json` and
`m4_out/settings-mode-b.json`; their complete JSON is shown earlier in this
report. Mode A retains the explicit origin -35.363261, 149.165230, altitude
583, and Drone1 ArduCopter/NAT ports. Mode B retains SimpleFlight. The active
Documents settings are Mode A. Both use the same prebuilt environment.

Current ArduPilot timing configuration, saved as `m4_out/mode-a-timing.parm`:

```text
SCHED_LOOP_RATE 100
SIM_GPS1_HZ 10
GPS1_RATE_MS 100
GPS1_DELAY_MS 200
```

These are supported simulation/controller timing settings, not arming-check
bypasses. No force-arm value was used; no `ARMING_CHECK` disable was applied.
The default 300 Hz loop demanded a gyro feed above 540 Hz, while the bridge
supplied approximately 333 Hz and the initial main loop ran around 222 Hz.
Changing to 100 Hz cleared those errors. GPS still rejected arming until its
20 ms frame-default delay was aligned with measured message ages (mean ~93 ms,
peak ~232 ms in the diagnostic sample). Normal arm ACK then became accepted.
Actual final values were read back in `m4_out/attempt4_actual_timing_params.json`.
Diagnostic transcripts are retained as `attempt4_prearm_check.txt`,
`attempt4_prearm_100hz.txt`, `attempt4_gps_timing_log.txt`,
`attempt4_gps_delay_summary.txt`, and `attempt4_gps_delay_check.txt`.

Repeat from the project folder (rediscover IPs and update the JSON if changed):

```powershell
Copy-Item m4_out\settings-mode-a.json "$env:USERPROFILE\Documents\AirSim\settings.json"
$binaryDir = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor'
Start-Process -FilePath "$binaryDir\AbandonedPark.exe" -ArgumentList '-ResX=960','-ResY=900','-windowed','-ExecCmds="t.MaxFPS 30,r.SetRes 960x900w"' -WorkingDirectory $binaryDir -WindowStyle Normal
# AirSim FIRST, then SITL. Do not wait indefinitely for RPC in lockstep mode.
wsl -d Ubuntu-22.04 -u ardu -- bash '/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'
```

`launch_mode_a.sh` sources the new user's profile, discovers the Windows
gateway, copies the timing file to `/home/ardu/m4-mode-a-timing.parm`, and uses
the corrected top-level `--sim-address`, `--no-rebuild`, `--no-extra-ports`,
`--console`, `--mavproxy-args="--daemon"`, UDP output and `-A` ports. Allow
startup GPS/EKF health to settle; a too-early arm attempt is correctly rejected.
Do not bypass that rejection. A ready instance accepted normal arm requests.

In a second PowerShell, discovery first, then the authorized simulated flight:

```powershell
& .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\mode-a-new-run
& .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\mode-a-new-run --run-sitl-flight
# In another PowerShell while flying:
.\m4_resources.ps1 -Seconds 90 -OutputPath m4_out\mode-a-new-resources.json
```

Use a new output directory per run. Failed setup/arming must be diagnosed from
actual status text. Current scripts are simulation probes, not a generic
hardware flight client. For Mode B, copy settings-mode-b.json instead, launch
the same binary, then run `sim_check.py` as documented in Attempt 3.

### Corrected experiment and drift result

The final run contains **115 finite samples**, in `drift.csv`, plus per-sample
`drift_samples.jsonl` for interruption recovery and `experiment_config.json`.
Convenience copies: `m4_out/drift.csv`, `m4_out/mode_changes.json`, and
`m4_out/sitl_gps_params.json`. Summary: `m4_out/mode_a_summary.json`.

| Phase | Samples | Actual mode | True height above launch |
| --- | --- | --- | --- |
| Takeoff/hover | 30 | GUIDED | Reached approximately 20 m |
| Baseline | 5 | LOITER | 19.991–19.995 m |
| GPS ramp | 30 | LOITER | 19.978–20.015 m |
| Mode response | 5 | ALT_HOLD | 19.985–19.995 m |
| Descent/contact | 45 | LAND | Descended onto a raised ride platform |

During the baseline, mean true-to-fused horizontal separation was **0.016 m**.
The ramp applied **30 steps of 0.5 m**, nominally one per second; recorded ramp
samples span about 30.67 s. During it, the drone physically moved **14.340 m**
from its baseline position while holding height. Final true-to-fused separation
was **14.652 m**, and true-to-raw-GPS separation was **15.209 m**. The different
values reflect estimator filtering and sampling age, not identical signals.

True north moved from approximately -1.158 m at the end of baseline to
-15.498 m at the end of the ramp, while the fused reported position remained
near the baseline. This is visible in the actual Unreal traces and in the
measured plot. `GLOBAL_POSITION_INT` is explicitly the **fused global position**,
not raw GPS; `GPS_RAW_INT` is also logged and analysed separately.

**Important corrections to the original spike script:**

- This build's `SIM_GPS1_GLTCH_X/Y` are **latitude/longitude degree offsets**,
  while Z is metres. The initial script incorrectly treated X as metres. The
  invalid exploratory run produced excessive geographic jumps and is excluded
  from the qualifying result. The corrected X command is
  `degrees(offset_metres / 6378137)`, max approximately **0.0001347473 degrees**
  for 15 m, with strict float acknowledgement tolerance. Actual source applying
  offsets: `libraries/SITL/SIM_GPS.cpp` at the recorded commit.
- AirSim `getHomeGeoPoint` returns NaNs for this prebuilt ArduCopter API. The
  corrected probe uses the **actual server** `getSettingsString()` explicit
  `OriginGeopoint`, verifies finite values before arming, and records the source.
  It does not silently substitute a guessed home. Projection uses the same
  6,378,137 m local tangent-plane radius for the short test distances.
- LOITER and ALT_HOLD use pilot throttle for altitude. The SITL default RC3
  **1000** commanded descent in the earlier finite-data run. The qualifying
  run maintains **RC3=1500** through these phases, reads that value back from
  telemetry, then releases the override before LAND and on cleanup. This is
  neutral pilot throttle for the requested hover, not a flight-mode bypass.
- Samples record the **actual heartbeat mode**, so a commanded phase label
  alone is not taken as evidence that LOITER/ALT_HOLD persisted.

After the final run, `SIM_GPS1_GLTCH_X` was read back as **0.0**, the throttle
override was released, and HEARTBEAT confirmed **disarmed** in LAND. Exact
final state is `m4_out/attempt4_final_state.json`.

### Mode-change timings and observed behavior

Times below are **Europe/Paris (UTC+1), 2 December 2026**. ACK result **0** means
accepted. Receive latencies are measured at the Windows client, not internal
controller transition times.

| Mode | Command sent, local | ACK | Sent-to-ACK | Sent-to-observed HEARTBEAT |
| --- | --- | --- | --- | --- |
| ALT_HOLD | 16:30:44.434667 | 0 | **15.019 ms** | **16.019 ms** |
| LAND | 16:30:49.891273 | 0 | **57.577 ms** | **58.578 ms** |

These report values are differences between the recorded UTC sent/ACK/observed
timestamps. The original `time.monotonic()` fields in the raw JSON use Windows
GetTickCount64 with **15.625 ms resolution**; a raw zero means below that clock's
granularity, not zero network latency. Raw fields are retained. The final script
now uses high-resolution `time.perf_counter()` (QueryPerformanceCounter) for
future latency measurements; that diagnostic-only change was syntax checked
after the successful flight. No additional flight was needed to repeat the
already demonstrated mode transitions.

In ALT_HOLD, neutral throttle kept altitude near 20 m while lateral motion
continued: approximately **1.13 m** between the first and last of its five
logged samples. It did not recover the displaced horizontal track. LAND then
descended and contacted **`BP_DaisyTop_Rotating_536`**, a raised park ride surface,
at true NED z=-1.605 m (about **4.17 m above the original launch ground plane**).
The simulator became stationary and the autopilot subsequently disarmed.
This is an observed landing on scene geometry, **not** a claim of a touchdown
on the original terrain plane or guaranteed obstacle-free landing under bad GPS.

### Visual evidence and performance

- **`m4_out/drift.png`**: inspected actual Unreal chase viewport, red true trace
  versus blue fused-position trace, FPS overlay **29.99 / 33.34 ms**. Source
  `ScreenShot00010.png`, captured 16:30:44 during the final ramp. This is not a
  generated or composited picture.
- `m4_out/corridor.png`: verified SimpleFlight green-corridor chase screenshot.
- `m4_out/drift_plot.png` and `.svg`: plots computed from the measured CSV,
  with red true north and blue fused reported north plus separation over time.
  These are labelled data plots, separate from the actual simulator screenshot.
- `m4_out/attempt4-mode-a-run6/drift.png`: the lower-resolution onboard image.

Mode A's 90-second resource sample contains 13 observations, from
16:29:47–16:31:14, spanning takeoff/hover, GPS ramp, ALT_HOLD and LAND, with
ClickHouse running:

| Resource | Minimum | Mean | Maximum |
| --- | --- | --- | --- |
| Total host CPU | 32% | 57.2% | 95% |
| NVIDIA GPU | 32% | 38.0% | 42% |
| NVIDIA VRAM | 849 MiB | 849.8 MiB | 854 MiB / 8192 |
| Unreal process working set | 468.4 MiB | 480.5 MiB | 504.9 MiB |

Raw data: `m4_out/attempt4_mode_a_flight6_resources.json`. A6 is a pass for this
specific capped simulator + ClickHouse workload. Forecast inference, an LLM
agent and production-like database load were not all run concurrently, and
CPU headroom should not be inferred from the mean alone. Docker's 0B/0B memory
accounting remains unavailable data.

### Completion and service preservation

The user explicitly resumed after the earlier pause, and later explicitly
requested another retry. The final run's actual local timestamps are
16:29–16:32; it is not represented as completion before the earlier suspended
wall-clock deadline. No background continuation is pending now.

Verified final state: GPS offset restored, RC override released, autopilot
disarmed. Then stopped only task-created AirSim first, followed by new-distro
SITL/MAVProxy/xterm. Active AirSim settings remain Mode A for the next launch.
No WSL shutdown/restart, `.wslconfig` edit, firewall/profile change, security
disable, Visual Studio installation, Unreal/AirSim build, data-venv/dataset
modification, or Docker service restart was performed.

Final `docker ps` at **16:40:44 Europe/Paris** confirms `clickhouse Up 12 hours`,
ports 8123/9009, plus both original MinIO containers still running. Full output:
**`m4_out/final_docker_ps.txt`**. The simulator processes are stopped to leave
machine resources available. `M4_AGENT_HANDOFF.txt` is updated to this completed
state for future follow-up work.
````

### 3.6 `M4_AGENT_HANDOFF.txt`
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\M4_AGENT_HANDOFF.txt`

```text
M4 SIMULATOR HANDOFF — COMPLETED, MODE A SELECTED
Updated 2 December 2026 after final checks, Europe/Paris.

Workspace:
C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack

Read the FINAL Attempt 4 section of M4_SIMULATOR_NOTES.md and
m4_out/mode_a_summary.json first. Earlier STOP/pause/pending statements in the
history are superseded. There is NO unfinished required work or autonomous
continuation pending. If the user asks for follow-up/rerun, continue from this
verified state; do not reinstall everything or repeat the failed experiments.

RESULT
A1-A6 PASS for the measured simulator + ClickHouse workload. MODE A is the demo:
prebuilt AirSim renders, ArduCopter SITL is the controller, commands use MAVLink.
Mode B SimpleFlight is also verified; if selected call it a "scripted workflow
demo" with no ArduPilot claims. The future forecast/Mistral/human-Approve app
was NOT implemented in this spike. No real aircraft or GNSS/RF transmission.

FINAL EVIDENCE
- Final Mode A run: m4_out/attempt4-mode-a-run6, exit 0; 115 finite samples.
- True horizontal drift during 30 x 0.5 m GPS-offset steps: 14.340 m.
- End-ramp separation: fused GLOBAL_POSITION_INT 14.652 m; GPS_RAW_INT 15.209 m.
- All 30 ramp samples actually LOITER, RC3=1500, height 19.978-20.015 m.
- ALT_HOLD ACK accepted, ~15 ms; observed HEARTBEAT ~16 ms.
- LAND ACK accepted, ~58 ms; observed HEARTBEAT ~59 ms.
- These reported latencies are recorded UTC timestamp differences. Old raw
  monotonic fields have Windows GetTickCount64 15.625 ms granularity. Final
  sitl_check.py now uses perf_counter for future high-resolution measurements.
- LAND contacted raised BP_DaisyTop_Rotating_536 scenery, about 4.17 m above the
  original launch plane, became stationary and DISARMED. Do not claim a landing
  on the original terrain plane or guaranteed obstacle avoidance under bad GPS.
- GPS offset read back 0.0, RC override released, final armed=false.
- Mode A 90-second sample: CPU mean 57.2%, max 95%; GPU mean 38%, max 42%;
  ~850 MiB/8192 VRAM; viewport 29.99 FPS. Not a forecast/LLM concurrency load test.
- m4_out/drift.png = actual Unreal red/blue trace screenshot with FPS overlay.
- m4_out/corridor.png = actual green SimpleFlight corridor screenshot.
- m4_out/drift_plot.png / .svg = measured-data plots, NOT simulator screenshots.
- m4_out/drift.csv, mode_changes.json, sitl_gps_params.json = convenience copies.
- m4_out/attempt4_final_state.json and final_docker_ps.txt = cleanup evidence.
- M4_SIMULATOR_NOTES.md = full versions, commands, history, PASS evidence,
  problems/fixes and final decision. M4 summary/plot scripts are in m4_out.

CURRENT MACHINE STATE
All task AirSim/SITL/MAVProxy/xterm processes are STOPPED, after verified disarm.
ClickHouse and both original MinIO containers remain running. Final docker ps
was at 16:40:44 Europe/Paris, ClickHouse Up 12 hours. No WSL shutdown/restart.
Documents\AirSim\settings.json remains MODE A. Saved settings for BOTH modes:
m4_out/settings-mode-a.json and m4_out/settings-mode-b.json.

ENVIRONMENT
AirSim v1.8.1-windows, release commit 9623514 (plain v1.8.1 is LINUX).
Prebuilt root:
C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor
Launcher: <root>\AbandonedPark.exe
Real binary: <root>\AbandonedPark\Binaries\Win64\AbandonedPark.exe
Logs: <root>\AbandonedPark\Saved\Logs\AbandonedPark.log
Shots: <root>\AbandonedPark\Saved\Screenshots\WindowsNoEditor
GPU preference for the real binary is GpuPreference=2; (RTX 3070 verified).
DirectX June 2010 runtime was installed BY THE USER. All four missing DLLs now
load. Official Microsoft URL, signature, versions/hash are in Attempt 2/3 notes.
Do not reinstall unnecessarily. No Unreal/AirSim compilation or Visual Studio.

Windows Python 3.11.0: .venv-airsim\Scripts\python.exe. AirSim client 1.8.1,
pymavlink 2.4.50; exact dependencies in requirements-airsim.txt. Data .venv
is unrelated and was not modified. Workspace is not a Git repository.

NEW WSL distro: Ubuntu-22.04 (22.04.5), default user ardu UID 1000, passwordless
sudo verified. Python 3.10.12, GCC 11.4.0, MAVProxy 1.8.75, pymavlink 2.4.50.
ArduPilot /home/ardu/ardupilot, commit ed68f4e6aa8e8657f524dfa33469372694758793.
Wire firmware 0x04080000 = 4.8.0 development. Native build PASSED in 9m5.861s.
Binary: /home/ardu/ardupilot/build/sitl/bin/arducopter (~6 MiB).
Prereqs completed with DO_AP_STM_ENV=0 (no unused STM32 hardware toolchain).
Exact Linux/Python inventories and build/install transcripts are in m4_out.
Existing Ubuntu-18.04 remains untouched; ALWAYS explicitly select Ubuntu-22.04.

NETWORK AND STARTUP
Existing NAT, not mirrored. Last IPs: Windows 172.17.240.1, WSL 172.17.244.191.
Rediscover with ip route show default and hostname -I inside new distro before
rerun. Update Mode A JSON if changed. AirSim RPC TCP 41451, Windows motor-control
UDP 9002, WSL sensor UDP 9003, Windows MAVLink UDP 14550. Actual UDP delivery was
verified; no firewall/profile changes were necessary. Leave ClickHouse TCP
8123/9009 and MinIO TCP 9000/9001 alone.

For user-requested Mode A rerun:
1. Copy saved Mode A settings to C:\Users\mdibr\Documents\AirSim\settings.json.
   OriginGeopoint = -35.363261,149.165230, altitude 583. Vehicle Drone1,
   ArduCopter, UseSerial=false, LocalHostIp Windows IP, UdpIp WSL IP,
   UdpPort=9003, ControlPort=9002.
2. Launch AirSim VISIBLE (-WindowStyle Normal) with -ResX=960 -ResY=900 -windowed.
   Include -ExecCmds="t.MaxFPS 30,r.SetRes 960x900w" as in final notes.
3. AirSim FIRST, then use the corrected saved Bash launcher:
   wsl -d Ubuntu-22.04 -u ardu -- bash '/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'
   It discovers gateway, copies m4_out/mode-a-timing.parm into the new distro,
   uses --no-rebuild --no-extra-ports --console, TOP-LEVEL --sim-address plus
   properly quoted -A address/port string, UDP out 14550, MAVProxy --daemon.
   Top-level address is essential: current sim_vehicle appends its default
   127.0.0.1 after -A, overriding it otherwise. Do not use the older failed command.
   --daemon prevents MAVProxy exiting when automation stdin closes.
4. Allow startup GPS/EKF health to settle; do NOT bypass normal arm rejection.
   Discovery: .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\new-run
   Flight: same plus --run-sitl-flight, only when authorized by the user task.
   Run m4_resources.ps1 -Seconds 90 concurrently in another PowerShell.
   Use a new output directory each run. Logs must prove actual modes/RC input.
5. For Mode B, activate its saved JSON, launch the SAME binary, run sim_check.py.
   Its proven corridor is 60 m high (20 m takeoff check remains) to avoid trees;
   it returns to the clear launch area before descending/landing.

ESSENTIAL FIXES — DO NOT REGRESS
- m4_out/mode-a-timing.parm: SCHED_LOOP_RATE 100, SIM_GPS1_HZ 10,
  GPS1_RATE_MS 100, GPS1_DELAY_MS 200. These match measured bridge timing.
  No force-arm or ARMING_CHECK disable was used. Normal arming checks passed.
- SIM_GPS1_GLTCH_X/Y are DEGREES, Z is metres in this build. Convert intended
  north metres using degrees(m/6378137); 15 m is ~0.0001347473 degrees.
  Earlier exploratory degree-as-metre runs are INVALID and excluded.
- ArduCopter AirSim getHomeGeoPoint returns NaN. Use actual server
  getSettingsString OriginGeopoint, verify finite, preserve origin metadata.
- LOITER/ALT_HOLD require neutral pilot throttle. Maintain RC3 override 1500
  during those phases, release before LAND/on cleanup; actual RC/mode are logged.
- GLOBAL_POSITION_INT is fused, not raw GPS. Both it and GPS_RAW_INT are logged.
- msgpack Future.join() hides RPC errors: use .get() and observed state checks.
- SimpleFlight needs spawn settling, timestamp-aware collision checks, bounded
  landing retries and ground-contact confirmation BEFORE disarm. Never count
  an airborne disarm/drop as a passing landing. See tested sim_check.py.
- Fresh correctly ordered restart resolved the earlier time-backwards/RPC stall.
- Matplotlib Axes3D/SRTM warnings did not prevent 2D plotting or successful flight.
- Prebuilt scene shows LIGHTING NEEDS TO BE REBUILT. Do not build Unreal to fix it.

PERMISSIONS FOR FOLLOW-UP
The user authorized the bundled UE prerequisites / Microsoft-only DirectX redist,
the one per-app GPU registry preference, NEW Ubuntu-22.04 with normal sudo user
and any packages inside it, and if needed inbound UDP 9002-9003/14550 PRIVATE
profile only, scoped to the app/Python. These setup steps are already done except
firewall changes, which were unnecessary. If Windows admin/UAC is required,
STOP and tell the user exactly what to approve. Do not broaden to Public profile.
Never wsl --shutdown, edit .wslconfig, modify/delete Ubuntu-18.04, disable security,
install Visual Studio, compile Unreal/AirSim, touch data .venv/datasets, or restart
ClickHouse/MinIO/Docker. Preserve user data and unrelated processes.

NO ACTIVE WORK REMAINS. Wait for the user's next requested action.
```

### 3.7 AirSim `settings.json`
Path: `C:\Users\mdibr\Documents\AirSim\settings.json`

```json
{
    "SettingsVersion":  1.2,
    "SimMode":  "Multirotor",
    "ViewMode":  "SpringArmChase",
    "OriginGeopoint":  {
                           "Latitude":  -35.363261,
                           "Longitude":  149.165230,
                           "Altitude":  583
                       },
    "Vehicles":  {
                     "Drone1":  {
                                    "VehicleType":  "ArduCopter",
                                    "UseSerial":  false,
                                    "LocalHostIp":  "172.17.240.1",
                                    "UdpIp":  "172.17.244.191",
                                    "UdpPort":  9003,
                                    "ControlPort":  9002
                                }
                 }
}
```

### 3.8 `load_clickhouse.py` (first 60 lines)
Path: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\load_clickhouse.py`

```python
r"""
M2: load the M1 parquet files into ClickHouse.

Usage:
    .\.venv\Scripts\python.exe load_clickhouse.py
Reads connection settings from environment variables (or a .env file next to this script):
    CLICKHOUSE_HOST (default localhost), CLICKHOUSE_PORT (default 8123),
    CLICKHOUSE_USER (default default), CLICKHOUSE_PASSWORD (required)
Re-running is safe: both tables are dropped and recreated (development only).
"""
import os
from pathlib import Path

import pandas as pd
import clickhouse_connect

HERE = Path(__file__).parent
OUT = HERE / "m1_out"

# Scenario registry. Windows are GPS time (JSON local time - 2 h + 18 s), from DATASET_NOTES.md.
SCENARIOS = [
    # id,     parquet stem,          attack,       split,     window start (GPS),     window end (GPS),       note
    ("2.1.1", "JT25_2.1.1_S_MF", "spoofing",  "tune",    "2025-09-17 07:00:18", "2025-09-17 07:40:18",
     "power ramp 5 dB / 3 min; degradation 07:00-07:21, capture 07:22-07:40"),
    ("1.8.1", "JT25_1.8.1_J_MF", "jamming",   "tune",    "2025-09-15 14:30:18", "2025-09-15 15:45:18",
     "pyramid of ~5 min step dips"),
    ("2.1.2", "JT25_2.1.2_J_L1", "spoofing",  "holdout", "2025-09-17 08:20:18", "2025-09-17 08:35:18",
     "L1 only; file name says J but it is spoofing"),
    ("3.3.1", "JT25_3.3.1_M_MF", "meaconing", "holdout", "2025-09-16 09:20:18", "2025-09-16 09:56:18",
     "ramped power; observed onset ~09:16, before JSON start; file ends ~09:51"),
]

DDL_TELEMETRY = """
CREATE TABLE gnss_telemetry (
    ts          DateTime64(3, 'UTC') COMMENT 'recorded receiver time, GPS time scale (GPS = UTC + 18 s)',
    scenario_id LowCardinality(String),
    split       LowCardinality(String) COMMENT 'tune | holdout | final',
    avg_cn0     Nullable(Float32),
    min_cn0     Nullable(Float32),
    cn0_std     Nullable(Float32),
    sat_count   Nullable(Float32),
    no_obs      UInt8 COMMENT 'epoch present, no usable G/E S1C',
    gap         UInt8 COMMENT 'no epoch written in this second'
) ENGINE = MergeTree ORDER BY (scenario_id, ts)
"""

DDL_SCENARIOS = """
CREATE TABLE scenarios (
    scenario_id    LowCardinality(String),
    attack_type    LowCardinality(String),
    split          LowCardinality(String),
    window_start   DateTime64(3, 'UTC') COMMENT 'GPS time',
    window_end     DateTime64(3, 'UTC') COMMENT 'GPS time',
    note           String
) ENGINE = MergeTree ORDER BY scenario_id
"""


def load_env():
    env = HERE / ".env"
```

---

## 4. `.env` Files (Variable Names Only)

Only one `.env` file was found across the project root and parent directory:

**File:** `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\.env`

```text
CLICKHOUSE_HOST = set
CLICKHOUSE_PORT = set
CLICKHOUSE_USER = set
CLICKHOUSE_PASSWORD = set
```

*(Note: `.env.example` also exists in the project root and defines 27 variables for the `forewarn` stack, including `MISTRAL_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `OPERATOR_TOKEN`, `LIBRECHAT_API_KEY`, `CREDS_KEY`, `CREDS_IV`, `JWT_SECRET`, `JWT_REFRESH_SECRET`, `MEILI_MASTER_KEY`, etc. None of those additional variables are currently present in `.env`.)*

---

## 5. Git Status

- **`.git` in project root:** Does **NOT** exist (`False`). `git status` and `git log` cannot be run.
- **Is `.env` listed in `.gitignore`?** **Yes.**

Contents of `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack\.gitignore`:

```text
.venv/
m1_out/
.env
.venv-airsim/
m4_downloads/
AbandonedPark.zip
LandscapeMountains.zip
WindowsNoEditor/
```

---

## 6. Docker Status

### Versions
```text
Docker version 20.10.21, build baeda1f
Docker Compose version v2.13.0
```

### Containers (`docker ps -a`)
```text
NAMES                                                    IMAGE                                 STATUS                      PORTS
clickhouse                                               clickhouse/clickhouse-server:latest   Up 13 hours                 0.0.0.0:8123->8123/tcp, 9009/tcp, 0.0.0.0:9009->9000/tcp
sievaxis-test-minio-init                                 cgr.dev/chainguard/minio              Exited (0) 18 hours ago
sievaxis-test-minio-outside-init                         cgr.dev/chainguard/minio              Exited (0) 18 hours ago
sievaxis-test-postgres                                   postgres                              Up 18 hours (healthy)       127.0.0.1:15434->5432/tcp
sievaxis-test-minio                                      cgr.dev/chainguard/minio              Up 18 hours (healthy)       127.0.0.1:19100->9000/tcp, 127.0.0.1:19101->9001/tcp
sievaxis-minio-init                                      cgr.dev/chainguard/minio              Exited (0) 8 days ago
sievaxis-suggestions-offline-ollama-1                    ollama/ollama                         Exited (255) 12 days ago
sievaxis-suggestions-offline-worker-1                    sievaxis-suggestions-runtime:dev      Exited (255) 12 days ago
sievaxis-suggestions-offline-api-1                       sievaxis-suggestions-runtime:dev      Exited (255) 12 days ago
sievaxis-suggestions-offline-postgres-1                  postgres                              Exited (255) 12 days ago
sievaxis-suggestions-offline-minio-1                     cgr.dev/chainguard/minio              Exited (255) 12 days ago
sievaxis-minio                                           cgr.dev/chainguard/minio              Up 28 hours (healthy)       127.0.0.1:9000-9001->9000-9001/tcp
sievaxis-postgres                                        postgres                              Up 28 hours (healthy)       127.0.0.1:5434->5432/tcp
quiz_proxy_dev                                           nginx:alpine                          Exited (0) 2 weeks ago
quiz_weaviate_dev                                        semitechnologies/weaviate:1.25.0      Exited (0) 2 weeks ago
quiz_mailpit_dev                                         axllent/mailpit:latest                Exited (0) 2 weeks ago
36daea56f2c9_36daea56f2c9_36daea56f2c9_quiz_redis_test   redis:7-alpine                        Exited (255) 2 months ago   0.0.0.0:6380->6379/tcp
2c7d325057f0_2c7d325057f0_quiz_postgres_dev              postgres:15                           Exited (0) 2 weeks ago
quiz_postgres_test                                       postgres:15                           Exited (255) 2 months ago   0.0.0.0:5433->5432/tcp
quiz_redis_dev                                           redis:7-alpine                        Exited (255) 2 months ago
quiz_pgadmin_dev                                         dpage/pgadmin4                        Exited (0) 2 weeks ago
quiz_ollama_dev                                          ollama/ollama:latest                  Exited (0) 2 weeks ago
serene_wright                                            hello-world                           Exited (0) 10 months ago
clever_chaplygin                                         omny_image                            Created
upbeat_mclaren                                           omny_image                            Created
wonderful_buck                                           omny_image                            Created
```

### Volumes (`docker volume ls`)
```text
DRIVER    VOLUME NAME
local     5c30b55e227aaac234902188ca93337e12cb3fbda32d1d613f1a840b29306cec
local     33e4d751d4e277b4464f76c45809bd94f48683c39f5937c702c81aa3b889635e
local     33f7837b5186e12a53ee3bd02839cb2324b7e9f96dcb93b9bcf9265a19a2e670
local     ce05cebbe5ca7bafd5522a9994c0bca2b5b09389a0b60d81734f5b9e2f96c418
local     civique-pass-api_postgres_dev_data
local     civique-pass-api_postgres_dev_v1_data
local     civique-pass-api_redis_dev_data
local     civique-pass-api_weaviate_dev_data
local     civique-pass-backend_ollama_dev_data
local     civique-pass-backend_postgres_dev_data
local     civique-pass-backend_redis_dev_data
local     civique-pass-backend_weaviate_dev_data
local     e24f890019ba8bf70c84fb6a1d08ddd6559b4b8b44a153b8fa28af9df52004d0
local     sievaxis-minio-data
local     sievaxis-postgres-data
local     sievaxis-suggestions-offline_offline-minio
local     sievaxis-suggestions-offline_offline-postgres
local     sievaxis-test-minio-data
local     sievaxis-test-postgres-data
```

---

## 7. Ports in Use on Windows

| Port | Status | Protocol / Bind | PID | Process Name | Likely Owner |
| --- | --- | --- | --- | --- | --- |
| 8000 | FREE | — | — | — | — |
| 8123 | IN USE | TCP Listen `::1`, `::` | 1944, 32232 | `wslrelay`, `com.docker.backend` | Docker `clickhouse` container |
| 9000 | IN USE | TCP Listen `127.0.0.1` | 32232 | `com.docker.backend` | Docker `sievaxis-minio` container |
| 9001 | IN USE | TCP Listen `127.0.0.1` | 32232 | `com.docker.backend` | Docker `sievaxis-minio` container |
| 9009 | IN USE | TCP Listen `::1`, `::` | 1944, 32232 | `wslrelay`, `com.docker.backend` | Docker `clickhouse` container |
| 3000 | FREE | — | — | — | — |
| 3080 | FREE | — | — | — | — |
| 8700 | FREE | — | — | — | — |
| 14550 | FREE | — | — | — | — |
| 41451 | FREE | — | — | — | — |
| 9002 | FREE | — | — | — | — |
| 9003 | FREE | — | — | — | — |

---

## 8. Runtime & Package Versions

### Windows Python (`py -0p`)
```text
 -V:3.14 *                C:\Users\mdibr\AppData\Local\Python\pythoncore-3.14-64\python.exe
 -V:3.11                  C:\Users\mdibr\AppData\Local\Programs\Python\Python311\python.exe
 -V:3.10                  C:\Python310\python.exe
 -V:Astral/CPython3.12.14 C:\Users\mdibr\AppData\Roaming\uv\python\cpython-3.12.14-windows-x86_64-none\python.exe
```

### Data venv (`.venv\Scripts\python.exe`)
- Python: `Python 3.11.0`
- Filtered `pip list` (`timestral`, `torch`, `clickhouse-connect`, `fastapi`, `pymavlink`, `airsim`, `msgpack-rpc-python`):
```text
clickhouse-connect  1.14.0
timestral           1.0.0
torch               2.15.0+cpu
```
*(Not installed in `.venv`: `fastapi`, `pymavlink`, `airsim`, `msgpack-rpc-python`.)*

### AirSim venv (`.venv-airsim\Scripts\python.exe`)
- Python: `Python 3.11.0`
- Filtered `pip list`:
```text
airsim                1.8.1
msgpack-rpc-python    0.4.1
pymavlink             2.4.50
```
*(Not installed in `.venv-airsim`: `timestral`, `torch`, `clickhouse-connect`, `fastapi`.)*

### Node.js & npm
```text
node -v: v22.11.0
npm -v:  10.9.0
```

---

## 9. WSL & ArduPilot Environment

### `wsl -l -v`
```text
  NAME                   STATE           VERSION
* Ubuntu-18.04           Running         2
  docker-desktop         Running         2
  Ubuntu-22.04           Stopped         2
  docker-desktop-data    Running         2
```
*(Note: `Ubuntu-22.04` showed `Stopped` before being queried via `wsl -d Ubuntu-22.04 -u ardu -- ...`.)*

### Inside `Ubuntu-22.04` as `ardu`

#### `ls -la ~`
```text
total 48
drwxr-x---  8 ardu ardu 4096 Dec  2 13:02 .
drwxr-xr-x  3 root root 4096 Dec  2 07:39 ..
-rw-r--r--  1 ardu ardu  220 Jan  6  2022 .bash_logout
-rw-r--r--  1 ardu ardu 3834 Dec  2 07:53 .bashrc
drwx------  5 ardu ardu 4096 Dec  2 08:05 .cache
drwxr-xr-x  3 ardu ardu 4096 Dec  2 08:05 .config
drwxr-xr-x  5 ardu ardu 4096 Dec  2 07:53 .local
drwxr-xr-x  2 ardu ardu 4096 Dec  2 08:05 .mavproxy
-rw-r--r--  1 ardu ardu  897 Dec  2 07:53 .profile
-rw-r--r--  1 ardu ardu    0 Dec  2 07:39 .sudo_as_admin_successful
drwxr-xr-x  3 ardu ardu 4096 Dec  2 08:05 .tilecache
drwxr-xr-x 20 ardu ardu 4096 Dec  2 13:00 ardupilot
-rwxr-xr-x  1 ardu ardu  299 Dec  2 16:23 m4-mode-a-timing.parm
```

#### ArduPilot checkout
- Path: `/home/ardu/ardupilot`
- `git -C /home/ardu/ardupilot log --oneline -1`:
```text
ed68f4e6aa autotest: stabilize PlaneDAA hung trap and cancellation tests
```

#### Python & MAVLink packages
- `python3 --version`: `Python 3.10.12`
- `pip3 list | grep -i -E "mavproxy|pymavlink"`:
```text
MAVProxy            1.8.75
pymavlink           2.4.50
```

---

## 10. AirSim Prebuilt Environment

- Prebuilt root folder: `C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor`
- Launcher `.exe`: `AbandonedPark.exe` (`C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark.exe`, 144,896 B)
- Real binary `.exe`: `AbandonedPark\Binaries\Win64\AbandonedPark.exe`

---

## Problems Noticed

1. **ClickHouse container & port conflict (`8123`, `9009`)**:
   - A standalone container named `clickhouse` (`clickhouse/clickhouse-server:latest`) is already running and publishing `0.0.0.0:8123->8123/tcp` and `0.0.0.0:9009->9000/tcp`.
   - `docker-compose.yml` (stack `forewarn`) also defines a `clickhouse` service publishing `8123:8123` and `9009:9000` with its own volume `clickhouse-data`. Running `docker compose up -d` will fail on port binding conflicts unless reconciled, and any data already loaded into the existing standalone `clickhouse` container will not automatically be present in a new `forewarn_clickhouse-data` volume.
2. **`.env` is missing `forewarn` variables**:
   - The root `.env` only has the 4 pre-hack ClickHouse variables (`CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`).
   - It is missing all the `forewarn` variables defined in `.env.example` (including `MISTRAL_API_KEY`, `MISTRAL_MODEL`, `AGENT_MODE`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `OPERATOR_TOKEN`, `DRONE_MODE`, `DRONE_BRIDGE_URL`, and the `copilot` profile secrets `MEILI_MASTER_KEY`, `CREDS_KEY`, `CREDS_IV`, `JWT_SECRET`, `JWT_REFRESH_SECRET`). `docker-compose.yml` requires `MEILI_MASTER_KEY` when using `--profile copilot`.
3. **No Git repository in project root**:
   - `.git` does not exist in `mistral-pre-hack`, so there is no version control or diff tracking for the copied `forewarn` files or upcoming edits.
4. **`.gitignore` may not have been merged from `forewarn`**:
   - The root `.gitignore` only contains the pre-hack ignore rules, while `..\full_ui\forewarn\forewarn\.gitignore` was left behind in the parent directory.
5. **Leftover/duplicate files in parent directory (`Mistral ClickHouse\`)**:
   - `..\full_ui\forewarn.zip` and `..\full_ui\forewarn\forewarn\` (containing only `.gitignore`).
   - Two copies of `Hackathon Plan GNSS Jamming Forecast & Human-Gated Response.md` with different sizes: `28,362 B` in `Mistral ClickHouse\` and `33,630 B` in `mistral-pre-hack\`.
6. **Missing `frontend/` and `drone-bridge`**:
   - `docker-compose.yml` notes that the Next.js frontend service is to be added in `./frontend` (does not exist yet; HTML/PNG mockups live in `..\full_ui\`).
   - `docker-compose.yml` and `.env.example` reference `DRONE_BRIDGE_URL=http://host.docker.internal:8700`, but no Windows-host `drone-bridge` service exists yet (port `8700` is free; only the probe scripts `sitl_check.py` and `sim_check.py` are present).
7. **Ports `9000` and `9001` are in use by `sievaxis-minio`**:
   - Already avoided by `docker-compose.yml` (which maps ClickHouse native to `9009:9000`), but worth keeping in mind for any other services.
8. **WSL default distro & dynamic NAT IPs**:
   - The default WSL distro (`*`) is `Ubuntu-18.04`, not `Ubuntu-22.04`; all ArduPilot commands must explicitly specify `-d Ubuntu-22.04 -u ardu`.
   - `Documents\AirSim\settings.json` hardcodes NAT IPs (`172.17.240.1` / `172.17.244.191`), which can change across WSL/host restarts and must be re-verified before launching Mode A.
9. **Split Python environments on Windows**:
   - Default `py` is Python `3.14`, while both `.venv` (Timestral/Torch/ClickHouse) and `.venv-airsim` (AirSim/pymavlink) use Python `3.11.0`. Neither host venv has `fastapi` installed (FastAPI runs inside the `backend` Docker container, or would need to be installed if running locally).
10. **Older Docker Engine & Compose versions**:
    - Docker `20.10.21` and Compose `v2.13.0` are installed; verify compatibility if using newer Compose syntax or container image features.
