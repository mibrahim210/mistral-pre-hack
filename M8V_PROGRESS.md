# M8v Progress — Onboard HUD, Motion Readability, Colour Fix & Runtime Ruin Dressing

Timebox: 2 h (started 2026-12-04 16:10 Europe/Paris, deadline 18:10 Paris). Base commit: `5ccec50`.

## Part 1 — Colour Fix (IN PROGRESS)
- Updated `SimulatorViewport.tsx`: EW zone dashed ellipse uses magenta `#C026D3` (brighter `#D946EF` + `rgba(217,70,239,0.20)` fill when active) over a thin white contrast halo (`#FFFFFF`, opacity `0.85`), magenta `"EW zone"` pill, and magenta legend chip; true path stays red `#D92D20`, GPS-reported stays blue `#2457C5`, DRONE reticle white/red.
- Updated `TacticalMapCard.tsx`: EW circle uses matching magenta `#C026D3` with white halo, `#FAE8FF` fill, `#A21CAF` label, and magenta EW zone legend chip.
