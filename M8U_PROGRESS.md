# M8u Progress — Stitch Overview Viewport & Operator Attention

Timebox: started 2026-12-04 10:32 Europe/Paris (deadline 13:02 Paris). Base commit: `5f38ef0`.
Hard rules: M8s winning config preserved (`BRIDGE_SCENE_TRACES=off`, `BRIDGE_AIRSIM_SERIALIZE=on`, `fps=20`, copilot stopped during sim, Docker CPU limits); protected backend files and bridge safety logic unchanged; no auto-approve; fictional naming only.

## Step log
- **Step 0 (Audit):** Inspected Stitch design (`frontend/design/mission_control_png.png`), `SimulatorViewport.tsx`, `ProposalCard.tsx`, `projection.ts`, `drone_bridge/{bridge,mav}.py`, `m4_out/settings-mode-a-camera.json`.
- **Step 1 (Overview Camera + Bridge/Backend Routes):** Confirmed AirSim 1.8.1 supports `ExternalCameras` natively (`simGetImage(..., external=True)` / `simGetCameraInfo(..., external=True)`). Created `m4_out/settings-mode-a-overview.json` (preserving original `settings-mode-a-camera.json`), captured 3 overview variants (`m8_out/m8u/overview-variant-{1,2,3}.png`, recommending Variant 2: `X=-50, Y=26, Z=-48, Pitch=-30, Yaw=-18, FOV=72`), added `/camera/overview` + `/camera/overview/frame` and read-only `scene` geometry (`corridor_a/b`, `ew_center/radius_m`, `first_boot_home_ned`) in `drone_bridge/{mav,bridge}.py` and `backend/app/main.py`. Bridge tests: **27/27 passed**.
