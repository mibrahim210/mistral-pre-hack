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
