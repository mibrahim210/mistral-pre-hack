# Independent M8b/M8c verification

Verified 4 December 2026 (Europe/Paris). Reviewed `a4f1efb..4da1457`; no product implementation was changed during this review. **Safe to record: no.** The historical final run did not complete its GPS ramp, and three fresh AirSim executions crashed. Successful unit tests do not establish simulator readiness.

## Summary

| Check | Result | Evidence |
|---|---|---|
| Protected files and M8a scope | PASS | `store.py`, `executor.py`, `alerts.py`, `engine.py`, and `agent.py` have zero diff from `a4f1efb`. M8a commits `678c22e` and `d2a135c` contain only the documented drift timing and SYSTEM classification changes respectively. Hashes: `m8_out/verify-review.json`. |
| Bridge safety logic | PASS | AST-identical identity verification, command transport, parameter read/write guards, reader, mode dispatch/idempotency, ramp, and token middleware. Existing `/mode` and disturbance routes retain their validation and dispatch semantics. Scene additions enqueue cosmetic operations; restoration still persists/clears the original parameter as before. |
| New command surface | PASS with limitation | Only new command is `MAV_CMD_CONDITION_YAW` (115), called only by `/prepare`, after observed GUIDED, normal arm and takeoff, before LOITER. There is no fresh GUIDED-mode check immediately before yaw; GUIDED across an intervening autonomous mode change is **NOT VERIFIABLE** from this ordering alone. |
| Camera proxy token handling | PASS | `backend/app/main.py::_proxy_camera` sends the credential only in `X-Bridge-Token`. It returns PNG/meta, or fixed status/type messages; it does not forward upstream error bodies, headers containing credentials, or exception messages. Proxy regression tests pass. |
| Warm-up | PASS | Startup and `/runs` use `asyncio.create_task`; client construction and `models.list()` run in `asyncio.to_thread`. No generation call and no awaited network warm-up on `/runs`. Scheduling overhead is not a hard real-time latency guarantee. |
| Displayed frame and context | PASS with limitation | Preloaded `{src, meta}` swaps together; projection, connector distance and EW pill use `chaseFrame.meta`. Active controls use `run.scenario_id`, `run.speed`, `run.drift_start` and are disabled. Camera/projection/context tests pass. AirSim image, pose, truth and reported position are separate sequential RPC/snapshot reads, not an atomic sensor exposure. |
| Historical ACK/observation | PASS; saved summary FAIL | ClickHouse events contain 27.7715 / 248.7832 ms; saved summary incorrectly has nulls. See event table below. |
| Historical 30-step ramp | FAIL | Five steps to 2.5 m, then identity freshness failure. Restore confirmed. The 2.529 m separation is not evidence of resistance to a 15 m ramp. |
| Fresh A/B physical comparison | NOT VERIFIABLE | Incomplete sampler coverage in A; AirSim crashed before alert in B. No valid +30/+60 s displacement pair. |
| Simulator stability | FAIL | Three Application Error events: `AbandonedPark.exe`, `ucrtbase.dll`, exception `0xc0000409`, offset `0xa527e`. `m8_out/verify-crashes.json`. Root cause not established. |
| Sleep prevention / simulation scope | PASS | Process-scoped `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)` held by simulator supervisor; released during cleanup. SITL identity checks remained enabled; no hardware flight, wind writes, arbitrary parameters or volume deletion. |
| Bridge regression twice | PASS | 20/20 twice, 3.30 / 3.29 s; one Starlette/httpx deprecation warning, no flaky failures. |
| Backend regression twice | PASS | 66/66 twice, 15.16 / 4.55 s, separate fake/stub processes and temporary SQLite. Container initially lacked pytest; installed into its disposable layer. Host environments also lacked backend test dependencies; those collection failures are setup failures, not flaky tests. |
| Playwright twice | PASS | 27/27 twice, 6.0 / 3.4 min, fake/stub, retries=0, no failures or skips. `/record` passes in both full runs. `m8_out/verify-playwright-{1,2}.log`. |
| Allowed measurement fix | PASS | Finite timings required from the exact event details; complete +60 s coverage, sample gaps, accepted start, all 30 ramp steps and restore checked. Incomplete results expose only explicitly labelled observed lower bounds and fail with exit 2. Four focused checks passed twice. |
| OBS NVENC 1080p30 / AirSim FPS | FAIL / NOT VERIFIABLE | OBS 33.0.2 installed, but startup reports NVENC test failure / unsupported and failed `obs-nvenc.dll` initialization. No verified 60 s file. Native computer-use pipe unavailable; actual AirSim FPS not measured. `t.MaxFPS 30` is a cap, not an FPS result. |
| Final state | PASS | Six services running/healthy; fake/mistral; `/runs/current=null`; 41451/8700 closed; no AirSim/SITL/bridge or verification OBS process; sleep lease released. Volumes retained. `m8_out/verify-final-state.json`. Git worktree verified clean after the verification commit. |

## Exact added calls

New MAVLink command: `MAV_CMD_CONDITION_YAW`, absolute scene heading modulo 360, 30 deg/s, via the existing verified command transport. No new parameter or flight API was added; the only writable parameter remains `SIM_GPS1_GLTCH_X`. Existing mode/arm/takeoff/identity discovery commands were not introduced by M8b/c.

Added AirSim RPCs: `simGetImage` (chase/front), `simGetCameraInfo`, `simSetTimeOfDay` (enable/disable), `simEnableWeather` (enable/disable), and `simSetWeatherParameter` (Fog/Dust). New call sites also use the existing `simGetGroundTruthKinematics`, `simPlotLineStrip` (corridor, ring, redraw and thinner traces) and `simFlushPersistentMarkers` (clear/redraw/reset). `MultirotorClient` constructs a dedicated camera connection; `.client.close()` closes it. `Vector3r` and weather enums are local objects, not RPCs. No AirSim flight-control or teleport call was added.

## Historical final run: `run-20261203T223950-901e`

These are ClickHouse `action_events`, read through `/runs/{id}/events`, whose implementation queries that table directly. Evidence: `m8_out/verify-historical-events.json`.

| Event | Wall UTC, 2026-12-03 | Recorded GPS time |
|---|---|---|
| alert_raised | 22:44:03.170 | 2025-09-17 08:20:30 |
| proposed | 22:44:17.133 | 2025-09-17 08:20:32 |
| approved | 22:44:18.871 | N/A |
| dispatching | 22:44:18.997 | N/A |
| ack_accepted | 22:44:20.097 | N/A |
| mode_observed | 22:44:20.244 | N/A |
| disturbance_started | 22:44:22.448 | 2025-09-17 08:20:51 |

Both ACK and mode events contain `detail.ack_ms=27.771499939262867` and `detail.observed_ms=248.7832000479102`, `ack_result=0`, `observed_mode=ALT_HOLD`, `error=null`. These are bridge `perf_counter` intervals, not differences between ClickHouse insertion times. Alert-to-proposal was 13.963 s; approval preceded drift by 3.577 s.

The nulls are a summary extraction failure, not absent acknowledgements. Timings are nested in event `detail`; they are not top-level event fields. The original summary-generating script is absent from `m8_out` and git, so its exact faulty lookup or race cannot be proven. The replacement explicitly reads and validates the event details instead of inferring timings from proposal state.

`logs/bridge-20261203.jsonl` proves this ramp sequence (UTC):

| Time | Evidence |
|---|---|
| 22:44:22.306928 | disturbance_started, correct run/scenario, original parameter 0 |
| 22:44:23.435213 | step 0.5 m |
| 22:44:24.481614 | step 1.0 m |
| 22:44:25.502482 | step 1.5 m |
| 22:44:26.528754 | step 2.0 m |
| 22:44:27.963964 | step 2.5 m |
| 22:44:28.972530 | disturbance_error: fresh SITL identity required; heartbeat age 3.1565842 s, version age 3.6138694 s |
| 22:44:54.794198 | parameter_confirmed: SIM_GPS1_GLTCH_X = 0 |
| 22:44:54.804367 | disturbance_restored |

There are **5, not 30**, completed steps; no 15 m hold. The confirmed last nonzero parameter was `2.245788164145779e-05` degrees, about 2.5 m north. The guard correctly stopped further writes. Thus 2.529 m is consistent with the applied ramp actually ending at 2.5 m; it is not merely a sampler ending early during a completed 15 m ramp. Evidence extract: `m8_out/verify-historical-bridge.json`. The historical summary's 6.279 m true displacement has no retained per-second samples/velocity history to independently validate its maximum or cause.

## Fresh Run A/B attempts

Both used cameras, scene yaw 0, fog 0.08/dust 0.05, `DRONE_MODE=bridge`, `AGENT_MODE=mistral`, `2.1.2`, speed 1, start `08:16:20` GPS. Approval/rejection used the configured local operator credential without printing it. These were API decisions against the same operator gate; screenshots show the signed-in console. They were not a timed manual-click usability trial.

| Measurement | A: approve ALT_HOLD | B: reject |
|---|---|---|
| Run | `run-20261203T231742-79c3` | `run-20261203T233109-6b7e` |
| Alert / proposal UTC | 23:21:57.206 / 23:22:08.296 | 23:35:45.059 / 23:36:05.614 |
| Alert to proposal | 11.090 s | 20.555 s |
| Decision UTC | 23:22:08.603 | 23:36:06.495 |
| Decision minus drift event | -8.842 s | +16.588 s; bridge rejected disturbance start |
| Proposal to decision | 0.307 s | 0.881 s |
| ACK / observed | 29.3249 / 59.0508 ms | N/A: rejected, no dispatch |
| Last observed mode | ALT_HOLD observed before crash | LOITER before crash; no later live observation |
| Ramp | 22 steps to 11 m, then stale-identity error | No ramp accepted; event detail contains freshness error |
| Sampling | 211 attempts, 204 valid; ends before drift after observer interruption | 171 attempts, 54 valid; missing state after crash, not sustained 1 Hz successful sampling |
| Full-window maximum separation | NOT VERIFIABLE | NOT VERIFIABLE |
| Full-window maximum true horizontal displacement | NOT VERIFIABLE | NOT VERIFIABLE |
| True displacement at drift +30 / +60 s | NOT VERIFIABLE / NOT VERIFIABLE | NOT VERIFIABLE / NOT VERIFIABLE |

A's incomplete samples stop at 23:21:15.922 UTC, before alert/drift. B's last valid state is 23:32:04.945 UTC, also before alert/drift. Their tiny pre-drift observed displacement bounds (0.0576 / 0.0666 m) are **not** post-disturbance outcomes. An observer recovery interrupted A's first sampler; this was a verification-harness failure, preserved rather than hidden. A clean restart then crashed before replay; B's clean execution crashed before alert. Windows Application Error times are 23:23:06.682, 23:27:59.514 and 23:32:51.233 UTC. The first AirSim log ends around 23:22:45 UTC; event-report time is later than that last log activity. Startup/reset attempts also encountered normal position-estimate and identity freshness refusals; no bypass was used.

Evidence: `m8_out/verify-attempts.json`, `m8_out/verify-A-incomplete/`, `m8_out/live-verify-B-{events,record,result}.json`. Requested artifacts exist as `m8_out/live-verify-A-*.png`, `m8_out/live-verify-B-*.png`, and `live-verify-{A,B}-samples.csv`; A's originals are also archived. Plus-60 screenshots show camera fallback/stale simulator state, not a successful live scene.

### Physical interpretation and slide wording

`ALT_HOLD` controls attitude/altitude but does not command horizontal position hold or automatically brake existing horizontal velocity. A mode change therefore cannot promise zero displacement. Local ArduPilot `ArduCopter/mode_althold.cpp` uses pilot lean targets and vertical position control; it does not use a LOITER horizontal position target. Momentum at the switch requires velocity evidence; none was successfully retained around A's switch, so it cannot be claimed as the measured cause of this attempt's motion or the historical 6.279 m.

Read-only startup parameter evidence: `SIM_WIND_SPD=0`, `SIM_WIND_TURB=0`, `SIM_WIND_DIR=180`, `SIM_WIND_T=0`, `SIM_WIND_TC=5`; no wind parameter was written. These values do not demonstrate wind-induced motion. `AHRS_EKF_TYPE=3`, `EK3_SRC1_POSXY=3`, `EK3_SRC1_VELXY=3`; the logged GPS glitch modifies simulated GPS latitude (`libraries/SITL/SIM_GPS.cpp:587+`). Bridge separation compares AirSim truth with fused `GLOBAL_POSITION_INT`, not raw GPS offset. EKF dynamics can therefore make separation differ from the injected parameter. This source/parameter evidence is in `m8_out/verify-wind-source.txt`; no estimator innovation/velocity trace supports a more specific causal claim.

**One slide sentence:** “ALT_HOLD removes GPS position following while holding altitude, but existing horizontal motion can continue; this verification did not establish a displacement reduction.”

Do not use the historical “nearly half” comparison as a newly independently verified result, and do not invent X-versus-Y numbers for this recording.

## Performance and recording

| Metric | A | B |
|---|---|---|
| CPU mean / max during valid-state samples | 98.55% / 100% | 98.72% / 100% |
| Whole-attempt CPU mean / max, including failures | 98.03% / 100% | 68.27% / 100% |
| GPU mean / max over collected attempt samples | 34.69% / 53% (35 samples) | 29.04% / 45% (53 samples, predominantly after crash) |
| AirSim actual FPS | not measured | not measured |
| Distinct forecast cutoff count / median latency | 24 / 1661.95 ms | 33 / 635.95 ms; includes post-crash forecasts |
| Skipped forecasts at end | 12 | 12 |
| Observed browser WS closes | 0 | 0 |
| Camera failures / response count | 7 / 62, resumed observer only | 18 / 71 |

CPU uses system idle/kernel/user time deltas; GPU uses `nvidia-smi`. Camera failure counters combine non-OK responses and failed requests; denominator is response count, not total attempts. A's first browser period was not instrumented after observer restart, so whole-run WS/camera totals are NOT VERIFIABLE. Forecast medians come from ClickHouse via `/record`'s per-cutoff aggregate. Counters do not identify every reason a scheduled inference was skipped. The lower B CPU/latency figures cannot be advertised as performance with a healthy simulator.

OBS startup evidence: `m8_out/verify-obs-startup.log`, 00:37:22 Europe/Paris: `[NVENC] Test process failed: unknown`, `NVENC not supported`, `Failed to initialize module 'obs-nvenc.dll'`. The local control connection never became available during the attempt. **60 s NVENC 1080p30 recording: not measured (attempt failed)**. Native UI/FPS inspection was also unavailable because the computer-use native pipe could not connect. No recording throughput or FPS is inferred from configuration.

If CPU remains above 95%: first close unnecessary apps/observers, retain OMP/MKL=2, use one console tab, keep camera polling at its existing rates, and trial a 15–20 FPS Unreal cap with 960×540 chase rendering. Use GPU NVENC 1080p30 with a modest preset (P4/P5), single-pass, look-ahead off and no rescaling after NVENC works. Re-measure FPS, telemetry freshness, forecast timing and a full 60 s recording before accepting these settings. Do not select CPU x264 on this saturated host or weaken safety timeouts to hide telemetry loss.

## Allowed fixes and regressions

Only `frontend/e2e/console.spec.ts` and verification measurement scripts changed, alongside these requested documents. The `/record` test now installs an exact GET `/runs/{test_run}/record` response wait before navigation, awaits completion, and checks both the selected run and that proposal's timeline. Timeouts were not increased. This addresses an asynchronous hydration assumption; the previous claimed transient timeout cannot be assigned a proven root cause without its trace.

Measurement scripts validate timings from `ack_accepted`/`mode_observed` details, distinguish rejection from missing ACKs, flag missing/malformed state, refuse stale artifact reuse, validate drift+60 coverage and all 30 bridge steps/restore, and exit nonzero for incomplete evidence. The original historical outputs remain intact. Evidence PNG/CSV/JSON/log files remain local in ignored output directories; only the measurement source scripts are force-added to git. Four focused tests verify finite ACK extraction, missing-ACK failure, truncated coverage and failed ramps; they passed twice after the final reducer change.

Both full Playwright runs passed 27/27 (6.0 and 3.4 min), with retries disabled and no failures/skips. No flakes were observed in this pair. The earlier M8 `/record` timeout has no retained trace establishing its cause; this change removes the unsynchronized response/hydration assumption without increasing timeouts. First-run slowness is a duration observation, not evidence of a flaky test. No unrelated test/product fix was applied.

## Must fix before recording

1. Establish and resolve the reproducible AirSim `ucrtbase.dll / 0xc0000409` exits; the faulting module/exception alone does not establish a cause.
2. Obtain two healthy live A/B executions with a complete 30-step/15 m ramp, confirmed restore, uninterrupted successful samples through drift +60 s, and measured switch velocity. Only then publish displacement numbers.
3. Verify actual FPS and complete a real 60 s NVENC 1080p30 recording; resolve the OBS NVENC initialization failure first.
4. Reduce sustained CPU saturation and recheck forecast skips and heartbeat freshness. A Mistral response near/over the 21 s recorded warning lead can arrive after drift; warm-up has no demonstrated latency benefit.

Final restoration verified: `DRONE_MODE=fake`, `AGENT_MODE=mistral`, no replay, six healthy services, no simulator listeners/processes, and inactive sleep lease. AirSim was stopped/already exited before SITL and bridge shutdown. Bridge SQLite has zero pending restoration rows; all persistent volumes and audit/idempotency data were preserved. Only the listed documents, `/record` test and measurement scripts are included in the verification commit; the worktree is clean after commit. **Safe to record: no.**
