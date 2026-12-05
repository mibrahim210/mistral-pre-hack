# M8s progress

## Handover from Codex (2026-12-04 03:15 Europe/Paris)

Taken over after Codex stopped mid-way. Phase 0 safe state check and Phase 1 reconstruction completed.

### Phase 0 safe state summary
- **Simulator stack**: RUNNING and healthy (`verify_simulator.py --fps 20`, `AbandonedPark.exe` on TCP `41451`, WSL `arducopter`/`mavproxy`, `python -m drone_bridge.bridge` on TCP `8700` and UDP `14550`). No OBS, Playwright, or sampler running.
- **Replay**: `GET /runs/current` returned `null`.
- **Bridge safety state**: `GET /state` returned `sitl_ok=true`, `mode=STABILIZE`, `armed=false`, `relative_alt_m=0.004`, `glitch_m=0.0`, `disturbance_active=false`, `pending_restore=false`, `heartbeat_age_s=0.36`, `stability_flags={traces: "on", serialize: "off"}`. `logs/bridge-state.db` `disturbance` table is empty (`[]`).
- **Docker & `/health`**: `backend`, `clickhouse`, `frontend` running (healthy); `librechat`, `meilisearch`, `mongodb` exited (copilot profile stopped for load reduction). `/health` reports `agent_mode=mistral`, `drone_mode=bridge`.
- **`.env` (non-secret)**: `DRONE_MODE=bridge`, `AGENT_MODE=mistral`, `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, `BRIDGE_SCENE_YAW_DEG=0`, `BRIDGE_SCENE_FOG=0.08`, `BRIDGE_SCENE_DUST=0.05`. All secrets (`CLICKHOUSE_PASSWORD`, `MISTRAL_API_KEY`, `LANGFUSE_*`, `OPERATOR_TOKEN`, `LIBRECHAT_API_KEY`, `CREDS_KEY`, `JWT_*`, `MEILI_MASTER_KEY`, `BRIDGE_TOKEN`) are SET.
- **Protected files**: zero diff in `backend/` and `frontend/` since `000677a`; `m8_out/m8s/safety-check.json` confirms all protected files and bridge safety functions intact.
- **Test suites (all green)**: Bridge `26/26 passed` (includes 6 new tests in `drone_bridge/tests/test_stability.py`), `m8_out/test_verify_measurements.py` `4/4 passed`, Backend `66/66 passed`.

### Uncommitted Codex changes disposition
- **KEEP**: `docker-compose.yml` (CPU limits: ClickHouse 1.0, backend 2.0), `drone_bridge/bridge.py` (`BRIDGE_SCENE_TRACES`, `BRIDGE_AIRSIM_SERIALIZE`, `/state` observability fields), `drone_bridge/mav.py` (`AirSimTransport` serialization + method-only audit, bounded/throttled traces, `velocity_ned`), `drone_bridge/tests/test_stability.py`, `m8_out/verify_measurements.py`, `m8_out/verify_sampler.py`, `m8_out/verify_simulator.py`, `scripts/m8s_common.py`, `scripts/m8s_resources.py`.
- **FINISH -> KEEP**: `m8_out/verify_live.cjs` (fixed `path.join(out, 'verify_sampler.py')` -> `path.join(__dirname, 'verify_sampler.py')` so `M8_VERIFY_OUT` overrides work).

### M8s steps status at handover

| Step | Topic | Status | Evidence / Notes |
|---|---|---|---|
| 1 | Forensics | **DONE** | Commit `5c2c619`, `scripts/m8s_forensics.py`, `m8_out/m8s/forensics.json`, `m8_out/m8s/safety-check.json`. |
| 2 | Load reduction | **PARTIAL** | `load-0-baseline.json` valid (98.0% mean CPU, 0 state/cam failures). `load-1-copilot-stopped.json` crashed mid-way (24/60 state failures). `load-2-cpu-limits.json` invalid (60/60 state failures, simulator down). `--fps 20` is now running; clean post-mitigation load measurement still needed. |
| 3 | Stability flags | **PARTIAL** | `BRIDGE_SCENE_TRACES` (`on`/`off`/`throttled`) and `BRIDGE_AIRSIM_SERIALIZE` (`on`/`off`) implemented and unit-tested (`26/26` green); not yet soak-validated or selected in `.env`. |
| 4 | Soaks | **NOT STARTED** | No soak artifacts in `m8_out/m8s/`. |
| 5 | Run A / B | **NOT STARTED** | No M8s Run A/B artifacts. |
| 6 | Recording | **NOT STARTED** | No M8s recording artifacts. |
| 7 | Regressions / verification | **NOT STARTED** | No M8s regression logs. |
| 8 | Final docs / cleanup | **NOT STARTED** | `M8S_REPORT.md` not yet written. |
| 9 | Operator hand-off | **NOT STARTED** | No preflight, between-runs, `OPERATOR_TEST`, or live UI check artifacts yet. |

---

Timebox: started 2026-12-04 01:51 UTC (02:51 Europe/Paris); deadline 05:21 UTC (06:21 Paris). Base commit: 000677a. No protected backend edits, safety threshold changes, dataset/venv/MinIO changes, WSL shutdown/config changes or driver installs are authorized.

## Step 1 — read-only forensics

- Read the requested reports, bridge sources, crash signatures and bridge logs. Evidence: `m8_out/m8s/forensics.json`; repeatable extractor: `scripts/m8s_forensics.py`.
- Log ends: 23:22:45.518, 23:27:23.498, 23:32:07.713 UTC, all receiving-rotor-control errors. First run's final 10 s contain five ramp steps (9–11 m), then heartbeat-age 3.9647 s refusal at 23:22:43.518. The other windows contain only HTTP audit records.
- Existing logs lack AirSim RPC begin/end records. Exact in-flight RPCs and actual marker counts per second are not retrospectively verifiable. Source schedules two persistent trace segments per truth-loop iteration (nominal 1 Hz), while a ring-clear can redraw up to 500 stored pairs; this is a source bound, not a measured crash cause.
- The only CrashContext XML was modified at 20:40:09 UTC, predating these runs, and records an access violation at address 0x130. It is not a callstack for the three ucrtbase/0xc0000409 exits.
- Three matching WER archive directories exist but their contents are access-denied even from the approved execution context; permissions were left unchanged. Windows Application Error signatures remain available in `m8_out/verify-crashes.json`.
- No H1/H2/H3 cause is established yet. New transport-level method-only timings will distinguish overlap, plot rate and stalled calls prospectively.
