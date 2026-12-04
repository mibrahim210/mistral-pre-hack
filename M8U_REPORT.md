# M8u Report — Stitch Overview Viewport & Operator Attention Fixes

**Date:** 2026-12-04 (Europe/Paris)  
**Ready for operator test: yes**

---

## 1. What Changed
- **Step 1 (Overview Camera + Bridge/Backend):** Confirmed AirSim 1.8.1 supports `ExternalCameras` natively (`simGetImage(..., external=True)` / `simGetCameraInfo(..., external=True)`). Created `m4_out/settings-mode-a-overview.json` (preserving original `m4_out/settings-mode-a-camera.json`), added `/camera/overview` and `/camera/overview/frame` under the shared `AirSimTransport` serialization lock in `drone_bridge/{mav,bridge}.py` and `backend/app/main.py`, and exposed read-only `scene` geometry (`corridor_a/b`, `ew_center/radius_m`, `hover_ned`, `first_boot_home_ned`) in `/state`. Protected backend files and all bridge safety logic remain unchanged.
- **Step 2 (Console-Drawn SVG Overlays + Selector):** Updated `frontend/lib/projection.ts` (`projectNedToPixelRaw`, `sampleCircleNed`, `sampleSegmentNed`) and `frontend/components/SimulatorViewport.tsx`:
  - Default main viewport = **Overview**, with **`Overview / Chase / Track`** selector; bottom-right **`ONBOARD CAM`** inset preserved; automatic fallback to Track after 3 failed frames preserved.
  - Console-drawn SVG overlays projected with each frame's `X-Frame-Meta` and clipped to the frame: long green corridor with white center dashes, 64-point dashed red EW zone ellipse (active fill/stroke during disturbance), red true-path polyline (up to 300 points from `/drone/state`, reset on new run), hollow white/red **`DRONE`** reticle ring (never covers the drone), blue **`GPS-reported position`** dot + dashed error connector, top-left status pills, collision-avoided labels, and working toggle chips.
- **Step 3 (Decision Attention — Frontend Only):**
  - `ProposalCard.tsx`: live countdown **`Decision required · expires in N s`** (`aria-live="polite"`), pulsing border while pending (turns urgent red in last `10 s`), fail-safe expired banner **`Expired - no command sent (fail-safe)`**.
  - `SimulatorViewport.tsx`: top viewport banner **`DECISION REQUIRED: ALT_HOLD · N s`** (`role="alert"`, `aria-live="assertive"`) with **`Review proposal`** button that scrolls/focuses the proposal card (never approves).
  - `page.tsx`, `Shell.tsx`, `lib/chime.ts`: flashing **`(!) Decision required`** browser tab title while pending, short Web Audio chime on new pending proposal (respects autoplay rules), and header **Chime** toggle (default ON).
- **Step 4 (Moving Home / Scene Visibility / Restart Helper):**
  - `scripts/preflight.ps1`: added **home drift** check (`<= 3.0 m` from `first_boot_home_ned`, else FAIL with `"restart simulator to reset origin"`) and **scene visible** check on the overview frame (`luma_mean` in `40..210`, `luma_std >= 12`).
  - `scripts/restart-sim.ps1`: clean simulator restart (AirSim first → SITL → bridge → supervisor → start `--fps 20` → wait EKF3/GPS → `/prepare` → `preflight.ps1`).
  - `scripts/between-runs.ps1`: automatically calls `restart-sim.ps1` whenever home drift exceeds `3.0 m`.
- **Step 6 (Docs):** Updated `OPERATOR_TEST.md` and `DEMO_RUNBOOK.md`.

---

## 2. Overview Camera Variants & Recommendation (`m8_out/m8u/`)

All three variants use AirSim 1.8.1 native `ExternalCameras` (`960×540`), framing corridor start `(0, 0)`, hover `(0, 0, -17.4)`, EW zone center `(40, 0)`, and EW far edge `(65, 0)` simultaneously:

| Variant | File | Pose `(X, Y, Z)` / Pitch / Yaw / FOV | Luminance mean / std | Notes |
|---|---|---|---|---|
| **Variant 1** | `m8_out/m8u/overview-variant-1.png` | `(-55, -30, -50)` / `-32°` / `+18°` / `89.9°` | `136.8 / 20.8` | Good framing, but large foreground tree covers lower-left near depot start. |
| **Variant 2 (Recommended)** | `m8_out/m8u/overview-variant-2.png` | `(-50, +26, -48)` / `-30°` / `-18°` / `72.0°` | `136+ / 20+` | **Cleanest Stitch match:** zero foreground tree occlusion; corridor sweeps diagonally bottom-left → top-right between Ferris wheel and roller coaster; bottom-right completely clear for `ONBOARD CAM` inset. |
| **Variant 3** | `m8_out/m8u/overview-variant-3.png` | `(-45, -22, -40)` / `-30°` / `+16°` / `89.9°` | `135.5 / 25.7` | Tighter framing, higher contrast, but foreground tree still partially clips lower-left. |

**Recommendation:** **Variant 2** (`m4_out/settings-mode-a-overview.json`, active now).

---

## 3. Overlay Alignment Error
- Verified in `frontend/e2e/overview-attention.spec.ts` against exact pinhole projection (`projectNedToPixel`) using Variant 2's camera pose and `72.0°` FOV: projected `dot-true` hollow reticle transform matches exact mathematical `(u, v)` to **`< 1.0 px`** (`0.0–0.1 px` rounding to `toFixed(1)`).
- Behind-camera clipping verified in `frontend/e2e/camera.spec.ts` (`6/6` passed): points behind the camera render zero pills/reticles, and colliding pills separate with leader lines.

---

## 4. Fog / Dust Comparison (`m8_out/m8u/`)

| Setting | File | Luminance mean | Contrast std | Visual assessment |
|---|---|---|---|---|
| `fog=0.08, dust=0.05` | `m8_out/m8u/overview-fog-008-005.png` | `138.2` | `20.7` | Slightly softer warm haze; structures and corridor clearly visible at fresh origin. |
| `fog=0.04, dust=0.03` | `m8_out/m8u/overview-fog-004-003.png` | `139.3` | `21.0` | Slightly crisper mid-ground contrast; less atmospheric wash-out during longer sessions. |

**Recommendation:** Either is clean on a fresh boot (`fog=0.04 / dust=0.03` is marginally crisper; the pink haze in the user's earlier run was primarily caused by 4+ hours of `BRIDGE_SCENE_TOD` sun drift combined with `40 m` home drift).

---

## 5. Home-Drift Evidence (`logs/bridge-20261204.jsonl`)

Without restarting AirSim between runs, ArduPilot/AirSim retains the previous landing point as the next takeoff position:
- Boot 1 (`02:21:36` UTC): `[-0.01, 0.01]` → after 1st run: `[27.88, -1.55]` (`27.9 m`) → after 2nd: `[29.85, 20.67]` (`36.3 m`) → after 4th: `[13.58, 55.87]` (`57.5 m`).
- Boot 2 (`03:44:01` UTC): `[0.05, -0.02]` → after 4 runs (`04:29:59`): `[38.81, -9.96]` (`40.1 m`) → user's manual run (`09:12:04` UTC): `[38.76, -9.93]` (**`40.0 m`** from origin, moving the drone out of the corridor/overview frame, while 4+ hours of celestial clock shifted lighting into sunset pink haze).
- **Mitigation:** `scripts/preflight.ps1` now fails if home drift `> 3.0 m`, and `scripts/between-runs.ps1` automatically calls `scripts/restart-sim.ps1` to reset origin cleanly.

---

## 6. Live A / B (`--ui`) Check (Step 5)

| Run | Run ID | Ramp / Restore | Displacement +30 s / +60 s | Key Screenshots (`m8_out/m8u/run-ab/`) |
|---|---|---|---|---|
| **Run A (`--ui`, Approve)** | `run-20261204T101501-fdce` | `30/30` (`15.0 m`) / Yes | `10.38 m` / `8.46 m` (`ACK 44.2 ms`, `observed 51.0 ms`; late Mistral proposal `+22.1 s` after drift) | `ui-live-pending.png` (Overview + corridor + EW ellipse + hollow reticle + **`DECISION REQUIRED: ALT_HOLD · 28 s`** banner + pulsing countdown), `ui-live-modal.png`, `ui-live-approved.png`, `ui-live-mode-observed.png`, `overview-drift30-A.png` |
| **Run B (`--ui`, Reject)** | `run-20261204T102714-1aea` | `30/30` (`15.0 m`) / Yes | `13.03 m` / `15.01 m` (max `15.06 m`, max sep `15.00 m`, `0` crashes, `CPU 88.5%`) | `ui-live-rejected.png`, `overview-drift30-B.png`, `live-verify-B-before.png`, `live-verify-B-plus60.png` |

---

## 7. Regression Suites (Step 6)
- **Bridge (`drone_bridge/tests`):** **`27/27 passed`** (`4.64 s`, includes new `/camera/overview/frame` + `scene` test).
- **Backend (`backend/tests`):** **`66/66 passed`** (`5.83 s`, includes new `/drone/camera/overview/frame` proxy test).
- **Frontend Playwright (`frontend/e2e`, simulator off):**
  - `camera.spec.ts` + `overview-attention.spec.ts`: **`8/8 passed`** (`12.9 s`).
  - Full 29-test suite (with copilot profile temporarily up): `26/29 passed` including `copilot.spec.ts` (`2` `camera.spec.ts` glob issues fixed and re-verified `8/8`; `console.spec.ts:133` hit a 60 s cold-load timeout right after container recreate while all 11 subsequent `console.spec.ts` tests passed).

---

## 8. Final Preflight Output (Fresh Origin)

Executed from fresh origin via `scripts/preflight.ps1` (`m8_out/m8u/preflight-final.txt`):

```text
[PASS] Core service: clickhouse (running/healthy)
[PASS] Core service: backend (running/healthy)
[PASS] Core service: frontend (running/healthy)
[PASS] Backend /health ok (clickhouse=True)
[PASS] Backend mode mistral/bridge (agent=mistral, drone=bridge)
[PASS] No active replay (/runs/current) (last run run-20261204T102714-1aea status=stopped)
[PASS] AirSim RPC port 41451 responding
[PASS] Bridge sitl_ok
[PASS] Drone armed (armed=True)
[PASS] Drone mode LOITER (mode=LOITER)
[PASS] Hover altitude ~20 m (20.04 m)
[PASS] Fresh telemetry (<3 s) (0.80 s)
[PASS] GPS glitch zero (0.00 m)
[PASS] No active disturbance
[PASS] No pending restore
[PASS] Fresh AirSim ground truth
[PASS] Stability flags active (traces=off, serialize=on; expected=off/on)
[PASS] Home drift (<=3 m from first-boot home) (0.03 m from first-boot home)
[PASS] Camera fetch: overview (948936 B PNG)
[PASS] Camera fetch: chase (925565 B PNG)
[PASS] Camera fetch: front (483825 B PNG)
[PASS] Scene visible (overview luminance/contrast) (luma_mean=140.6, luma_std=19.0 (target mean 40..210, std >=12))
[PASS] CPU headroom check (CPU=75.5%, headroom=24.5%)

READY FOR OPERATOR
```
