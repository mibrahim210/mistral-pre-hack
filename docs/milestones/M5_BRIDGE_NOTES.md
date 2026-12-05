# M5 drone-bridge — 2 December 2026 (Europe/Paris)

Simulation-only adapter for the Windows M4 AirSim / ArduCopter Mode A setup.
Implementation and live evidence are recorded here as each step completes.

## Completed steps

1. Bridge implementation: `48730f0`. Fake-link suite: **13 passed**. AirSim and
   pymavlink still import after installing FastAPI / Uvicorn / httpx / pytest
   into `.venv-airsim`. Starlette emits a TestClient httpx deprecation warning.
2. Token example: `1e668fa`. A 32-byte random hexadecimal BRIDGE_TOKEN was
   generated with .NET RandomNumberGenerator in the ignored root `.env`.
   No secret was displayed or committed.
3. Docker reachability **PASS** using the default **127.0.0.1:8700** binding.
   `docker compose exec -T -e BRIDGE_TOKEN backend python ...` requested
   `http://host.docker.internal:8700/state` with its private header and received
   **HTTP 503**, detail `fresh SITL identity required (vendor_id=0, product_id=0)`.
   SITL was stopped, so this is the expected authenticated response.
   No wildcard bind, firewall prompt, rule or network profile change was needed.
4. Backend adapter: `bridge_token` setting and header on all bridge requests.
   HTTP 400/401/503 raise DroneError for existing dispatch_failed handling;
   other HTTP errors return sent=false and an error. Read timeouts remain
   conservatively sent=true / outcome unknown. Safety logic was unchanged.
   `docker compose build backend` passed; the requested disposable-container
   pytest command passed **26 tests** (13 existing + 13 adapter cases).

## Contract and safety

See [drone_bridge/README.md](../../drone_bridge/README.md) for all endpoints and startup
commands. Every route requires X-Bridge-Token. Only ALT_HOLD / LAND are exposed
to the backend. Fresh SITL identity is required before flight, RC or parameter
sends. Persistent proposal reservations prevent duplicate dispatch after restart.
Only SIM_GPS1_GLTCH_X is writable, with confirmed restoration. No force arming,
arming-check changes, backend safety-logic edits or firewall changes are allowed.

## Step 5 — live Mode A PASS

NAT addresses were rediscovered and unchanged: Windows gateway 172.17.240.1,
Ubuntu-22.04 172.17.244.191. Documents/AirSim/settings.json already matched.
AirSim launched visibly, RPC became ready, then the existing M4 launcher started
the prebuilt SITL. The bridge reported sitl_ok=true. Normal preparation reached
observed LOITER within 1 m of 20 m; all 83 successful live replay state samples
were armed at 20.007–20.030 m with neutral RC override maintained.

| Measurement | Recorded result |
|---|---|
| Replay | `run-20261202T172330-ad44`, scenario 2.1.1, speed 10, full default start |
| Proposal | `prop-04a37c0a6e`, ALT_HOLD, approved as ibrahim |
| Approval delay from creation | 0.898 s (TTL 30 s) |
| Backend final proposal state | mode_observed |
| MAVLink ACK | result 0, **8.5236 ms** |
| Fresh matching HEARTBEAT | ALT_HOLD, **9.0884 ms** |
| Maximum sampled horizontal separation | **14.9940418458 m**, 83 samples |
| Disturbance | 30 confirmed +0.5 m steps to 15 m, then held |
| Repeated proposal ID | identical stored result, COMMAND_LONG count 1 before / 1 after |
| Invalid mode | POST /mode with `{"mode":"RTL"}` returned HTTP 400 |
| Unreal evidence | native Shot captured and visually inspected: `m5_out/drift.png` |

The backend itself triggered /disturbance/start at the recorded scenario attack
window. Real Timestral forecasts ran. The existing **AGENT_MODE=stub** was preserved;
the proposal rationale explicitly says STUB AGENT, so this is not a measured
Mistral decision. No backend safety logic was changed. The driver approved within
the existing gate; it did not alter TTLs, alert thresholds, actions or store state.

Positive event sequence before stopping the run:
`run_started → baseline → disturbance_started → alert_raised → proposed → approved
→ dispatching → ack_accepted → mode_observed`; stopping appended run_stopped.
Both acknowledgment events contain the measured timings above.

For the offline negative, reset/landing was completed **before stopping the bridge**
so loss of its RC keeper could not affect an airborne vehicle. A fresh replay of
the same scenario used speed 10 and start `2025-09-17T07:12:00`:

| Offline check | Recorded result |
|---|---|
| Run | `run-20261202T172907-d4e2` |
| Proposal | `prop-09afc7a2db`, ALT_HOLD |
| Approval delay | 0.528 s |
| Result | HTTP 200, proposal state **dispatch_failed** |
| Error evidence | All connection attempts failed; no bridge listener |
| Event sequence | run_started, disturbance_started (ok=false), baseline, alert_raised, proposed, approved, dispatching, dispatch_failed |

Before final stop the offline run additionally logged alert_cleared, alert_raised,
a second proposed/expired pair, and run_stopped. These later unapproved proposals
sent nothing. The complete event lists are preserved in the final evidence files.

The bridge was restarted, final /reset passed, both runs were stopped, and
the final state before process cleanup was:

```json
{"sitl_ok":true,"mode":"LAND","armed":false,"relative_alt_m":4.145,
 "rc3_override":false,"glitch_m":0.0,"disturbance_active":false,
 "separation_m":0.03924843006186197,
 "true_ned":[-16.09122657775879,-0.45829638838768005,-1.6052205562591553]}
```

Original SIM_GPS1_GLTCH_X was **0.0**; restoration to **0.0** was confirmed by
PARAM_VALUE in the audit. Final reset returned ok=true, restored=true, armed=false.
Landing was on raised scenery, consistent with M4; the remaining ~4.1 m relative
altitude is not evidence of airborne disarm. The measured stationary true NED and
normal disarming were recorded. Exact collision object this run: **not measured**.
Maximum separation during reset/descent: **not measured**; the reported peak is
explicitly the maximum of the live replay samples, not a continuous whole-flight bound.

Task AirSim processes were stopped **first**, then the identified task SITL,
sim_vehicle, MAVProxy and xterm processes. The task bridge was stopped. No WSL
shutdown occurred. DRONE_MODE returned to fake and only the backend was recreated
with `--no-deps`. Final /health: clickhouse=true, drone_mode=fake. Docker ps showed
forewarn-clickhouse-1 continuously running and healthy; all existing MinIO and
Postgres containers remained running and healthy.

## Problems found and resolved

- First normal arm rejected with exact new STATUSTEXT **`Arm: Need Position Estimate`**
  (followed by `PreArm: Need Position Estimate`). /prepare returned 409 and the
  recent messages; no bypass was attempted. After both EKFs reported GPS use,
  a separate normal operator preparation succeeded.
- A preparation reached 20 m but aborted on a transient freshness gap during a
  sensing wait. The vehicle was landed/reset normally. Sensing-only waits now
  tolerate a temporary gap; every actual command still verifies fresh SITL
  identity. The corrected preparation passed. Freshness failures now include ages.
- AirSim reconnection now closes failed RPC clients to avoid accumulating sockets.
- A raised landing changes local ground height while MAVLink relative altitude
  remains relative to home. The helper now initializes and preserves the home
  height reference, including when restarted on raised scenery. A fake RPC test
  proves landing cannot shift the reported vertical origin. Horizontal separation
  remains the M4 GLOBAL_POSITION_INT/AirSim calculation throughout.
- First offline attempt, run `run-20261202T172745-f25e`, proposal
  `prop-e8bfdd37e5`, returned HTTP 409, exact reason
  **`the alert that triggered this proposal has cleared`**. This was the existing
  safety gate working. A later proposal in that attempt expired while evidence
  was inspected. A fresh run with prompt polling then proved dispatch_failed.
- Starlette TestClient warns that its httpx integration is deprecated. Tests pass;
  no extra dependency was installed to suppress the warning.

Final bridge suite: **16 passed** (including stale identity and raised-landing
regressions). Backend suite: **26 passed**. No unresolved required test failure.

## Local raw evidence (ignored)

- `m5_out/positive.json`, `positive-state.jsonl`, `positive-events-final.json`
- `m5_out/offline.json`, `offline-events-final.json`, `offline-first-attempt.json`
- `m5_out/prepare.json`, preparation rejection records, `reset-positive.json`
- `m5_out/reset-final.json`, `final-flight-state.json`, `final-parameter-confirmation.json`
- `m5_out/drift.png`, bridge stdout/stderr transcripts
- `logs/bridge-20261202.jsonl` and persistent proposal/disturbance database

Tokens are absent from this document and redacted in bridge audit payloads.
Logs and m5_out are git-ignored; .env remains ignored. User's pre-existing
untracked `frontend/design/code_4.html` was left untouched.

## Versions measured

| Component | Version |
|---|---|
| Windows bridge Python | 3.11.0 |
| AirSim prebuilt / Python client | v1.8.1-windows / 1.8.1 |
| pymavlink | 2.4.50 |
| FastAPI / Uvicorn | 0.165.0 / 0.55.0 |
| httpx / pytest (Windows) | 0.29.0 / 9.2.0 |
| Starlette / Pydantic (Windows) | 1.10.0 / 2.14.4 |
| Live SITL STATUSTEXT | ArduCopter V4.8.0-dev (ed68f4e6) |
| Backend Python / FastAPI / httpx | 3.11.18 / 0.165.0 / 0.29.0 |
| Backend torch / Timestral | 2.15.0+cpu / 1.0.0 |
| Docker server / Compose | 20.10.21 / 2.13.0 |

Existing SITL build, firmware and AirSim provenance are documented in the FINAL
Attempt 4 of M4_SIMULATOR_NOTES.md. No Windows software was installed for M5.
Only `.venv-airsim` received host pip dependencies; the temporary backend test
container installed pytest exactly as requested and was removed automatically.
No dataset, data venv, Ubuntu-18.04 or backend safety module was modified.

## Commands used / reproduction

Run from the repository root. Start the bridge once, with one worker; do not run
sitl_check.py at the same time. Keep `.env` private and preserve the ignored audit
database across bridge restarts for idempotence and pending restoration.

```powershell
.\.venv-airsim\Scripts\python.exe -m pip install fastapi "uvicorn[standard]" httpx pytest
.\.venv-airsim\Scripts\python.exe -m pytest -q drone_bridge/tests
.\.venv-airsim\Scripts\python.exe -m drone_bridge.bridge
docker compose build backend
docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"
wsl -d Ubuntu-22.04 -u ardu -- ip route show default
wsl -d Ubuntu-22.04 -u ardu -- hostname -I
```

Visible AirSim launch (after verifying Mode A JSON addresses), followed by SITL:

```powershell
$simRoot = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor'
Start-Process -FilePath "$simRoot\AbandonedPark.exe" -WorkingDirectory $simRoot -WindowStyle Normal -ArgumentList '-ResX=960','-ResY=900','-windowed','-ExecCmds="t.MaxFPS 30,r.SetRes 960x900w"'
# Wait for TCP 41451, THEN:
wsl -d Ubuntu-22.04 -u ardu -- bash '/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'
```

For container reachability, privately load the token into the shell environment
and pass its **name**, never its value, using `docker compose exec -T -e BRIDGE_TOKEN`.
The container's urllib request targets `http://host.docker.internal:8700/state`
with `X-Bridge-Token: os.environ['BRIDGE_TOKEN']`; HTTPError 503 still proves
connectivity when SITL is absent. Remove the temporary shell variable afterward.

Authenticated bridge setup uses POST /prepare and GET /state. Set DRONE_MODE=bridge
in `.env`, then `docker compose up -d --no-deps backend`; verify /health.
POST backend /runs with `{"scenario_id":"2.1.1","speed":10}`. Poll
/proposals?run_id=..., approve a fresh proposal with POST /proposals/{id}/approve
and private X-Operator-Token / X-Operator-Name=ibrahim. Inspect /runs/{id}/events.
No store writes or direct proposal insertion are used.

Endpoint contract summary (all require the private bridge header):

| Endpoint | Contract |
|---|---|
| POST /mode | mode ALT_HOLD or LAND, nonempty proposal_id; sent/ack_result/ack_ms/observed_mode/observed_ms/error; 400 on invalid mode/id |
| POST /disturbance/start | run_id, scenario_id; ok/error, already=true when active; confirmed +0.5 m/s to 15 m |
| POST /disturbance/stop | restore persisted original; ok/restored |
| GET /state | SITL, mode/arm, altitude, true/reported NED, horizontal separation, disturbance, RC, STATUSTEXT, age |
| POST /prepare | operator-only setup; normal GUIDED/arm/takeoff/observed LOITER at ~20 m |
| POST /reset | confirmed restore, RC release, LAND, normal disarm within 60 s |

Missing/wrong token returns 401. Missing/non-SITL/stale identity returns 503 before
dispatch. A sent command with no ACK returns sent=true, ack_result=null,
error="ack timeout". Persistent IDs forbid a second send, including after restart.
The full contract and safety details are in drone_bridge/README.md.

Cleanup used /reset and confirmed disarm before stopping task processes. AirSim
was stopped first, then only the identified Ubuntu-22.04 task PIDs; no distro
shutdown or broad Python/container termination. Restore DRONE_MODE=fake and run:

```powershell
docker compose up -d --no-deps backend
docker ps
```

## Step commits

| Step | Commit |
|---|---|
| 1 — bridge + initial 13 fake-link cases | `48730f0` |
| 2 — private token configuration example | `1e668fa` |
| 3 — authenticated localhost Docker reachability | `10f8157` |
| 4 — backend token/status handling, 26 tests | `f57c5c3` |
| 5 — live positives/negatives, 16 final bridge tests, cleanup | `d5ee3a3` |
| 6 — complete versions, commands and evidence report | this document's final commit |
