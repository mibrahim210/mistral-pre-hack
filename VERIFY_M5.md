# M5 `drone-bridge` Verification Report

- **Date:** 2026-12-02
- **Verified commit:** `ee9a438` (`4ea73f3..HEAD`)
- **Mode:** Read-only verification (no code edits, commits, installs, or simulator starts/stops)

## Summary Table

| Item | Status | Evidence |
|---|---|---|
| A. Git hygiene & diff scope | **PASS** | 12 files changed `4ea73f3..HEAD`, all inside allowed paths; no `.env`, `logs/`, `m5_out/`, or >5 MB file tracked; only pre-existing untracked `frontend/design/code_4.html`. |
| B. Safety logic untouched | **PASS** | `git diff 4ea73f3..HEAD` for `store.py`, `executor.py`, `alerts.py`, `engine.py`, `agent.py` is empty. |
| C.1 SITL identity check -> 503 | **PASS** | `drone_bridge/mav.py:56-65` checks `vendor_id == 0`, `product_id == 0`, fresh heartbeat/version; `drone_bridge/bridge.py:306-308` maps `IdentityError` to HTTP 503. |
| C.2 `/mode` allowlist -> 400 | **PASS** | `drone_bridge/bridge.py:314-320` allows only `ALT_HOLD`/`LAND` and nonempty `proposal_id` (<=200 chars), returning 400 before dispatch. |
| C.3 Idempotency per `proposal_id` | **PASS** | `drone_bridge/bridge.py:63-64, 80-106` persists reservations in SQLite `proposals` before dispatch; repeats return stored result with no send. |
| C.4 `DO_SET_MODE` `COMMAND_LONG`, `perf_counter`, ack timeout | **PASS** | `drone_bridge/mav.py:170-184, 210-212` sends `MAV_CMD_DO_SET_MODE` via `command_long_send`, times with `perf_counter`, sets `ack_result=None` / `error='ack timeout'` on timeout. |
| C.5 Mode observed via `HEARTBEAT` `custom_mode` | **PASS** | `drone_bridge/mav.py:185-192` waits for fresh `HEARTBEAT` matching `mode_mapping()[mode]` and records `observed_mode`/`observed_ms`. |
| C.6 RC3 1500 kept in `ALT_HOLD`/`LOITER`, released before `LAND` | **PASS** | `drone_bridge/mav.py:128-142, 168, 206-210` & `bridge.py:209` maintain RC3=1500 during `LOITER`/`ALT_HOLD` and send RC3=0 before `LAND` `COMMAND_LONG`. |
| C.7 `SIM_GPS1_GLTCH_X` in degrees, max 15 m, confirmed, restored | **PASS** | `drone_bridge/mav.py:9, 20-21, 227-239` & `bridge.py:115-164, 208, 222-223` use `degrees(m/6378137)`, 30 × 0.5 m steps (15 m max), confirm via `PARAM_VALUE`, restore on stop/reset/close. |
| C.8 No other parameter writes | **PASS** | Single `param_set_send` in `drone_bridge/mav.py:233`, guarded by `if name != GLITCH` (`mav.py:228`). |
| C.9 No `ARMING_CHECK`, force-arm, or bypass | **PASS** | Search for `ARMING_CHECK`/`force`/`21196` across `drone_bridge/` found only safety comments/errors (`bridge.py:185, 215`); normal arm `[1]` only (`mav.py:241-242`). |
| C.10 `X-Bridge-Token` required, startup guard, never logged | **PASS** | `TokenAuditMiddleware` (`bridge.py:233-246, 304`) enforces token on all routes; refuses startup without it (`bridge.py:288-289, 350-351`); first 6 token chars **not found** in `logs/`. |
| C.11 Default `127.0.0.1:8700` & no firewall rule added | **PASS** | `bridge.py:352` defaults to `127.0.0.1:8700`; `Get-NetFirewallRule` shows only 4 pre-existing generic `python.exe` rules, none for `8700`, `bridge`, or `.venv-airsim`. |
| C.12 Response shapes match `backend/app/drone.py` docstring | **PASS** | `/mode`, `/disturbance/start`, `/disturbance/stop`, `/state` return all documented fields (`drone.py:3-10`, `bridge.py:77-78, 91-92, 112-124, 151-164`, `mav.py:177`). |
| D. Backend adapter changes | **PASS** | `backend/app/drone.py:34, 37-46, 57, 71` sends `X-Bridge-Token`, raises `DroneError` (`dispatch_failed`) on 400/401/503, returns `sent=True, ack_result=None` (`outcome_unknown`) on timeout. |
| E. Automated tests | **PASS** | Bridge suite: **16 passed** (1 warning); backend suite: **26 passed** (13 existing + 13 adapter); all 7 required prompt cases covered. |
| F. Live evidence & ClickHouse / log consistency | **PASS** | ClickHouse `default.action_events`, `logs/bridge-20261202.jsonl`, and `m5_out/*` match `M5_BRIDGE_NOTES.md` timings, IDs, single send on repeat, `dispatch_failed`, max separation, and final disarmed/restored state; zero untraceable numbers. |
| G. Current runtime state | **PASS** | `.env` has `DRONE_MODE=fake`; `/health` reports `"drone_mode":"fake"`; no AirSim, `arducopter`, or `drone_bridge` process running. |

---

## Detailed Verification

### A. Git Hygiene and Diff Scope — **PASS**

- **`git log --oneline -15`:**
  ```text
  ee9a438 Complete M5 bridge versions, commands, and measured evidence report
  d5ee3a3 Verify live SITL approvals, offline failure, and safe simulator cleanup
  f57c5c3 Authenticate backend bridge calls and classify dispatch failures
  10f8157 Record passing localhost Docker bridge reachability check
  1e668fa Document private bridge token configuration
  48730f0 Add authenticated simulation-only drone bridge and fake-link tests
  4ea73f3 Add SETUP_REPORT.md
  3acaa3e Add UI design references
  b357017 Forewarn: data pipeline, M3 backtest, M4 simulator probes, backend
  ```
- **`git status --short`:**
  ```text
  ?? frontend/design/code_4.html
  ```
  (Pre-existing untracked user file; also noted in `M5_BRIDGE_NOTES.md:150`.)
- **Tracked sensitive or large files:**
  - `git ls-files .env logs/ m5_out/` returned empty.
  - Size check across all tracked files (`git ls-files`) found **0 files over 5 MB**.
- **`git diff --stat 4ea73f3..HEAD`:**
  ```text
   .env.example                       |   1 +
   .gitignore                         |   2 +
   M5_BRIDGE_NOTES.md                 | 245 ++++++++++++++++++++++++++
   backend/app/config.py              |   1 +
   backend/app/drone.py               |  14 +-
   backend/tests/test_drone_bridge.py |  75 ++++++++
   drone_bridge/README.md             |  65 +++++++
   drone_bridge/__init__.py           |   1 +
   drone_bridge/bridge.py             | 352 +++++++++++++++++++++++++++++++++++++
   drone_bridge/mav.py                | 326 ++++++++++++++++++++++++++++++++++
   drone_bridge/requirements.txt      |   4 +
   drone_bridge/tests/test_bridge.py  | 216 +++++++++++++++++++++++
   12 files changed, 1299 insertions(+), 3 deletions(-)
  ```
- **Changed files outside allowed paths:** **None** (0 files).

---

### B. Safety Logic Untouched — **PASS**

- Command:
  `git diff 4ea73f3..HEAD -- backend/app/store.py backend/app/executor.py backend/app/alerts.py backend/app/engine.py backend/app/agent.py`
- Output: *(empty — 0 bytes)*.

---

### C. Bridge Code (`drone_bridge/*.py`) — **PASS (12/12)**

1. **SITL identity check (`vendor_id=0, product_id=0`) -> 503 — PASS**
   - `drone_bridge/mav.py:56-65`: `MavLink.verify_identity()` requires fresh `HEARTBEAT` (age ≤ 3 s), fresh `AUTOPILOT_VERSION` (age ≤ 15 s), `vendor_id == 0`, and `product_id == 0`; otherwise raises `IdentityError`.
   - Enforced before every service operation (`drone_bridge/bridge.py:70-71, 74, 82, 110, 146, 174, 207`) and before every MAVLink write/read (`drone_bridge/mav.py:131, 151, 172, 205, 218, 231`).
   - `drone_bridge/bridge.py:306-308`: `@app.exception_handler(IdentityError)` returns HTTP `503`.

2. **`/mode` allowlist (`ALT_HOLD`, `LAND`) -> 400 and nothing sent — PASS**
   - `drone_bridge/bridge.py:314-320`: rejects any `req.mode not in ('ALT_HOLD', 'LAND')` with `HTTPException(400, 'only ALT_HOLD and LAND are allowed')`, and rejects blank or >200-char `proposal_id` with HTTP 400 before invoking `Service.mode()`.

3. **Idempotency per `proposal_id` — PASS**
   - `drone_bridge/bridge.py:63-64, 80-106`: SQLite `proposals(id TEXT PRIMARY KEY, result TEXT NOT NULL)` in `logs/bridge-state.db`. Under `self.op` lock, an existing `proposal_id` logs `mode_idempotent` and returns the stored result without calling `self.link.set_mode()`. A pending reservation is committed **before** dispatch (`bridge.py:90-94`) so even a crash/restart cannot cause a duplicate send.

4. **`DO_SET_MODE` `COMMAND_LONG`, `perf_counter` timing, ack timeout -> `ack_result` null — PASS**
   - `drone_bridge/mav.py:210-212`: `set_mode()` sends `MAV_CMD_DO_SET_MODE` with `[MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, mode_mapping()[mode]]`.
   - `drone_bridge/mav.py:170-184`: `command()` uses `command_long_send(...)`, measures elapsed ms with `time.perf_counter()`, waits up to 3 s for matching `COMMAND_ACK`, and on timeout leaves `ack_result=None`, `ack_ms=None`, setting `error='ack timeout'`.

5. **Mode observed via `HEARTBEAT` `custom_mode` — PASS**
   - `drone_bridge/mav.py:185-192`: waits up to 3 s for a fresh `HEARTBEAT` (`h[0] >= start`) with `h[1].custom_mode == target`, recording `observed_mode=mode` and `observed_ms=(h[0]-start)*1000`.

6. **RC3 1500 kept during `ALT_HOLD`/`LOITER` and released before `LAND` — PASS**
   - `drone_bridge/mav.py:206-210`: `set_mode()` enables RC3=1500 for `ALT_HOLD`/`LOITER` and sends RC3=0 (`set_rc3(False)`) **before** `DO_SET_MODE` `COMMAND_LONG` for `LAND`, serialized under `self.lock`.
   - `drone_bridge/mav.py:128-142, 168`: `_keeper` and `_wait` invoke `_rc_tick()` to refresh RC3=1500 every ≥0.5 s while in `LOITER`/`ALT_HOLD`.
   - `drone_bridge/bridge.py:209`: `reset()` also releases RC3 before `LAND`.

7. **`SIM_GPS1_GLTCH_X` in degrees, max 15 m, confirmed, restored on stop and reset — PASS**
   - `drone_bridge/mav.py:9, 20-21`: `GLITCH = 'SIM_GPS1_GLTCH_X'`, `degrees_for_metres(metres) = math.degrees(metres / 6378137)`.
   - `drone_bridge/bridge.py:115-138`: reads and persists `original` in SQLite `disturbance` table; `_ramp()` runs `step in range(1, 31)` (`0.5 m` to `15.0 m` max).
   - `drone_bridge/mav.py:227-239`: `set_param()` waits up to 3 s for a confirming `PARAM_VALUE` (`math.isclose(..., rel_tol=1e-5, abs_tol=1e-9)`) and audits `parameter_confirmed`.
   - `drone_bridge/bridge.py:144-164, 208, 222-223`: `disturbance_stop()` restores `self.original` via confirmed `set_param()`, called by `/disturbance/stop`, `/reset` (`bridge.py:208`), and `close()` (`bridge.py:223`).

8. **No parameter writes other than `SIM_GPS1_GLTCH_X` — PASS**
   - `Select-String -Path drone_bridge\*.py,drone_bridge\tests\*.py -Pattern "param_set_send"` returned **1 match**:
     - `drone_bridge/mav.py:233`: `self.wire.mav.param_set_send(...)` inside `MavLink.set_param()`, which rejects any `name != GLITCH` or non-finite value (`mav.py:228-229`).

9. **No `ARMING_CHECK`, force-arm, or bypass — PASS**
   - `Select-String -Path drone_bridge\*.py,drone_bridge\tests\*.py -Pattern "ARMING_CHECK|force|21196"` returned **2 matches** (both safety comments/messages):
     - `drone_bridge/bridge.py:185`: `self.accepted(self.link.arm())  # normal arm once; NEVER force/retry bypass`
     - `drone_bridge/bridge.py:215`: `raise OperationError('disarm timeout; no force-disarm attempted')`
   - `drone_bridge/mav.py:241-242` sends `MAV_CMD_COMPONENT_ARM_DISARM` with `[1]` only (normal arm).

10. **`X-Bridge-Token` required, refuses startup without one, never logged — PASS**
    - `drone_bridge/bridge.py:233-246, 304`: `TokenAuditMiddleware` validates `X-Bridge-Token` with `hmac.compare_digest` on every HTTP request; missing/wrong token returns HTTP 401.
    - `drone_bridge/bridge.py:288-289, 350-351`: raises `RuntimeError` / `SystemExit` if `BRIDGE_TOKEN` is unset/empty.
    - `drone_bridge/bridge.py:44-45`: `Audit` replaces `self.token` with `[REDACTED]` before writing JSONL.
    - **Log scan:** searched all text files in `logs/` (`bridge-20261202.jsonl`) for the first 6 characters of `BRIDGE_TOKEN` from `.env` (without echoing the token): **not found**.

11. **Default bind `127.0.0.1:8700` & no firewall rule added — PASS**
    - `drone_bridge/bridge.py:352`: defaults to `host='127.0.0.1'`, `port=8700`, `workers=1`. `M5_BRIDGE_NOTES.md:14-19` confirms Docker reached it via `host.docker.internal:8700` with the default bind.
    - **`Get-NetFirewallRule | Where-Object DisplayName -match 'python|8700|bridge'`:**
      - `TCP/UDP Query User{...}C:\python3.8\python.exe` (DisplayName `Python`, Inbound Allow)
      - `TCP/UDP Query User{...}C:\users\mdibr\appdata\local\programs\python\python311\python.exe` (DisplayName `python.exe`, Inbound Allow)
      - **0 rules** matching `8700`, `bridge`, or `.venv-airsim`.

12. **Response shapes match `backend/app/drone.py` docstring — PASS**
    - `POST /mode`: returns `{"sent", "ack_result", "ack_ms", "observed_mode", "observed_ms", "error"}` (`mav.py:177`, `bridge.py:91-92`), matching `drone.py:4-6`.
    - `POST /disturbance/start`: accepts `{"run_id", "scenario_id"}`, returns `{"ok", "error"}` or `{"ok", "already"}` (`bridge.py:112-124, 278-280`), matching `drone.py:7`.
    - `POST /disturbance/stop`: accepts `{}` (no body required), returns `{"ok", "restored"}` (`bridge.py:151-164, 330-332`), matching `drone.py:8`.
    - `GET /state`: returns `mode`, `armed`, `true_ned`, `reported_ned`, `separation_m` plus extra diagnostic fields (`sitl_ok`, `relative_alt_m`, `rc3_override`, `last_statustext`, `telemetry_age_s`, `glitch_m`, `disturbance_active`, `disturbance_error`) (`bridge.py:77-78`, `mav.py:121-126, 317`), satisfying `drone.py:9`.

---

### D. Backend Change — **PASS**

- `backend/app/config.py:46`: adds `bridge_token: str = ""`.
- `backend/app/drone.py:33-34, 56-58, 70-71`: sends `headers={"X-Bridge-Token": s.bridge_token}` on `/mode`, `/disturbance/start`, `/disturbance/stop`, and `/state`.
- `backend/app/drone.py:35-38`: HTTP `400`, `401`, `503` raise `DroneError`, which `backend/app/executor.py:63-67` records as `dispatch_failed`.
- `backend/app/drone.py:44-46`: `httpx.TimeoutException` returns `{"sent": True, "ack_result": None, "ack_ms": None, "observed_mode": None, "observed_ms": None, "error": "timeout"}`, which `backend/app/executor.py:69-70` records as `outcome_unknown`.
- `backend/app/drone.py:39-40`: other HTTP ≥400 statuses return `{"sent": False, "ack_result": None, ..., "error": "bridge HTTP <status>"}` (safely mapped to `outcome_unknown` by `executor.py:69-70`).

---

### E. Tests — **PASS**

- **Bridge test suite:**
  - Command: `.\.venv-airsim\Scripts\python.exe -m pytest -q drone_bridge/tests`
  - Result: **`16 passed, 1 warning in 1.60s`** (warning is `StarletteDeprecationWarning` for `TestClient` using `httpx`).
- **Backend test suite:**
  - Command: `docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"`
  - Result: **`26 passed in 2.23s`** (13 existing + 13 new adapter tests in `backend/tests/test_drone_bridge.py`).
- **Prompt case coverage audit:**
  - **Unknown mode:** Covered — `test_unknown_mode_sends_nothing` (`drone_bridge/tests/test_bridge.py:65-69`: `RTL` -> 400, missing `proposal_id` -> 400, `link.calls == []`).
  - **Bad token:** Covered — `test_authentication` (`test_bridge.py:72-80`: missing and wrong token -> 401, no send, token absent from log), `test_missing_token_refuses_startup` (`test_bridge.py:171-174`), `test_audit_redacts_token_in_body` (`test_bridge.py:177-183`).
  - **Idempotency:** Covered — `test_repeated_id_sends_once_even_for_different_mode` (`test_bridge.py:83-88`) and `test_idempotence_survives_restart` (`test_bridge.py:91-97`).
  - **Ack timeout:** Covered — `test_real_command_ack_timeout` (`test_bridge.py:149-158`: exercises real `MavLink.set_mode`/`command` with `_wait` returning `None`, checks `sent=True`, `ack_result is None`, `error == 'ack timeout'`, RC3 release before `LAND`) and backend `test_timeout_remains_conservatively_sent` (`backend/tests/test_drone_bridge.py:63-68`).
  - **Non-SITL 503:** Covered — `test_non_sitl_refuses_all_operations` (`test_bridge.py:100-108`: all 6 endpoints -> 503, no sends/writes), `test_real_identity_blocks_send` (`test_bridge.py:161-168`: `(1,0)` and `(0,1)`), `test_stale_identity_blocks_send` (`test_bridge.py:186-193`), and backend `test_known_pre_dispatch_failure_raises` (`test_drone_bridge.py:46-51`: 400/401/503 -> `DroneError`).
  - **Restore:** Covered for `/disturbance/stop` — `test_stop_restores_original_and_start_is_idempotent` (`test_bridge.py:111-122`: verifies ramp writes > original, then `/disturbance/stop` restores exact `original`). *(Note: `/reset` itself does not have a dedicated unit test, though it delegates directly to `self.disturbance_stop()` at `bridge.py:208`.)*
  - **Degrees conversion:** Covered — `test_degrees_conversion` (`test_bridge.py:125-126`: `math.isclose(degrees_for_metres(15), 0.0001347473, abs_tol=1e-10)`).

---

### F. Live Evidence (`M5_BRIDGE_NOTES.md`, ClickHouse, Logs) — **PASS**

1. **ClickHouse `default.action_events` for live run `run-20261202T172330-ad44`:**
   - Ordered event sequence (10 events):
     1. `2026-12-02 17:23:30.838` — `run_started`
     2. `2026-12-02 17:23:36.843` — `baseline`
     3. `2026-12-02 17:23:48.915` — `disturbance_started` (`{"ok": true, "error": null}`)
     4. `2026-12-02 17:25:23.092` — `alert_raised`
     5. `2026-12-02 17:25:23.456` — `proposed` (`prop-04a37c0a6e`)
     6. `2026-12-02 17:25:24.330` — `approved` (`prop-04a37c0a6e`, actor `ibrahim`)
     7. `2026-12-02 17:25:24.363` — `dispatching` (`prop-04a37c0a6e`)
     8. `2026-12-02 17:25:25.640` — `ack_accepted` (`prop-04a37c0a6e`, actor `autopilot`)
     9. `2026-12-02 17:25:25.728` — `mode_observed` (`prop-04a37c0a6e`, actor `autopilot`)
     10. `2026-12-02 17:27:42.975` — `run_stopped`
   - Detail of `ack_accepted` and `mode_observed`:
     ```json
     {"sent": true, "ack_result": 0, "ack_ms": 8.52359994314611, "observed_mode": "ALT_HOLD", "observed_ms": 9.08840005286038, "error": null}
     ```
   - Comparison with `M5_BRIDGE_NOTES.md:47-52`:
     - Proposal ID: `prop-04a37c0a6e` — **exact match**.
     - `ack_ms`: `8.5236 ms` vs `8.52359994314611` — **exact match** (4 d.p. rounding).
     - `observed_ms`: `9.0884 ms` vs `9.08840005286038` — **exact match** (4 d.p. rounding).

2. **Bridge-down `dispatch_failed` event (`run-20261202T172907-d4e2`):**
   - Verified in ClickHouse `default.action_events`:
     - `2026-12-02 17:29:16.074` — `dispatch_failed` | `prop-09afc7a2db` | `system` | `{"error": "All connection attempts failed"}`
   - Full sequence (`run_started`, `disturbance_started (ok=false)`, `baseline`, `alert_raised`, `proposed`, `approved`, `dispatching`, `dispatch_failed`, `alert_cleared`, `alert_raised`, `proposed`, `expired`, `run_stopped`) matches `M5_BRIDGE_NOTES.md:76-85`.
   - First offline attempt (`run-20261202T172745-f25e`, `prop-e8bfdd37e5`) also verified in ClickHouse (`alert_cleared` before `approved`, followed by `expired` with `alert cleared since proposal`) and `m5_out/offline-first-attempt.json` (`approval_http: 409`).

3. **Repeated `proposal_id` in `logs/bridge-20261202.jsonl`:**
   - Lines 166–170 confirm **exactly one MAVLink send** for `prop-04a37c0a6e`:
     - Line 166: `mav_command_sent` (`command: 176`, `mode: "ALT_HOLD"`, `operation_id: "prop-04a37c0a6e"`)
     - Line 167–168: `mode_result` + first `POST /mode` HTTP 200
     - Line 169: `mode_idempotent` (`proposal_id: "prop-04a37c0a6e"`) — no second `mav_command_sent`
     - Line 170: second `POST /mode` HTTP 200 returning identical result
   - Line 171 also confirms `POST /mode` with `{"mode": "RTL"}` returned HTTP `400`.

4. **Number traceability & final state check:**
   - Max `separation_m` (`14.9940418458 m`, `83` samples, altitudes `20.007–20.030 m`, all armed with `rc3_override=true`): traced to `m5_out/positive-state.jsonl` and `m5_out/positive.json` (`14.994041845818971`).
   - Approval delays (`0.898 s` positive, `0.528 s` offline): traced to `decided_wall - created_wall` in `m5_out/positive.json` (`0.8981 s`) and `m5_out/offline.json` (`0.5276 s`).
   - Disturbance ramp (`30` steps of `+0.5 m` to `15.0 m`, `original=0.0`, confirmed restore to `0.0`): traced to `logs/bridge-20261202.jsonl` (`30` `disturbance_step` entries; `parameter_confirmed` `SIM_GPS1_GLTCH_X=0.0` at `17:25:47.084166+00:00`) and `m5_out/final-parameter-confirmation.json`.
   - Final state (`mode="LAND"`, `armed=false`, `relative_alt_m=4.145`, `rc3_override=false`, `glitch_m=0.0`, `disturbance_active=false`, `separation_m=0.03924843006186197`, `true_ned=[-16.09122657775879, -0.45829638838768005, -1.6052205562591553]`): traced to `m5_out/final-flight-state.json` and `m5_out/reset-final.json` (`ok=true, restored=true, armed=false`).
   - **Untraceable numbers:** None found.

---

### G. Current State — **PASS**

- **`.env` variable status (names only; no secrets printed):**
  - `DRONE_MODE = fake`
  - **SET:** `CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`, `MISTRAL_MODEL`, `AGENT_MODE`, `LANGFUSE_HOST`, `TIMESTRAL_MODEL`, `FORECAST_CONTEXT_S`, `FORECAST_HORIZON_S`, `FORECAST_STEP_S`, `REVIEW_THRESHOLD_DBHZ`, `SIGNAL_LOSS_S`, `OPERATOR_TOKEN`, `PROPOSAL_TTL_S`, `ALLOWED_ACTIONS`, `VEHICLE_ID`, `DRONE_BRIDGE_URL`, `LIBRECHAT_URL`, `CREDS_KEY`, `CREDS_IV`, `JWT_SECRET`, `JWT_REFRESH_SECRET`, `MEILI_MASTER_KEY`, `BRIDGE_TOKEN`
  - **EMPTY:** `MISTRAL_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LIBRECHAT_API_KEY`, `LIBRECHAT_AGENT_ID`
- **`GET http://localhost:8000/health`:**
  ```json
  {"ok":true,"clickhouse":true,"agent_mode":"stub","drone_mode":"fake","langfuse":false,"allowed_actions":["ALT_HOLD","LAND"],"settings":{"context_s":600,"horizon_s":60,"step_s":5,"threshold_dbhz":22.0,"ttl_s":30,"model":"mistralai/Timestral-123M"}}
  ```
- **Processes:**
  - Windows (`Get-CimInstance Win32_Process`): no `AirSim`, `AbandonedPark`, `UE4`, or `drone_bridge` process running (only 2 IDE `autopep8` LSP `python.exe` instances).
  - WSL (`wsl -d Ubuntu-22.04 -u ardu -- pgrep -a arducopter`): no output, exit code `1` (no `arducopter` running).
  - Docker (`docker ps`): `forewarn-backend-1` and `forewarn-clickhouse-1` running and healthy (alongside existing `sievaxis-*` containers).

---

## Must fix before demo

None. All M5 `drone-bridge` safety, contract, authentication, test, live-evidence, and cleanup checks passed.

## Nice to have

1. **Add a `/reset` unit test in `drone_bridge/tests/test_bridge.py`:** `/disturbance/stop` restoration is unit-tested, while `/reset` restoration + RC3 release + `LAND` + disarm wait is currently verified by code inspection and live evidence (`m5_out/reset-final.json`) rather than a dedicated fake-link test.
2. **Check HTTP status codes in `backend/app/drone.py` for `/disturbance/*` and `/state`:** `drone.py:59` and `drone.py:70-71` call `.json()` directly without checking `r.status_code` (safe because non-JSON errors are caught by `except Exception`, but explicit status handling would surface HTTP 401/503 more clearly in UI/logs).
3. **Starlette `TestClient` deprecation warning:** `.venv-airsim` emits `StarletteDeprecationWarning` during `pytest` (`httpx` vs `httpx2`); harmless for now, worth keeping in mind if upgrading Starlette.
