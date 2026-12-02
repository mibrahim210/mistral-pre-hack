# drone-bridge

Windows-host HTTP adapter for the M4 AirSim + ArduCopter **simulation only**.
Run one process / one worker from the repository root:

```powershell
.\.venv-airsim\Scripts\python.exe -m pip install -r drone_bridge/requirements.txt httpx pytest
.\.venv-airsim\Scripts\python.exe -m drone_bridge.bridge
.\.venv-airsim\Scripts\python.exe -m pytest -q drone_bridge/tests
```

Set a private `BRIDGE_TOKEN` in the root `.env`; startup refuses an empty token.
Every endpoint requires `X-Bridge-Token`. Bind defaults to `127.0.0.1:8700`;
`BRIDGE_HOST` / `BRIDGE_PORT` override it. Never add firewall permissions for
this demo. Only try `0.0.0.0` if Windows does not show a firewall prompt.
Never commit `.env` or copy tokens into command examples, logs or notes.

AirSim must start first with M4 Mode A settings, then
`m4_out/launch_mode_a.sh` in Ubuntu-22.04. The bridge owns
`udpin:0.0.0.0:14550` (source system 255). **Never run sitl_check.py concurrently**:
it would compete for this endpoint. AirSim RPC 127.0.0.1:41451 is sensing and
trace drawing only. Finite `OriginGeopoint` from `getSettingsString()` is required.

| Endpoint | Request | Result |
|---|---|---|
| POST /mode | `{"mode":"ALT_HOLD","proposal_id":"unique-id"}` (or LAND) | sent, ack_result, ack_ms, observed_mode, observed_ms, error |
| POST /disturbance/start | `{"run_id":"r","scenario_id":"2.1.1"}` | ok, error; already=true if active |
| POST /disturbance/stop | `{}` | ok, restored |
| GET /state | none | sitl_ok, mode, armed, relative_alt_m, true_ned, reported_ned, separation_m, glitch_m, disturbance_active, rc3_override, last_statustext, telemetry_age_s |
| POST /prepare | `{}` | operator setup: GUIDED, normal arm once, takeoff 20 m, observed LOITER |
| POST /reset | `{}` | restore disturbance, release RC, LAND, wait for disarm up to 60 s |

`/mode` allows only ALT_HOLD and LAND (otherwise 400). IDs are persistently
reserved before dispatch in `logs/bridge-state.db`; a repeated ID returns its
original result, even if the requested mode differs. A crash during dispatch
leaves an explicit outcome-unknown reservation and never permits a resend.
Keep this database across service restarts. IDs must be unique across runs.
COMMAND_LONG DO_SET_MODE uses a serialized command lock, a 3 s ACK deadline,
then up to 3 s for a fresh matching HEARTBEAT. Timings use `perf_counter`.
An ACK timeout returns sent=true, ack_result=null, error="ack timeout".
Clients timing out sooner must conservatively treat the outcome as unknown.

One background MAVLink reader owns all receives, including ACK/parameter queues.
A fresh HEARTBEAT and AUTOPILOT_VERSION with vendor_id=0/product_id=0 are
required before flight, RC or parameter sends; otherwise HTTP 503 before dispatch.
Once dispatched, telemetry loss returns uncertainty rather than a false
pre-dispatch failure. Read-only identity discovery necessarily precedes verification.
No arbitrary command/parameter endpoint, force arming or arming-check changes exist.
Parameter writes are restricted to SIM_GPS1_GLTCH_X and confirmed with rel_tol=1e-5,
abs_tol=1e-9. Its original value is persisted before ramping so a restart can restore it.
The disturbance is +0.5 m/s to 15 m, converted with degrees(m/6378137), then held.
If the ramp fails it stops writing; the original remains pending until reset/stop.

Neutral RC3=1500 is maintained at 2 Hz in LOITER/ALT_HOLD and released before LAND.
Red true / blue fused-reported persistent traces draw at 1 Hz while armed.
Horizontal separation uses GLOBAL_POSITION_INT against AirSim NED truth, as in M4.
`/prepare` and `/reset` are operator setup endpoints; the backend never calls them.
Normal arming rejection returns recent STATUSTEXT with no bypass retry.

All HTTP requests/results and dispatch evidence append to ignored
`logs/bridge-YYYYMMDD.jsonl`; headers are never logged and the token is redacted
from payloads. Treat the shared token as an operator credential: bind locally
where possible, never expose the service to untrusted networks. On shutdown,
restoration is attempted; a failed restoration stays on disk for an operator reset.
Shutdown does not substitute for `/reset`: land and confirm disarm first.
