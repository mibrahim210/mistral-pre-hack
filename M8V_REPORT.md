# M8v Report — Onboard HUD, Motion Readability, Colour Fix & Runtime Scene Dressing

**Ready for operator test: yes** (with `BRIDGE_SCENE_DRESSING=off`, `BRIDGE_SCENE_DEBRIS=off`, `NEXT_PUBLIC_SIM_GRADE=off` default; Parts 1, 2, 3, and 4d all active and verified).

---

## Parts Done / Dropped

| Part | Status | Summary |
|---|---|---|
| **Part 1 — Colour fix** | **KEPT** (`9972dbb`) | EW zone changed to magenta (`#C026D3` idle / `#D946EF` + light fill active) with a `#FFFFFF` contrast halo on both 3D Overview (`SimulatorViewport.tsx`) and 2D Tactical Map (`TacticalMapCard.tsx`), plus matching legend chips and pills. True path stays red (`#D92D20`), GPS-reported blue (`#2457C5`), DRONE reticle white/red. |
| **Part 2 — Onboard cam HUD** | **KEPT** (`1ca0815`) | High-contrast SVG HUD (`onboard-hud-svg`) over front camera PiP: center crosshair with dark halo, red `REC` dot + UTC frame timestamp, flight mode, `ALT` + `HDG`, `ERR` (m, red highlight `>= 3 m`), and `"EO-SIM · simulated"` label; readable at 80% browser zoom. |
| **Part 3 — Motion readability** | **KEPT** (`f500125`) | Double-buffered `300 ms` crossfade on overview/chase + onboard front; real-heading arrow on DRONE reticle (fed by SITL `heading_deg`); bounded linear interpolation (`interpolateNedLinear`, max `1000 ms`, clamped `[0, 1]`, no extrapolation); status label (`HOLDING · Checkpoint 2` / `GPS DRIFT ACTIVE (simulated)`). Front camera poll kept at **1 Hz** (baseline live CPU `85.3–91.4% > 85%`, per CPU gate). |
| **Part 4a–c — Runtime "ruin" scene dressing** | **IMPLEMENTED, DEFAULT `off`** (`d744fa1`) | Implemented `BRIDGE_SCENE_DRESSING=off\|ruin` and `BRIDGE_SCENE_DEBRIS=on\|off` (applied once in `/prepare` after `LOITER` under serialized AirSim lock; `/reset` removes spawns + weather; re-textured objects persist until AirSim restarts). Passed 60 s idle gates (`0/489` camera failures), **but dropped from active `.env` (`BRIDGE_SCENE_DRESSING=off`)** after Part 5 live run hit a SITL heartbeat lag (`4.11 s`) stopping the ramp at `14/30`. |
| **Part 4d — Frontend CSS display grade** | **KEPT (flag `NEXT_PUBLIC_SIM_GRADE=on\|off`, default `off`)** (`d744fa1`) | Zero-simulator-cost CSS filter (`saturate(0.65) contrast(1.15) hue-rotate(-6deg)`) + radial dark vignette on overview + onboard images only; SVG overlays remain 100% ungraded and pixel-aligned; caption adds `"· display graded"`. Also toggleable via `?grade=on\|off`. |

---

## Part 4 — Staged 60-Second Gate Measurements

Source: `m8_out/m8v/part4-gates.json` (each stage polled overview at 2 Hz + front at 1 Hz for 60 s on AirSim `t.MaxFPS 20`, `BRIDGE_SCENE_TRACES=off`, `BRIDGE_AIRSIM_SERIALIZE=on`).

| Stage | Description | Camera OK / Fail | Host CPU Mean | vs Baseline | Overview Luma Mean / Std | Scene Visible Gate (`40..210`, `std >= 12`) |
|---|---|---:|---:|---:|---:|---|
| **`off`** | Baseline AbandonedPark | 122 / **0** | 65.4% | 0.0 pts | 181.1 / 17.6 | **PASS** |
| **`a`** | Overcast dusk (`18:15`), Dust `0.20`, Fog `0.06` | 122 / **0** | 77.0%* | +11.6 pts* | 179.5 / 16.4 | **PASS** |
| **`ab`** | `a` + 11 visible overview objects re-textured (5 CC0 PNGs) | 122 / **0** | 73.5% | +8.1 pts | 180.8 / 16.3 | **PASS** |
| **`abc`** | `ab` + 14 seeded debris (`>= 15 m` from hover, outside `10 m` corridor, physics off) | 123 / **0** | **67.3%** | **+1.9 pts** | 180.8 / 16.3 | **PASS** |

\* Stage `a` included a single `96.3%` CPU sample right after `simSetTimeOfDay`/`simEnableWeather` switched lighting; steady samples settled to `62.5–78.9%` and stage `abc` ran at `67.3%` (`+1.9 pts` vs baseline).

### CC0 Texture Assets (`m8_out/scene_assets/`, git-ignored)
All 5 native `1024×1024` PNG textures sourced from Poly Haven under **CC0 1.0 Universal** (documented in `m8_out/scene_assets/SOURCES.md`):
- `rusted_metal.png` (`green_metal_rust`)
- `soot_metal.png` (`corrugated_iron`)
- `cracked_concrete.png` (`cracked_concrete`)
- `scorched_earth.png` (`burned_ground_01`)
- `charred_wood.png` (`dark_wooden_planks`)

---

## Part 5 — Live Check Result (`verify_live.cjs A --ui`)

- **Run ID:** `run-20261204T153149-ddc7` (fresh simulator boot, `heading=2.32°`, `BRIDGE_SCENE_DRESSING=ruin`, `BRIDGE_SCENE_DEBRIS=on`, `fps 20`).
- **Outcome:** `verify_live.cjs A --ui` exited `0` with **0 AirSim crashes**, `alert -> proposal = 10.35 s` (`early_draft=True, hedge_fired=True, winner=primary`), approved **`-2.344 s` before drift**, `ACK = 12.02 ms`, `ALT_HOLD` observed in **`14.18 ms`**, and `disturbance_restored` (`SIM_GPS1_GLTCH_X = 0.0`) confirmed.
- **Ramp gate failure (why `BRIDGE_SCENE_DRESSING` was set back to `off`):** At `2026-12-04T15:36:42.884Z` (step 14/30, `7.0 m`), the bridge logged `disturbance_error: fresh SITL identity required (vendor_id=0, product_id=0); heartbeat_age_s=4.109, version_age_s=4.608`, stopping the ramp at `14/30`. Per the Part 5 rule, **`BRIDGE_SCENE_DRESSING=off` and `BRIDGE_SCENE_DEBRIS=off` were restored in `.env`**.

### Backend Event-Loop Pause Finding (`> 5 s`)
- During `run-20261204T153149-ddc7` (`15:31:49–15:37:40 UTC`), `docker logs --timestamps forewarn-backend-1` showed **6 pauses `> 5 s`**:
  - `11.11 s` (`15:33:15 -> 15:33:26`), `9.75 s` (`15:33:53 -> 15:34:03`), `7.17 s` (`15:34:03 -> 15:34:10`), `6.61 s` (`15:34:17 -> 15:34:23`), **`16.26 s`** (`15:36:39 -> 15:36:56`), and `5.10 s` (`15:36:59 -> 15:37:05`).
- **Root cause:** `Timestral-123M` runs CPU-bound PyTorch inference (`OMP_NUM_THREADS=2`) every 5 s inside the `forewarn-backend-1` container (`cpus: 2.0`), saturating both allocated vCPUs and starving uvicorn's single asyncio event loop while Chromium polls `/drone/camera/overview/frame` (2 Hz), `/drone/camera/front` (1 Hz), and `/drone/state` (1 Hz) through `backend`. Per instructions, agent code was not modified.

---

## Screenshot Inventory (`m8_out/m8v/`, git-ignored)

All screenshots captured (unfiltered list — no selection made):
- **Part 1 colour contrast (live console at 80% zoom):** `m8_out/m8v/part1-colour-contrast.png`
- **Part 4 dressing stages (ungraded):**
  - `m8_out/m8v/overview-ruin-off.png`
  - `m8_out/m8v/overview-ruin-a.png`
  - `m8_out/m8v/overview-ruin-ab.png`
  - `m8_out/m8v/overview-ruin-abc.png`
  - `m8_out/m8v/onboard-ruin.png`
- **Part 4d display-graded variants:**
  - `m8_out/m8v/overview-ruin-off-graded.png`
  - `m8_out/m8v/overview-ruin-a-graded.png`
  - `m8_out/m8v/overview-ruin-ab-graded.png`
  - `m8_out/m8v/overview-ruin-abc-graded.png`
- **Part 5 live check (`run-20261204T153149-ddc7`):**
  - `m8_out/m8v/overview-holding.png`
  - `m8_out/m8v/overview-drift.png`
  - `m8_out/m8v/banner-countdown.png`
  - `m8_out/m8v/onboard-hud.png`

---

## Regression Suite Results

- **Bridge unit tests (`pytest drone_bridge/tests -q`):** **27/27 passed** (`4.68 s`)
- **Backend unit tests (`pytest -q`):** **74/74 passed**
- **Frontend Playwright stub tests (`m8v-hud-motion.spec.ts`, `overview-attention.spec.ts`, `camera.spec.ts`):** **12/12 passed** (`21.8 s`)
- **Protected files & invariants:** `backend/app/{store,executor,alerts,agent,engine,config}.py` untouched; bridge safety logic, identity freshness thresholds, parameter guard, and idempotency untouched; no secrets logged or committed.
