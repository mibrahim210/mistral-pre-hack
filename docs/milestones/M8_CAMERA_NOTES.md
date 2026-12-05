# M8b — Live AirSim Camera View & Pinned Labels

This document summarizes the live AirSim 3D camera integration, `X-Frame-Meta` projection pipeline, scene composition, framing selection, resource measurements, live Run A/B verification, and rollback instructions.

## 1. AirSim Camera Settings

- Active camera profile: [`m4_out/settings-mode-a-camera.json`](../../m4_out/settings-mode-a-camera.json) (copied to `C:\Users\mdibr\Documents\AirSim\settings.json` for simulator runs).
- Original pre-M8b backup: `C:\Users\mdibr\Documents\AirSim\settings.json.m8-backup-20261203-213928`.
- Baseline Mode A settings untouched: [`m4_out/settings-mode-a.json`](../../m4_out/settings-mode-a.json).
- WSL `Ubuntu-22.04` NAT IPs (unchanged): `LocalHostIp=172.17.240.1`, `UdpIp=172.17.244.191`, `UdpPort=9003`, `ControlPort=9002`.

| Camera | AirSim Key | Resolution | FOV | Pose (`X, Y, Z, Pitch, Roll, Yaw`) | Purpose |
| --- | --- | --- | --- | --- | --- |
| Chase | `"chase"` | `960 × 540` | `90°` (`89.904°` reported) | `-12.0, 0.0, -5.0, -20.0°, 0.0°, 0.0°` | Main 3D viewport |
| Onboard | `"0"` | `640 × 360` | default | `0.25, 0.0, 0.0, 0.0°, 0.0°, 0.0°` | `ONBOARD CAM` / `EO-SIM` inset |

> Note: AirSim 1.8.1 requires explicit `X, Y, Z, Pitch, Roll, Yaw` on every camera under `Vehicles.Drone1.Cameras` (including `"0"`), otherwise `SpawnActor` initializes the camera transform to `NaN` and fails.

## 2. Endpoints & `X-Frame-Meta` Schema

### Bridge (`drone_bridge/bridge.py`, `drone_bridge/mav.py`)
All new endpoints are additive, read-only, and require `X-Bridge-Token`:

- `GET /camera/{name}` — returns PNG (`image/png`, `Cache-Control: no-store`). Allowlist: `chase`, `front` (mapped to AirSim `"chase"` and `"0"`). Returns `404` on unknown name, `503` when AirSim is unreachable.
- `GET /camera/{name}/frame` — returns PNG plus compact JSON header `X-Frame-Meta` (< 2 KB, exposed via `Access-Control-Expose-Headers: X-Frame-Meta`).
- Uses a dedicated `AirSimCamera` RPC client and lock, separate from `AirSimTruth`, with a 4 fps per-camera cache (`min_interval_s = 0.25`). PNG `width` and `height` are read from the PNG `IHDR` chunk.

### Backend Proxy (`backend/app/main.py`)
- `GET /drone/camera/{name}` and `GET /drone/camera/{name}/frame` — proxies to `drone-bridge` with `X-Bridge-Token` and a 2 s timeout, forwarding `image/png`, `Cache-Control: no-store`, and `X-Frame-Meta` (`Access-Control-Expose-Headers: X-Frame-Meta`).
- Returns `404 {"detail": "no simulator in fake mode"}` when `DRONE_MODE=fake`, and `503` (never echoing tokens) when the bridge is unreachable.

### `X-Frame-Meta` JSON Schema (example from `m8_out/framing-0.json`, 782 bytes)
```json
{
  "ts": 1796333542.921,
  "width": 960,
  "height": 540,
  "fov_deg": 89.904,
  "camera": {
    "position": [-12.1348, 0.1278, -22.1695],
    "orientation": [0.987055, -0.000254, -0.160267, -0.006053]
  },
  "points": {
    "true": [-0.0048, -0.0249, -17.4968],
    "reported": [0.0111, 0.0091, -17.4551],
    "ew_center": [39.9903, 0.0023, 2.5769],
    "ew_radius_m": 25.0,
    "corridor_a": [-0.0097, 0.0023, -16.9305],
    "corridor_b": [149.9903, 0.0023, -16.9305]
  },
  "separation_m": 0.025,
  "relative_alt_m": 20.019,
  "disturbance_active": true
}
```
Coordinates are in AirSim world NED (`[N, E, D]` meters); `camera.orientation` is a unit quaternion `[w, x, y, z]` mapping camera frame (`+X` forward, `+Y` right, `+Z` down) to world NED.

## 3. Scene Composition & Framing Choice

Cosmetic scene settings (configurable via `.env` / `BRIDGE_SCENE_*`, reset cleanly on `/reset`):

| Variable | Value | Effect |
| --- | --- | --- |
| `BRIDGE_SCENE_YAW_DEG` | `0` | `MAV_CMD_CONDITION_YAW` in `GUIDED` before `LOITER` |
| `BRIDGE_SCENE_TOD` | `on` | AirSim `simSetTimeOfDay(True, "2025-09-17 16:45:00")` (low warm sun) |
| `BRIDGE_SCENE_FOG` | `0.15` | AirSim weather fog (`0.15`) |
| `BRIDGE_SCENE_DUST` | `0.10` | AirSim weather dust (`0.10`) |

Persistent 3D debug markers drawn by `AirSimTruth`:
- **Corridor:** 150 m green line ahead of the drone along the scene heading (drawn on `/prepare`).
- **EW zone ring:** 48-segment, 25 m radius red ground ring centered 40 m ahead (drawn on `/disturbance/start`, cleared on `/disturbance/stop`).

### Framing Candidates
All three candidates were captured via live AirSim + SITL + bridge with corridor + EW ring active (`glitch_m = 0.0` confirmed restored after each):

| Candidate | File | Size | Notes |
| --- | --- | --- | --- |
| **`0°` (Selected)** | `m8_out/framing-0.png` | 817,082 B | Drone centered, green corridor ahead, red EW ring visible on ground, ruined Ferris wheel and park structures clearly framed. Saved as `BRIDGE_SCENE_YAW_DEG=0` in `.env`. |
| `120°` | `m8_out/framing-120.png` | 613,078 B | Roller coaster in background heavily washed out by fog. |
| `240°` | `m8_out/framing-240.png` | 706,608 B | Ferris wheel clipped on right edge. |

## 4. Projection & Label Pixel Accuracy

`frontend/lib/projection.ts` transforms each NED point `p` into camera space by rotating `(p - camera.position)` with the inverse (conjugate) unit quaternion `(w, -x, -y, -z)`, then applies pinhole projection (`fx = (width / 2) / tan(fov / 2)`, `u = cx + fx * (y_c / x_c)`, `v = cy + fx * (z_c / x_c)`).

- Across all 3 framing captures (`960 × 540`), projected `points.true` landed at `(480.0, 292.0)`, `(480.2, 291.9)`, and `(479.8, 292.0)` — within **≤ 2 px** of the drone body center (well below the 15 px threshold, with zero empirical fudge offsets).
- Visually verified on live screenshots (`m8_out/live-drafting.png`, `m8_out/live-drift.png`, `m8_out/live-rejected-drift.png`): the red `true path` dot sits on the drone, the blue `GPS-reported position` dot tracks the blue AirSim trace, the dashed `GPS error N.N m` connector matches the KPI tile and tactical map, `EW zone` hovers above the red ring, and `corridor` sits on the green corridor line.

## 5. Frame Rate & Resource Usage

- **AirSim render cap:** `t.MaxFPS 30` (`-windowed -ExecCmds="t.MaxFPS 30,r.SetRes 960x900w"`).
- **Capture & polling rates:** Bridge cache caps AirSim `simGetImage` at `4 fps` (`250 ms`); `SimulatorViewport` polls `/drone/camera/chase/frame` every `500 ms` (`2 fps`) and `/drone/camera/front` every `1000 ms` (`1 fps`) using off-screen `Image` preloading (zero flicker). Step 1 single-frame capture times: `95.8 ms` (chase `960×540`) and `144.1 ms` (front `640×360`).
- **90 s live resource measurement** (`m4_resources.ps1` during Live Run A with 3D console open and camera polling active; saved to `m8_out/step5-resources.json`, 10 samples `22:37:45`–`22:38:56` +01:00):
  - **System CPU:** `93%–100%` (mean `98.8%` with AirSim + WSL SITL + Chromium + Docker running simultaneously)
  - **GPU utilization:** `18%–39%` (mean `29.6%`)
  - **GPU VRAM:** `1,198–1,199 MiB / 8,192 MiB` (~14.6%)
  - **Unreal Engine (`AbandonedPark`) working set:** `263.7–390.4 MB` (`~1.06` CPU cores)

## 6. Live Run A vs Run B Comparison (`2.1.2`, 1×, `DRONE_MODE=bridge`, `AGENT_MODE=mistral`)

Both runs started at `data_start = 08:16:20` GPS (`drift_start = 08:20:51` GPS, recorded forecast lead `21.0 s`). Summary saved to `m8_out/step5-live-summary.json`.

| Metric | Run A — Approve `ALT_HOLD` | Run B — Reject (stays `LOITER`) |
| --- | --- | --- |
| Run ID | `run-20261203T213720-6aa4` | `run-20261203T214335-578d` |
| Proposal ID | `prop-6efd6cfce3` | `prop-6a6d6c57b9` |
| `alert_raised` (UTC) | `21:41:33.668` | `21:47:47.438` |
| `proposed` (UTC) | `21:41:58.133` (`+24.5 s` after alert) | `21:47:58.409` (`+11.0 s` after alert) |
| Human action (UTC) | Approved `21:41:59.130` (`+5.4 s` after drift) | Rejected `21:47:58.810` (`-8.7 s` before drift) |
| `disturbance_started` (UTC) | `21:41:53.761` | `21:48:07.525` |
| MAVLink `ack_ms` / `observed_ms` | `13.4 ms` / `20.3 ms` | n/a (rejected) |
| Final mode | `ALT_HOLD` | `LOITER` |
| `max_separation_m` | `14.832 m` | `14.129 m` |
| `max_true_displacement_m` | **`7.424 m`** | **`13.811 m`** |

Even when Mistral Large 4 took `24.5 s` in Run A (approval landing `5.4 s` after drift onset), switching to `ALT_HOLD` cut true horizontal displacement nearly in half (`7.424 m` vs `13.811 m` in `LOITER`). In Run B, Large 4 responded in `11.0 s`, `9.1 s` before drift onset.

Live screenshots saved in `m8_out/`:
- `m8_out/live-before.png` — idle / pre-alert 3D view with corridor, `true = GPS`, and `ONBOARD CAM`
- `m8_out/live-drafting.png` — alert raised, Mistral Large 4 drafting proposal
- `m8_out/live-pending.png` — pending `ALT_HOLD` proposal card alongside live 3D view
- `m8_out/live-approved.png` — `ALT_HOLD` approved and mode observed
- `m8_out/live-drift.png` — GPS drift under `ALT_HOLD` (`GPS error 14.7 m`, red EW ring, dashed connector)
- `m8_out/live-rejected-drift.png` — GPS drift after rejecting proposal (`LOITER`, drone drifting with spoofed GPS)

## 7. Automated Test Counts

- **Bridge (`drone_bridge/tests/`):** **19 passed, 0 failed** (`1.46 s`) — 16 existing + 3 new (`test_camera_scene.py`).
- **Backend (`backend/tests/`):** **63 passed, 0 failed** (`3.10 s`) — 60 existing + 3 new (`test_camera_proxy.py`).
- **Frontend Playwright (`frontend/e2e/`, `AGENT_MODE=stub`, all specs including `camera.spec.ts`):**
  - **Run 1:** **24 passed, 0 failed, 0 skipped** (`4.6 m`).
  - **Run 2:** **24 passed, 0 failed, 0 skipped** (`3.6 m`).

## 8. Known Limits

- **Large 4 latency variance:** `mistral-large-4-0` (`reasoning_effort="low"`) typically responds in `11–17 s` (before the `21 s` recorded lead on `2.1.2`), but occasional calls take `~24 s` (as in Run A), placing approval a few seconds after drift onset.
- **Label pill proximity:** When the blue GPS-reported dot drifts near the EW zone center, the `EW zone` and `GPS-reported position` pills can slightly touch in `live-drift.png`.
- **Onboard camera prop edges:** At `X = 0.25 m`, the `"0"` onboard camera (`640×360`) shows the front propeller tips at the upper corners.
- **LibreChat container healthcheck on Windows Docker:** `forewarn-librechat-1` reports `unhealthy` from its image healthcheck (`unable to find user node: no matching entries in passwd file`), while HTTP `http://localhost:3080` serves `200 OK` normally.

## 9. How to Switch Off / Roll Back

1. **Disable 3D camera in the frontend (keep Track view only):**
   Set `NEXT_PUBLIC_SIM_CAMERA=off` in `.env` and rebuild the frontend:
   ```powershell
   docker compose build --build-arg NEXT_PUBLIC_SIM_CAMERA=off frontend
   docker compose up -d frontend
   ```
   (In `DRONE_MODE=fake`, the console already stays in Track view automatically.)
2. **Restore pre-M8b AirSim settings:**
   ```powershell
   Copy-Item m4_out\settings-mode-a.json "$env:USERPROFILE\Documents\AirSim\settings.json" -Force
   ```
   (Or restore from `C:\Users\mdibr\Documents\AirSim\settings.json.m8-backup-20261203-213928`.)
