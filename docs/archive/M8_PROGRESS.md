# M8a Progress Log — Demo Polish & Scenario Timing

## Item 1 — Drift timing (`drift_start`) (2026-12-03)

- ClickHouse `scenarios` table altered in place (`ALTER TABLE scenarios ADD COLUMN IF NOT EXISTS drift_start Nullable(DateTime64(3, 'UTC'))`) and populated with the 4 REVIEW-row crossing timestamps (GPS) from `m3_out/final.csv`:
  - `2.1.1 = 2025-09-17 07:15:35`
  - `1.8.1 = 2025-09-15 14:55:25`
  - `2.1.2 = 2025-09-17 08:20:51`
  - `3.3.1 = 2025-09-16 09:33:56`
  All 4 `gnss_telemetry` `(rows, gap, no_obs)` triples verified unchanged. Added the same `ALTER`/`UPDATE` block to `load_clickhouse.py`.
- `backend/app/engine.py` (minimal authorised edit): `Run` and `Run.summary()` now include `drift_start`, `Engine.start` queries `coalesce(drift_start, window_start) AS drift_start`, and `Engine._loop` triggers disturbance at `run.drift_start or run.window_start`. Added `backend/tests/test_drift_timing.py`.
- `backend/app/main.py`: `GET /scenarios` returns `drift_start`; `run_config` event records `drift_start` and `mistral_model`.
- `frontend/lib/types.ts` & `frontend/app/page.tsx`: added `drift_start` chip (`Simulated GPS drift starts at the recorded signal crossing (HH:MM:SS GPS)`) and set default replay start to `data_start` for scenarios with `drift_start`.

## Item 2 — Classification honesty (`agent.py` `SYSTEM`) (2026-12-03)

- Added the single classification honesty rule to `backend/app/agent.py` `SYSTEM` (no changes to `Decision`, model, or flow).
- Added `backend/tests/test_classification_honesty.py` covering the `SYSTEM` rule and 3 evidence fixtures (`spoofing` on `capture_suspected=True`, `jamming` on `no_obs_s_60s>=10`/`sats_min_60s<=4`, `unknown` on `2.1.1` C/N0 drop with 15 sats and 0 `no_obs`).
- Backend pytest: **60 passed in 3.30 s**.
- Real Mistral Large 4 (`mistral-large-4-0`, `reasoning_effort="low"`) call on `2.1.1` crossing evidence (`avg_cn0=21.5`, `sats_min_60s=15`, `no_obs_s_60s=0`, `capture_suspected=False`): returned `suggested_type="unknown"`, `action="ALT_HOLD"`, `type_confidence=0.6`, explicitly citing that neither capture nor jamming criteria were met.

## Item 3 — Copilot DOMAIN BRIEF & `latest_run` snapshot (2026-12-03)

- Added `DOMAIN BRIEF` (covering `ALT_HOLD`/`LAND`, why `RTL` is disallowed under spoofing, jamming vs spoofing experimental classification, held-out backtest summary `2.1.2` / `3.3.1`, and `latest_run` fallback when no run is active) to `backend/app/copilot.py` `SYSTEM`.
- Wrote identical instructions to `librechat/AGENT_INSTRUCTIONS.md` for the user to paste into the **"Forewarn Copilot"** agent in LibreChat (`http://localhost:3080`).
- Extended `GET /readonly/snapshot` in `backend/app/main.py` with `latest_run` (plus its proposals and events when no run is active).

## Item 4 — Copilot layout (left-column card under Tactical Map) (2026-12-03)

- Converted `frontend/components/CopilotDrawer.tsx` from a `fixed bottom-4 right-4` floating drawer to a collapsible inline card.
- Moved `<CopilotDrawer />` in `frontend/app/page.tsx` into the left column directly under `<TacticalMapCard />` so nothing can overlap `ProposalCard`.
- Added bounding-box non-overlap assertion between `copilot-drawer` and `agent-proposal-card` in `frontend/e2e/copilot.spec.ts`.

## Item 5 — Event log `run_config` formatting (2026-12-03)

- Mapped `run_config` in `frontend/components/EventLogTable.tsx` to `"Run configuration recorded"`.
- Summarized `run_config` detail as `"Run configuration recorded · threshold 22 dB-Hz · TTL 30 s · agent mistral-large-4-0 · drone fake"` (using `stub` when `agent_mode === "stub"`), plus a collapsible `<details>` block (`summary` = `"details"`) rendering wrapped JSON with zero horizontal overflow.

## Item 6 — Langfuse evidence JSON re-verified (2026-12-03)

- Re-queried approved Large 4 trace `70c5b35ae267c5f7ce59f0bab68b5114` (`run-20261203T182256-6ca9`, `prop-57a2fa6c07`, `ALT_HOLD`, `mode_observed`) via Langfuse Cloud v2 observations (`fields=core,basic,io,usage,metadata,model`), v2 tag filters, and v3 scores (`GET /api/public/v3/scores`), and saved the complete self-consistent JSON to `m8_out/langfuse-trace-verified.json` (and updated `m7_out/langfuse-approved-check.json`):
  - `session_matches_run_id`: `true` (`run-20261203T182256-6ca9`)
  - `verified_tags`: `["forewarn", "forecast"]`
  - `mistral_decide`: `type="GENERATION"`, `model="mistral-large-4-0"`, `usageDetails={"input": 740, "output": 1382, "total": 2122}`
  - `scores`: `execution_outcome=1`, `human_decision=1`
  - `thinking_hits`: `[]`
- Direct trace URL for user UI confirmation: `https://cloud.langfuse.com/project/cmx7ecjj10246ad0e9hxtx4de/traces/70c5b35ae267c5f7ce59f0bab68b5114`.
- Added `m8_out/` to `.gitignore`.

## Item 7 — Final Tests & Restoration (2026-12-03)

- Backend pytest: **60 passed, 0 failed, 0 skipped** (`3.31 s`).
- Frontend `npx tsc --noEmit` + `npm run build` + Docker frontend build: **PASS** (exit 0).
- Playwright full 19-test suite in `AGENT_MODE=stub` (clean consecutive pair, 0 skipped):
  - **Clean Run 1:** **19 passed, 0 failed, 0 skipped** (`3.3 m`, exit 0) — includes `copilot.spec.ts` non-overlap check + live LibreChat verification (`9.0 s`).
  - **Clean Run 2:** **19 passed, 0 failed, 0 skipped** (`2.9 m`, exit 0) — `copilot.spec.ts` (`6.6 s`).
- Restored `AGENT_MODE=mistral` in `.env`, recreated `backend`, confirmed `/health` reports `agent_mode=mistral`, `drone_mode=fake`.
- Pending user action: paste `librechat/AGENT_INSTRUCTIONS.md` into **"Forewarn Copilot"** in LibreChat (`http://localhost:3080`) so we can run the 4-chip verification into `m8_out/copilot-chips.txt`, and visually confirm trace `70c5b35ae267c5f7ce59f0bab68b5114` in Langfuse Cloud UI.

## M8a Follow-up Checks (2026-12-03, no code changes)

### 1. Copilot chips via LibreChat (`m8_out/copilot-chips.txt`) — **8/8 PASS**
- All 8 answers (4 idle + 4 live during `run-20261203T200245-521f`, `2.1.1`, pending proposal `prop-f223dc50f6`) returned `HTTP 200` and **`X-Copilot-Backend: librechat`**.
- **Idle (no replay running):**
  - `Why ALT_HOLD and not RTL?`: **PASS** (RTL flies home on estimated/spoofed position; ALT_HOLD uses barometer without GPS position control; `allowed_actions` = `ALT_HOLD`, `LAND`).
  - `Jamming or spoofing?`: **PASS** (classification is experimental; C/N0 alone often cannot tell them apart; honestly declined to label with no signal telemetry on `latest_run`).
  - `Held-out backtest results`: **PASS** (`2.1.2` = 21.0 s lead, 1/1; `3.3.1` = 331.0 s lead, 2/6 noisy; `q50 ≈ naive`, value is `q10` early warning).
  - `Draft incident report`: **PASS** (cited `latest_run` `run-20261203T193331-9af5` + timestamps and honestly reported `proposals: []` with no fabricated proposal ID).
- **Live (`run-20261203T200245-521f`, `prop-f223dc50f6`):**
  - `Why ALT_HOLD and not RTL?`: **PASS**
  - `Jamming or spoofing?`: **PASS**
  - `Held-out backtest results`: **PASS**
  - `Draft incident report`: **PASS** (cited `run-20261203T200245-521f`, `prop-f223dc50f6`, GPS & wall timestamps).

### 2. Demo timing on scenario `2.1.2` (`drift_start = 2025-09-17 08:20:51` GPS, `start = data_start = 08:16:20` GPS)
- **2a (`AGENT_MODE=stub`, `DRONE_MODE=fake`, speed 5, `run-20261203T200533-3245`):**
  - `baseline`: `08:17:19` GPS
  - `alert_raised`: `08:20:30` GPS
  - `proposed`: `08:20:38` GPS
  - `disturbance_started`: `08:20:51` GPS
  - **Recorded lead (`disturbance_started - alert_raised`):** **`21.0 s`** (`alert_raised < proposed < disturbance_started`).
- **2b (`AGENT_MODE=mistral`, `DRONE_MODE=fake`, speed 1, `run-20261203T201449-7790`):**
  - `baseline`: `08:17:19` GPS
  - `alert_raised`: `08:20:30` GPS (wall `20:19:00.332` UTC)
  - `proposed` (`prop-c07c1d6950`): `08:20:30` GPS (wall `20:19:17.231` UTC) → **alert → proposal wall clock: `16.9 s`** (`16.899 s`)
  - `disturbance_started`: `08:20:51` GPS (wall `20:19:20.847` UTC)
  - `expired`: wall `20:19:47.234` UTC (left pending until natural 30 s TTL expiry)
  - **Recorded lead:** **`21.0 s`**
  - **Proposal arrived BEFORE drift started:** **YES** (`3.6 s` ahead in wall clock; `21.0 s` ahead in recorded GPS time).

### 3. Evidence quality & Langfuse trace on `run-20261203T201449-7790` (`m8_out/langfuse-demo-run.json`)
- **Baseline:** `baseline.cn0 = 37.56 dB-Hz` (well above 30 dB-Hz), `baseline.sats = 22.0`; baseline window `08:16:20–08:17:19` GPS is well before `window_start = 08:20:18` GPS.
- **Langfuse trace `d3ae4991b3f6fea265fd829eeb48ca95`:**
  - `session_matches_run_id: true`, `verified_tags: ["forewarn", "forecast"]`, `thinking_hits: []`
  - `mistral.decide`: `model = "mistral-large-4-0"`, `usageDetails = {input: 810, output: 1624, total: 2434}`
  - `suggested_type = "unknown"` (follows honesty rule: `capture_suspected=false`, `no_obs_s_60s=0`, `sats_min_60s=7`), `type_confidence = 0.6`, `action = "ALT_HOLD"`.

### 4. Final state
- `AGENT_MODE=mistral`, `DRONE_MODE=fake`, no replay running, all 6 Docker services healthy, `git status` clean.

## STEP 0 — Copilot wording fix (overpowering spoofing) (2026-12-03)

- Added the overpowering-spoofing wording rule to `DOMAIN BRIEF` in `backend/app/copilot.py` and `librechat/AGENT_INSTRUCTIONS.md`.
- Rebuilt `backend`; all **60/60** backend tests pass (`3.01 s`).
- After the user pasted the updated instructions into LibreChat, verified `"Jamming or spoofing?"` during `2.1.1` signal loss (`run-20261203T202815-b5d6`, cutoff `07:26:34` GPS, `sat_count=0`, `no_obs=1`):
  - `HTTP 200`, `X-Copilot-Backend: librechat`, `contains_not_spoofing=False`, `contains_not_jamming=False`, `contains_overpowering_spoofing=True` → **PASS**.
  - Saved full response to `m8_out/copilot-wording.txt`; replay stopped cleanly.

# M8b — Live AirSim Camera View & Pinned Labels

## STEP 1 — AirSim cameras (`m4_out/settings-mode-a-camera.json`) (2026-12-03)

- Rediscovered WSL `Ubuntu-22.04` NAT IPs: unchanged (`LocalHostIp=172.17.240.1`, `UdpIp=172.17.244.191`).
- Backed up `Documents\AirSim\settings.json` to `Documents\AirSim\settings.json.m8-backup-20261203-213928`. Kept `m4_out/settings-mode-a.json` untouched.
- Created `m4_out/settings-mode-a-camera.json` with `"chase"` (`X=-12, Y=0, Z=-5, Pitch=-20, Roll=0, Yaw=0`, `960x540`, `FOV_Degrees=90`) and `"0"` (`X=0.25, Y=0, Z=0, Pitch=0, Roll=0, Yaw=0`, `640x360`, explicit pose required by AirSim 1.8.1).
- Launched AirSim visible (`-windowed`, `-ExecCmds="t.MaxFPS 30,r.SetRes 960x900w"`), waited for TCP 41451, launched `launch_mode_a.sh`, and verified `simGetImage`:
  - `"chase"` → `m8_out/step1-chase.png` (`1,069,134` bytes, `95.8 ms`, `fov=89.90°`, `camera_quat_wxyz=[0.984808, 0.0, -0.173648, 0.0]`)
  - `"0"` → `m8_out/step1-front.png` (`429,403` bytes, `144.1 ms`)
  - Saved real camera pose sample to `m8_out/step1-camera-info.json`.
- Cleaned up AirSim first, then SITL, and released the process-scoped sleep lease.

## STEP 2 — Bridge camera, markers, and scene composition (2026-12-03)

- `drone_bridge/mav.py` (additive):
  - Added `heading_deg` to `MavLink.snapshot()` and `MavLink.set_yaw(heading_deg)` (`MAV_CMD_CONDITION_YAW`).
  - Added `AirSimCamera` with its own dedicated AirSim RPC client & lock, allowlist `{"chase": "chase", "front": "0"}`, 4 fps per-camera cache (`min_interval_s=0.25`), PNG IHDR dimension extraction, and compact `X-Frame-Meta` JSON (< 2 KB).
  - Added persistent scene markers (`set_corridor` 150 m green line, `set_ew_ring` 48-segment 25 m red ring 40 m ahead at ground level, `clear_ew_ring` flush+redraw corridor & traces) and cosmetic scene controls (`apply_scene_cosmetics` low sun + fog/dust, `reset_scene_cosmetics`) to `AirSimTruth`.
- `drone_bridge/bridge.py` (additive):
  - Added `GET /camera/{name}` and `GET /camera/{name}/frame` (token-protected, 404 on unknown camera, 503 when AirSim unreachable, `Cache-Control: no-store`, `X-Frame-Meta` exposed).
  - Wired `MAV_CMD_CONDITION_YAW` (in `GUIDED` before `LOITER`), corridor + cosmetics in `/prepare`, EW ring in `/disturbance/start`, ring removal in `/disturbance/stop`, and cosmetics/markers reset in `/reset`. Configurable via `BRIDGE_SCENE_YAW_DEG`, `BRIDGE_SCENE_FOG`, `BRIDGE_SCENE_DUST`, `BRIDGE_SCENE_TOD`.
- `drone_bridge/tests/test_camera_scene.py`: **19 passed in 1.46 s** (16 existing + 3 new tests covering allowlist, auth, rate-limit cache, 503, `X-Frame-Meta` schema/size, markers, yaw ordering, and no extra parameter writes).

## STEP 3 — Backend camera proxy (`backend/app/main.py`) (2026-12-03)

- Added `GET /drone/camera/{name}` and `GET /drone/camera/{name}/frame` in `backend/app/main.py` proxying to `drone-bridge` with `X-Bridge-Token`, 2 s timeout, `image/png`, `Cache-Control: no-store`, and `X-Frame-Meta` exposed via `Access-Control-Expose-Headers`.
- Returns `404 {"detail": "no simulator in fake mode"}` in fake mode and `503` (never echoing the token) when the bridge is down.
- Added `backend/tests/test_camera_proxy.py`; all backend tests pass (**63 passed in 3.10 s**).

## STEP 4 & 4b — Frontend 3D `SimulatorViewport`, projection, Stitch overlays & tests (2026-12-03)

- Added `NEXT_PUBLIC_SIM_CAMERA` build arg (default `on`) to `docker-compose.yml` and `frontend/Dockerfile`.
- Added `frontend/lib/projection.ts` (NED → camera frame via inverse unit quaternion → pinhole pixel projection).
- Updated `frontend/components/SimulatorViewport.tsx`:
  - Polls `/drone/camera/chase/frame` (500 ms) and `/drone/camera/front` (1000 ms) with off-screen `Image` preload swap, `3D view | Track` toggle, and 3-failure auto-fallback to Track with `"camera unavailable"` and 10 s retry.
  - Renders Stitch-style SVG overlays (`true path`, `GPS-reported position`, `"true = GPS"` when < 12 px, dashed `"GPS error N.N m"` connector, `"EW zone"` 15 m above ground, `"corridor"`, `ONBOARD CAM`/`EO-SIM` inset, hover/focus tooltips, and `aria-pressed` legend toggles persisted in `sessionStorage` across both 3D and Track views).
  - Preserves exact Track view behaviour when `DRONE_MODE=fake` or `NEXT_PUBLIC_SIM_CAMERA=off`.
- Added `frontend/e2e/camera.spec.ts` (5 tests: projection unit checks including Step 1 AirSim quaternion + 4 mocked-route E2E tests).
- Full Playwright regression in `AGENT_MODE=stub` (0 skipped):
  - **Run 1:** **24 passed, 0 failed, 0 skipped** (`4.6 m`).
  - **Run 2:** **24 passed, 0 failed, 0 skipped** (`3.6 m`).
- Restored `AGENT_MODE=mistral` and rebuilt `backend`.

## STEP 5 — Live AirSim + SITL + bridge framing, accuracy, resources & Run A/B (2026-12-03)

- **5a Framing (`m8_out/framing-{0,120,240}.png`):** Captured 3 yaw candidates with corridor + test EW ring (`glitch_m=0.0` confirmed restored after each). Selected **`BRIDGE_SCENE_YAW_DEG=0`** (`m8_out/framing-0.png`, 817,082 B: drone centered, corridor + EW ring + Ferris wheel clearly framed) and saved to `.env`.
- **5c Label accuracy:** Across all 3 framing captures (`960×540`), projected `points.true` landed at `(480.0, 292.0)`, `(480.2, 291.9)`, `(479.8, 292.0)` — **≤ 2 px** error from drone body center (threshold 15 px, zero fudge offsets), visually confirmed on live screenshots.
- **5b Resources (`m8_out/step5-resources.json`):** 90 s `m4_resources.ps1` sample during Live Run A with 3D console open and camera polling active (`t.MaxFPS 30`): CPU `93–100%` (mean `98.8%`), GPU `18–39%` (mean `29.6%`), VRAM `1,198–1,199 / 8,192 MiB`, Unreal working set `263.7–390.4 MB`.
- **5d & 5e Live Runs A & B (`2.1.2`, 1×, `DRONE_MODE=bridge`, `AGENT_MODE=mistral`, `start = 08:16:20` GPS; `m8_out/step5-live-summary.json`):**
  - **Run A (Approve `ALT_HOLD`, `run-20261203T213720-6aa4`, `prop-6efd6cfce3`):** alert `21:41:33.668`, drift `21:41:53.761`, proposed `21:41:58.133` (`+24.5 s`), approved `21:41:59.130` (`ack_ms=13.4 ms`, `observed_ms=20.3 ms`), `final_mode=ALT_HOLD`, `max_separation_m=14.832 m`, `max_true_displacement_m=7.424 m`.
  - **Run B (Reject → `LOITER`, `run-20261203T214335-578d`, `prop-6a6d6c57b9`):** alert `21:47:47.438`, proposed `21:47:58.409` (`+11.0 s`, `9.1 s` before drift), rejected `21:47:58.810`, drift `21:48:07.525`, `final_mode=LOITER`, `max_separation_m=14.129 m`, `max_true_displacement_m=13.811 m`.
  - Captured all 6 required screenshots: `m8_out/live-before.png`, `live-drafting.png`, `live-pending.png`, `live-approved.png`, `live-drift.png`, `live-rejected-drift.png`.
- **5f Cleanup:** Stopped AirSim first, then SITL (`Ubuntu-22.04`), then bridge; released sleep lease; restored `DRONE_MODE=fake` in `.env` and recreated `backend`. Verified `/health` reports `ok=true, clickhouse=true, agent_mode="mistral", drone_mode="fake", langfuse=true`, no replay running, all containers running (`http://localhost:3080` returns `200`).

## STEP 6 — Documentation & Final Commit (2026-12-03)

- Wrote `M8_CAMERA_NOTES.md` covering camera settings, endpoints & `X-Frame-Meta` schema, scene settings, framing candidates, FPS/resources, label pixel accuracy, Run A/B table, test counts, known limits, and rollback steps.
- Final state: `AGENT_MODE=mistral`, `DRONE_MODE=fake`, no AirSim/SITL/bridge running, no replay running, `git status` clean.

# M8c — Final Visual Polish Before Recording

## Item 1 — Context bar honesty (`frontend/app/page.tsx`, `frontend/e2e/context-bar.spec.ts`) (2026-12-03)

- While a run is active (`run.status === "running"`), the scenario and speed `<select>` controls display `run.scenario_id` and `run.speed` and are disabled; the drift chip displays `run.drift_start` (falling back to the selected scenario's `drift_start` when idle).
- Renamed the start-offset checkbox to `"Start from data start (full forecast context)"` and ensured checking it sends `start = data_start` (including for scenarios with `drift_start`).
- Added `frontend/e2e/context-bar.spec.ts` (**2 passed, 0 failed**).

## Item 4 — Pill collision avoidance (`frontend/lib/projection.ts`, `SimulatorViewport.tsx`, `camera.spec.ts`) (2026-12-03)

- Added `resolvePillCollisions()` in `frontend/lib/projection.ts`: when pill bounding boxes intersect, pushes the later pill vertically by `height + 4 px` (trying up, then down, clamped inside the viewport).
- Routed all 3D overlay pills in `SimulatorViewport.tsx` through `resolvePillCollisions()` and rendered SVG leader lines connecting displaced pills back to their anchor dots/points.
- Added collision Playwright test in `frontend/e2e/camera.spec.ts` (two dots 10 px apart + EW zone + corridor stacked on the same pixel → zero pairwise box intersections, leader line present): **6 passed, 0 failed** (`9.5 s`).

## Item 7 — LibreChat Docker healthcheck (`docker-compose.yml`) (2026-12-03)

- Set `user: "1000:1000"` (avoiding `unable to find user node` containerd passwd lookup) and replaced healthcheck with plain HTTP check `["CMD", "wget", "-qO-", "http://localhost:3080/"]`.
- Recreated `forewarn-librechat-1`; `docker compose --profile copilot ps` reports all **6/6** services `running (healthy)`.

## Item 5 — Mistral client warm-up (`backend/app/main.py`, `backend/tests/test_warmup.py`) (2026-12-03)

- Added non-blocking background `_warmup_mistral()` in `backend/app/main.py` (`agent.py` untouched), invoked at startup and `POST /runs` via `asyncio.create_task`, calling `agent._get_mistral_client(key).models.list()` and logging duration (`168.8–266.1 ms`).
- Backend pytest: **66 passed in 4.13 s** (63 existing + 3 new warm-up tests).
- 3-cycle benchmark (`2.1.1`, speed 2, start `07:14:20`, `AGENT_MODE=mistral`, `DRONE_MODE=fake`, each proposal rejected):
  - Cycle 1 (`run-20261203T221425-9f99`): `19.673 s`
  - Cycle 2 (`run-20261203T221522-5818`): `19.085 s`
  - Cycle 3 (`run-20261203T221619-f926`): `30.660 s`
  - **Median:** **`19.673 s`** vs M7 baseline median `16.1 s` — **no gain** (server-side Large 4 inference variance dominates the ~200 ms TLS/client init). Warm-up kept as harmless non-blocking hygiene.

## Item 2 — Scene lines & front camera pitch (`drone_bridge/mav.py`, `m4_out/settings-mode-a-camera.json`) (2026-12-03)

- Updated `AirSimTruth.set_corridor()` to draw the 150 m green corridor at ground level + 0.3 m (`ground_z - 0.3` in NED) instead of flight altitude.
- Halved persistent true/reported trace thickness (`TRACE_THICKNESS = 10`, down from `20`) while keeping traces at flight altitude.
- Updated front camera `"0"` in `m4_out/settings-mode-a-camera.json` to `Pitch: -35.0` (still `640×360`).
- Bridge pytest: **20 passed in 3.47 s** (19 existing + 1 new ground-corridor & trace-thickness test).
- Verified 3 live onboard frames (`m8_out/onboard-check-{1,2,3}.png`, `640×360`): saturated red/green/cyan coverage `0.0%` on all 3 frames (threshold `≤ 10%`).

## Item 3 — Atmosphere defaults & fog comparison (`drone_bridge/bridge.py`, `drone_bridge/mav.py`) (2026-12-03)

- Updated defaults to `BRIDGE_SCENE_FOG=0.08`, `BRIDGE_SCENE_DUST=0.05` (keeping `BRIDGE_SCENE_YAW_DEG=0`).
- Captured side-by-side comparison frames at yaw `0°` with ground corridor + EW ring active (`glitch_m=0.0` restored after each):
  - `m8_out/framing-0-fogA.png` (`815,789` B) — `fog=0.15, dust=0.10`
  - `m8_out/framing-0-fogB.png` (`828,641` B) — `fog=0.08, dust=0.05` (new default)

## Item 6 — Backend CPU headroom (`OMP_NUM_THREADS` / `MKL_NUM_THREADS`, `docker-compose.yml`) (2026-12-03)

- Added `OMP_NUM_THREADS: ${OMP_NUM_THREADS:-4}` and `MKL_NUM_THREADS: ${MKL_NUM_THREADS:-4}` to `backend` in `docker-compose.yml`.
- Measured 60 s live CPU and ClickHouse forecast latencies with AirSim + SITL + bridge + 3D console open (camera polling active):

| `OMP`/`MKL_NUM_THREADS` | 60 s Mean CPU | Forecasts | Median Latency | Max Latency | Notes |
| --- | --- | --- | --- | --- | --- |
| `8` (previous) | `88.7%` (peaks `100%`) | `0` in 60 s | n/a | n/a | Severe OpenMP contention delayed cold load >60 s |
| `4` | `100.0%` | `4` | `6,640.4 ms` | `7,577.7 ms` | `9` skipped forecasts due to >5 s latency |
| **`2` (selected)** | `99.1%` (dips `89%`) | `16` (cold) / `44` (warm) | **`1,931.5 ms`** (cold) / **`1,739.2 ms`** (warm) | `4,000.5 ms` (cold) | **Only setting with median < 2.0 s**; steady-state 0 skips |

- Set `OMP_NUM_THREADS=2` and `MKL_NUM_THREADS=2` in `.env` (keeping `${...:-4}` default in `docker-compose.yml`).

## Item 8 — Final Verification & Cleanup (2026-12-03)

- **Automated test suites:**
  - Bridge (`drone_bridge/tests/`): **20 passed, 0 failed** (`3.85 s`).
  - Backend (`backend/tests/`): **66 passed, 0 failed** (`5.45 s`).
  - Frontend Playwright (`frontend/e2e/`, `AGENT_MODE=stub`, 0 skipped): **27/27 passed** (`5.8 m`) and **27/27 passed** (`3.7 m`) (one interim run had a transient 30 s `/record` timeout, immediately followed by a clean 27/27 pass).
- **Live bridge run (`2.1.2`, 1×, `DRONE_MODE=bridge`, `AGENT_MODE=mistral`, `OMP/MKL_NUM_THREADS=2`, `run-20261203T223950-901e`, `prop-58d18ee333`):**
  - Context bar live: `scenario=2.1.2`, `speed=1` (both disabled while running), drift chip `"Simulated GPS drift starts at the recorded signal crossing (08:20:51 GPS)"`.
  - `alert_raised` (`22:44:03.170` UTC) → `proposed` (`22:44:17.133` UTC): **`13.963 s`**.
  - `approved` (`22:44:18.871` UTC) vs `disturbance_started` (`22:44:22.448` UTC): **`-3.577 s`** (approved **3.6 s before drift started**; `state="mode_observed"`, `final_mode="ALT_HOLD"`).
  - `max_separation_m = 2.529 m`, `max_true_displacement_m = 6.279 m`.
  - Screenshots saved: `m8_out/live-final-before.png`, `m8_out/live-final-pending.png`, `m8_out/live-final-approved.png`, `m8_out/onboard-final.png` (`485,926` B); summary in `m8_out/m8c-live-final-summary.json`.
- **Final state:** AirSim, WSL SITL, and `drone_bridge` stopped; sleep lease released; `AGENT_MODE=mistral`, `DRONE_MODE=fake`, `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`; no replay running; all **6/6** Docker services `running (healthy)`; `git status` clean.









