# M8v Progress — Onboard HUD, Motion Readability, Colour Fix & Runtime Ruin Dressing

Timebox: 2 h (started 2026-12-04 16:10 Europe/Paris, deadline 18:10 Paris). Base commit: `5ccec50`.

## Part 1 — Colour Fix (DONE — commit `9972dbb`)
- Updated `SimulatorViewport.tsx`: EW zone dashed ellipse uses magenta `#C026D3` (brighter `#D946EF` + `rgba(217,70,239,0.20)` fill when active) over a thin white contrast halo (`#FFFFFF`, opacity `0.85`), magenta `"EW zone"` pill, and magenta legend chip; true path stays red `#D92D20`, GPS-reported stays blue `#2457C5`, DRONE reticle white/red.
- Updated `TacticalMapCard.tsx`: EW circle uses matching magenta `#C026D3` with white halo, `#FAE8FF` fill, `#A21CAF` label, and magenta EW zone legend chip.

## Part 2 — Onboard Cam HUD (DONE — commit `1ca0815`)
- Added optional `heading_deg` to `DroneState` and `FrameMeta` in `frontend/lib/types.ts`.
- Added high-contrast SVG HUD (`data-testid="onboard-hud-svg"`) over the front camera inset in `SimulatorViewport.tsx`: center crosshair with dark outline halo, `REC` dot + UTC frame timestamp (`HH:MM:SSZ`), flight mode, `ALT` + `HDG`, `ERR` (m, red highlight when >= 3 m), and `"EO-SIM · simulated"` label, sized (`w-56 sm:w-64`, `11px` bold monospace on dark pills) for readability at 80% browser zoom.

## Part 3 — Motion Readability (DONE)
- Added 300 ms double-buffered frame crossfade for both overview/chase (`sim-chase-prev-img` + `sim-chase-img`) and onboard front (`sim-front-prev-img` + `sim-front-img`) with proper `URL.revokeObjectURL` cleanup.
- Front camera poll kept at **1 Hz** (baseline host CPU on live stack measured `85.3%–91.4% > 85%`, per CPU gate rule).
- Added real-heading arrow (`data-testid="drone-heading-arrow"`) projected from NED heading onto the DRONE reticle, and status label (`data-testid="drone-status-label"`): `"HOLDING · Checkpoint 2"` when no disturbance / `"GPS DRIFT ACTIVE (simulated)"` when active.
- Added bounded linear interpolation helper `interpolateNedLinear` in `frontend/lib/projection.ts` (max 1000 ms, strictly clamped `[0, 1]`, no extrapolation) driving the DRONE reticle and red path head between 1 Hz `/drone/state` samples.
- Added Playwright stub tests in `frontend/e2e/m8v-hud-motion.spec.ts` covering Parts 1–3.

## Part 4 — "War-Damaged" Runtime Scene Dressing & Display Grade (DONE)
- Discovery (`m8_out/m8v/scene-assets.json`, `scene-objects.json`, `visible-overview-objects.json`): `91` assets, `216` scene objects (`199` visible in overview); both `simSetObjectMaterialFromTexture` and `simSpawnObject` verified supported in AbandonedPark 1.8.1.
- Downloaded 5 native `1024×1024` CC0 PNG textures from Poly Haven into git-ignored `m8_out/scene_assets/` with `SOURCES.md`: `rusted_metal.png` (`green_metal_rust`), `soot_metal.png` (`corrugated_iron`), `cracked_concrete.png` (`cracked_concrete`), `scorched_earth.png` (`burned_ground_01`), `charred_wood.png` (`dark_wooden_planks`).
- Implemented `BRIDGE_SCENE_DRESSING=off|ruin` (default `off`) and `BRIDGE_SCENE_DEBRIS=on|off` (default `off`) in `drone_bridge/bridge.py` + `drone_bridge/mav.py` (applied ONCE in `/prepare` after `LOITER` under serialized AirSim lock; `/reset` removes spawned debris and weather; textures persist until AirSim restarts). Also exposed read-only `heading_deg` in `/state` and `FrameMeta`.
- Implemented Part 4d optional CSS display grade (`NEXT_PUBLIC_SIM_GRADE=on|off`, default `off`, caption adds `"· display graded"`, SVG overlays ungraded) in `SimulatorViewport.tsx`, `docker-compose.yml`, and `frontend/Dockerfile`.
- Staged 60 s gates (`m8_out/m8v/part4-gates.json`, **0/489 camera failures**, all `scene_visible_pass=true`):
  - `off`: CPU `65.4%`, luma `181.1 / std 17.6`
  - `a` (overcast dusk `18:15`, Dust `0.20`, Fog `0.06`): CPU `77.0%` (initial ToD spike), luma `179.5 / std 16.4`
  - `ab` (+11 re-textured visible objects): CPU `73.5%`, luma `180.8 / std 16.3`
  - `abc` (+14 seeded debris `>=15 m` from hover, outside `10 m` corridor, physics off): CPU `67.3%` (`+1.9 pts` vs baseline), luma `180.8 / std 16.3`
- Captured all screenshots: `overview-ruin-{off,a,ab,abc}.png`, `overview-ruin-{off,a,ab,abc}-graded.png`, `onboard-ruin.png`, and `part1-colour-contrast.png`.
- Regression: `27/27` bridge tests passed, `12/12` Playwright tests passed (`21.8 s`).

## Part 5 — Live Check (`verify_live.cjs A --ui` with `ruin + debris`) (DONE)
- Fresh simulator restart (`heading=2.32°`, `traces=off, serialize=on, dressing=ruin, debris=on`), ran `verify_live.cjs A --ui` -> `run-20261204T153149-ddc7` (`exit 0`, 0 AirSim crashes).
- Timing: `alert->proposal = 10.35 s` (`early_draft=True, hedge_fired=True, winner=primary`), approved **`-2.344 s` before drift**, `ACK 12.02 ms` / `ALT_HOLD` observed `14.18 ms`, `restore=True`.
- **Gate failure on `ruin + debris`:** Bridge ramp stopped at `14/30` (`7.0 m`) at `15:36:42 UTC` due to `disturbance_error: fresh SITL identity required (heartbeat_age_s=4.11 s)`. Per Part 5 rule, set `BRIDGE_SCENE_DRESSING=off` and `BRIDGE_SCENE_DEBRIS=off` in `.env` and reported honestly.
- **Backend event-loop pause check:** Detected 6 pauses `> 5 s` (`5.10–16.26 s`, max `16.26 s` at `15:36:39–15:36:56 UTC`), caused by Timestral 2-thread CPU inference saturating the 2-vCPU `backend` container while Chromium polled cameras through `backend`.
- Saved named screenshots: `overview-holding.png`, `overview-drift.png`, `banner-countdown.png`, `onboard-hud.png`.

## Part 6 — Preflight, Docs, Regressions, Report, Fresh READY State (DONE)
- Added M8v visual flags line (`dressing`, `debris`, `display_grade`, `onboard_hud`) to `scripts/preflight.ps1`.
- Updated `OPERATOR_TEST.md`, `DEMO_RUNBOOK.md`, and wrote `M8V_REPORT.md`.
- Reverted `.env` to `BRIDGE_SCENE_DRESSING=off`, `BRIDGE_SCENE_DEBRIS=off`, `NEXT_PUBLIC_SIM_GRADE=off`.
