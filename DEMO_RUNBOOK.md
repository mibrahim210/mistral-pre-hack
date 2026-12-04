# M8 demo recording runbook

**M8f Demo-Freeze Config: LOCKED & VERIFIED.** Locked configuration (`BRIDGE_SCENE_TRACES=off`, `BRIDGE_AIRSIM_SERIALIZE=on`, `BRIDGE_SCENE_FOG=0.02`, `BRIDGE_SCENE_DUST=0.02`, `BRIDGE_SCENE_TOD=off`, `BRIDGE_SCENE_DRESSING=off`, `BRIDGE_SCENE_DEBRIS=off`, `NEXT_PUBLIC_SIM_GRADE=off`, AirSim `t.MaxFPS 20`, Docker CPU limits `backend: 3.0` / `clickhouse: 1.0`, copilot profile stopped during live simulator runs, `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, M8L `AGENT_MAX_TOKENS=2500`, `AGENT_HEDGE=on`, `HEDGE_AFTER_S=7.0`, `AGENT_EARLY_DRAFT=on`) is frozen at tag `demo-freeze`. See `M8F_REPORT.md`, `SLIDE_NUMBERS.md`, and `OPERATOR_TEST.md`.

## Locked demo config

Run PowerShell from `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack`. Preserve `.env`, `logs/bridge-state.db`, and all Docker volumes. Never use `docker compose down -v`, delete databases, display `.env`, or put credentials into command arguments, screenshots, traces, or recording overlays.

Locked non-secret `.env` values (plus Docker `backend: cpus 3.0`, `clickhouse: cpus 1.0`, AirSim `t.MaxFPS 20`, overview camera profile `m4_out/settings-mode-a-overview.json`, copilot profile stopped during sim):

```dotenv
DRONE_MODE=bridge
AGENT_MODE=mistral
MISTRAL_MODEL=mistral-large-4-0
AGENT_MAX_TOKENS=2500
AGENT_HEDGE=on
HEDGE_AFTER_S=7.0
AGENT_EARLY_DRAFT=on
DRONE_BRIDGE_URL=http://host.docker.internal:8700
OMP_NUM_THREADS=2
MKL_NUM_THREADS=2
BRIDGE_SCENE_YAW_DEG=0
BRIDGE_SCENE_FOG=0.02
BRIDGE_SCENE_DUST=0.02
BRIDGE_SCENE_TOD=off
BRIDGE_SCENE_TRACES=off
BRIDGE_AIRSIM_SERIALIZE=on
BRIDGE_SCENE_DRESSING=off
BRIDGE_SCENE_DEBRIS=off
NEXT_PUBLIC_SIM_CAMERA=on
NEXT_PUBLIC_SIM_GRADE=off
NEXT_PUBLIC_API_URL=http://localhost:8000
FORECAST_CONTEXT_S=600
FORECAST_HORIZON_S=60
FORECAST_STEP_S=5
REVIEW_THRESHOLD_DBHZ=22.0
PROPOSAL_TTL_S=30
```

The host bridge defaults to `127.0.0.1:8700`. Keep the existing working host binding; do not add firewall permissions or relax authentication. Configured secrets must exist under these names: `BRIDGE_TOKEN`, `OPERATOR_TOKEN`, `MISTRAL_API_KEY`, `CLICKHOUSE_PASSWORD`, LibreChat/Meilisearch credentials, and optional Langfuse keys. Keep their existing values private. Never copy a token into this document.

Change only the two runtime mode lines without printing the file:

```powershell
@'
from pathlib import Path
import re
p=Path('.env'); text=p.read_text(encoding='utf-8-sig')
for key,value in {'DRONE_MODE':'bridge','AGENT_MODE':'mistral'}.items():
    text=re.sub(r'(?m)^'+key+r'=.*$',key+'='+value,text)
p.write_text(text,encoding='utf-8')
'@ | python -
```

## Start order

1. Start only the **three core services** during live simulator runs (keep the copilot profile stopped to preserve CPU headroom; record the copilot / Langfuse / backtest segment separately with the simulator off — see "Copilot / Langfuse / Backtest segment" below):

   ```powershell
   docker compose stop librechat meilisearch mongodb
   docker compose up -d clickhouse backend frontend
   docker compose ps
   Invoke-RestMethod http://localhost:8000/health |
       Select-Object ok,clickhouse,agent_mode,drone_mode,operator_token_configured
   ```

   Backend must report `mistral` / `bridge`. Recreate it after mode changes with `docker compose up -d --no-deps backend`. Rebuild frontend only if its camera build flag changed.

2. Check simulation network addresses with `wsl -d Ubuntu-22.04 -- ip route show default` and `wsl -d Ubuntu-22.04 -- hostname -I`. This verification found Windows gateway `172.17.240.1` and WSL `172.17.244.191`. They must match the camera settings' `LocalHostIp`/`UdpIp`; NAT addresses can change after WSL restarts. Use the existing camera profile:

   ```powershell
   Copy-Item -LiteralPath m4_out/settings-mode-a-overview.json `
       -Destination "$env:USERPROFILE/Documents/AirSim/settings.json"
   ```

   Preserve the existing settings backup (`settings-mode-a-camera.json` remains untouched). The M8u overview profile adds the fixed world-space `ExternalCameras.overview` (`X=-50, Y=26, Z=-48, Pitch=-30, Yaw=-18, FOV=72`) alongside chase 960×540 / 90° and front 640×360 / pitch -35°. Use `.\scripts\restart-sim.ps1` between runs whenever home drift exceeds 3 m (also called automatically by `.\scripts\between-runs.ps1`).

3. In a separate PowerShell terminal, start the simulator supervisor:

   ```powershell
   .\.venv-airsim\Scripts\python.exe m8_out/verify_simulator.py --fps 20
   ```

   Keep that process alive throughout simulation: it owns the process-scoped sleep-prevention lease. It starts AirSim first (`t.MaxFPS 20`), waits for TCP 41451, launches SITL in Ubuntu-22.04, then starts the authenticated bridge and waits for fresh verified identity/truth. It writes its process/lease state into ignored `m8_out` artifacts. Do not start a second bridge or `sitl_check.py`; they compete for MAVLink UDP 14550.

   The actual simulator commands used by the supervisor are:

   ```text
   C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark.exe -windowed -ResX=960 -ResY=900 "-ExecCmds=t.MaxFPS 20,r.SetRes 960x900w"
   wsl -d Ubuntu-22.04 -u ardu -- bash "/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh"
   .venv-airsim\Scripts\python.exe -m drone_bridge.bridge
   ```

4. In the control terminal, load the bridge credential into a variable without displaying it, then prepare:

   ```powershell
   $demoTokenLine = Get-Content -LiteralPath .env |
       Where-Object { $_ -match '^BRIDGE_TOKEN=' } | Select-Object -Last 1
   $demoTokenValue = $demoTokenLine.Substring($demoTokenLine.IndexOf('=')+1).Trim().Trim('"',"'")
   $demoBridgeHeaders = @{ 'X-Bridge-Token' = $demoTokenValue }
   Invoke-RestMethod http://127.0.0.1:8700/prepare -Method Post `
       -Headers $demoBridgeHeaders -ContentType application/json -Body '{}' -TimeoutSec 90
   ```

   Expect normal GUIDED → arm → 20 m takeoff → scene yaw → observed LOITER. Check `/state` with the same headers: `sitl_ok=true`, armed, fresh telemetry, roughly 20 m relative altitude, zero glitch and no active disturbance. If there is a pending restore or stale offset after a crash, call `/reset` first and wait for good estimates before preparing. Never force-arm or change arming/identity checks.

## Browser and recording

Open `http://localhost:3000/system`; sign in with the configured operator name/token before recording. Confirm the operator name appears in the header and the **Chime** toggle is ON. Return to Mission Control, verify the viewport defaults to **Overview** (`Overview / Chase / Track` selector) with SVG corridor (green), EW zone (magenta with white halo), red true-path, blue GPS-reported, and DRONE reticle + heading arrow + status label overlays, plus the bottom-right `ONBOARD CAM` (`EO-SIM · simulated`) SVG HUD. Set browser zoom to **80%**, press **F11**, and keep one console tab open. Optional CSS display grade (`NEXT_PUBLIC_SIM_GRADE=on` or `?grade=on`) adds `"· display graded"` to the caption at zero simulator cost while keeping overlays ungraded. Note: if `BRIDGE_SCENE_DRESSING=ruin` is opted in manually, `/reset` clears weather and spawned debris, while re-textured objects remain until AirSim restarts. Never record the token-entry screen. Verify the camera is live, the front inset renders, and the connection indicator says Live. Do not treat a frozen last frame or Track fallback as a healthy camera.

Use OBS with a dedicated scene/profile (`M8Verify`): capture the console window, output 1920×1080 at 30 FPS, H.264 NVENC (`RecEncoder=nvenc` -> `obs_nvenc_h264_tex` on RTX 3070 Laptop GPU, NVENC 13.0), single-pass, look-ahead off, MKV/MP4 recording. Launch OBS with `--disable-shutdown-check` (and clear any stale `%APPDATA%\obs-studio\.sentinel\*` file) so Safe Mode dialogs do not block startup. Verified 60.14 s 1080p30 NVENC recording with the live simulator running: `2.83 MB` (`hybrid_mp4`), `29.1 FPS` mean, **`1.77%` mean (`4.80%` max) OBS CPU usage**, `31/1615` (`1.92%`) skipped encode frames. Disable unused capture/browser sources and preview if headroom is tight.

With the locked settings (`t.MaxFPS 20`, `BRIDGE_SCENE_TRACES=off`, `BRIDGE_AIRSIM_SERIALIZE=on`, `OMP/MKL=2`, copilot profile stopped, Docker CPU limits `backend: 3.0` / `clickhouse: 1.0`), keep only one console tab open; the displayed camera updates at about 2 FPS independently of OBS's 30 FPS output. Do not use longer safety deadlines to conceal stale telemetry.

## What to click and when

1. Choose scenario **2.1.2**, speed **1×**, and check **Start from data start (full forecast context)**. Start replay. Confirm the running context says 2.1.2, 1× and drift 08:20:51 GPS; the disabled selects should show that same run.
2. Show the early baseline and explain that receiver telemetry is real recorded data while the drone, GPS glitch and scene are simulated. The data start is 08:16:20 GPS; baseline completes at 08:17:19, warning is nominally near 08:20:30, and drift is scheduled for 08:20:51. Allow about 4½ minutes from start to drift, with extra wall-time variance under load.
3. For **Run A**, approve as soon as the pending proposal appears: click Approve, verify the modal's proposal ID/action and active alert, then Confirm. Show ACK and observed mode separately. Approval alone is not proof of mode change. Keep recording until at least 60 s after accepted disturbance start. With M8L enabled (`AGENT_MAX_TOKENS=2500`, `AGENT_HEDGE=on`, `HEDGE_AFTER_S=7.0`, `AGENT_EARLY_DRAFT=on`), post-M8L ClickHouse verified `alert -> proposal` latency (`n=12` runs) dropped from baseline `17.74 s` median (`49.75 s` max) to **`12.55 s` median (`4.52 s` min, `25.07 s` p90, `41.55 s` max)**, with **7/12 decisions before drift**. Note (M8g): in `ALT_HOLD`, GPS is removed from position control, but EKF3 still fuses GPS into attitude estimation, so the 30 s `+N` glitch ramp causes temporary Northward drift until the operator takes manual control (or chooses `LAND`). See `M8L_REPORT.md`, `M8F_REPORT.md`, `M8G_REPORT.md`, and `SLIDE_NUMBERS.md`.
4. Stop replay, call bridge `/reset`, wait for normal disarm, then `/prepare` again. Use the new prepared hover position as B's reference; do not reuse A's absolute origin.
5. For **Run B**, repeat the same scenario/speed/start, click Reject and confirm rejection. Verify no dispatch/ACK and continued LOITER while telemetry is healthy. Continue through drift +60 s before stopping and resetting.

For reproducible independent sampling rather than manual click timing, with a prepared stack and no other replay:

```powershell
node m8_out/verify_live.cjs A
python m8_out/verify_measurements.py A
# Archive A/B artifacts before reusing a label. Reset between runs.
node m8_out/verify_live.cjs B
python m8_out/verify_measurements.py B
```

The runner signs a separate local console in, launches the independent `/drone/state` sampler, and when passed `--ui` (`node m8_out/verify_live.cjs A --ui` / `B --ui`) automates the full Approve/Reject → modal Confirm clicks in Chromium (without `--ui`, it submits the decision via the operator API). Exit 2 from the reducer means incomplete evidence; do not substitute its observed lower bounds for full-window maxima. The runner must finish/reset before another replay starts. After an interrupted runner, stop its replay, verify/reset the bridge, preserve its artifacts and close its verification browser before retrying.

## Expected values and acceptance ranges

| Item | Expected evidence |
|---|---|
| Baseline | About 37.56 dB-Hz, 22 satellites on this recorded scenario |
| Recorded warning lead | Nominally 21 GPS seconds; wall-clock proposal lead varies with forecast and Mistral latency |
| Agent latency | Post-M8L ClickHouse verified (`n=11` runs): **median `12.62 s`**, **p90 `25.53 s`**, **max `41.55 s`** (`min 4.52 s`; 6/11 decisions before drift) |
| Approval transport | Verified live range: **ACK `12.0–50.6 ms`**, **mode observation `14.2–179.8 ms`** (not a guaranteed SLA) |
| Disturbance | Exactly 30 confirmed 0.5 m steps to 15 m, normally about 30–35 s, then hold; no `disturbance_error`; restore to `0.0 m` confirmed |
| Fused reported separation | Follows injected GPS offset up to ~15 m |
| Physical displacement A/B | Verified exit-0 runs (`SLIDE_NUMBERS.md`): Run A (`ALT_HOLD` before drift) removes GPS-spoof following but holds altitude without horizontal braking (`+30 s: 3.8–9.5 m`, `+60 s: 0.15–23.28 m` depending on residual trim/velocity); Run B (`LOITER` rejected) tracks the `15 m` spoofed offset (`~15.0 m` at `+60 s`) |
| Camera / WS / CPU | Live overview/onboard cameras with `t.MaxFPS 20`, `backend cpus: 3.0`, off-loop ClickHouse + dedicated Timestral executor (M8g cut camera proxy failures from `35.5–45.1%` to `23.8%`; residual `> 5 s` pauses occur under single-laptop 90–96% WSL2/Docker CPU load), 0 AirSim crashes in locked config; OBS 1080p30 NVENC uses `~1–2%` CPU |

## Failure recovery

- **AirSim exits / camera fallback / stale identity:** stop replay immediately. Preserve Windows Application Error and bridge logs. Do not keep a purported live take or bypass identity checks. Reset normally if fresh identity returns; otherwise stop AirSim first, then SITL and bridge. Restart in that order, restore the pending parameter through `/reset`, and re-prepare. Repeated `ucrtbase.dll / 0xc0000409` failures remain a recording blocker.
- **Reset/prepare refused:** inspect returned status and recent STATUSTEXT privately. Wait for healthy position estimate/fresh heartbeat; perform normal reset before prepare if already armed or restoration is pending. No force-disarm, force-arm, arbitrary parameter writes, or arming-check changes.
- **Alert cleared / expired proposal:** do not approve the stale ID. Stop/reset/prepare and start a fresh run if a repeat take is required. The server's safety refusal is expected behavior.
- **Mistral takes >25 s:** continue showing “drafting” honestly. The proposal may arrive after drift; never claim it prevented drift onset or backdate approval. Confirm only a current, active proposal within its TTL. If absent/expired, stop and retry a fresh take after reset; do not change production policy to manufacture an earlier decision.
- **No model/forecast activity:** verify backend health, mode and model readiness before starting a new take. Preserve cold-load/skipped-forecast evidence. Recreating backend makes the next model load cold; allow rehearsal time rather than promising a fixed proposal time.
- **OBS encoder fails:** abort the recording test, keep logs and repair GPU/NVENC support. Do not report a configuration or a black/empty file as a 60 s performance measurement.

## Copilot / Langfuse / Backtest segment (simulator-off recording)

Record LibreChat Copilot Q&A, Langfuse trace inspection, and historical backtest views in a **separate simulator-off session** so the 3 copilot containers (`librechat`, `meilisearch`, `mongodb`) never compete for CPU with AirSim/SITL:

1. Shut down the simulator stack (see Cleanup below) and set `DRONE_MODE=fake`, `AGENT_MODE=mistral`.
2. Start the full stack including copilot:
   ```powershell
   docker compose --profile copilot up -d
   docker compose --profile copilot ps
   ```
3. Record LibreChat (`http://localhost:3080`), Langfuse cloud traces, and Forewarn backtest/replay pages with OBS 1080p30 NVENC.
4. Before returning to live simulator runs, stop the copilot containers (`docker compose stop librechat meilisearch mongodb`).

## Cleanup and final gate

Stop replay from the console and verify `/runs/current` is not running. While sensing/identity are healthy, call normal reset:

```powershell
Invoke-RestMethod http://127.0.0.1:8700/reset -Method Post `
    -Headers $demoBridgeHeaders -ContentType application/json -Body '{}' -TimeoutSec 90
New-Item -ItemType File -Path m8_out/verify-stop -Force | Out-Null
```

The supervisor stops **AirSim first**, then SITL, then bridge, and releases its sleep lease. Check `m8_out/verify-lease.json` says `active=false`; confirm no simulation listener remains on 41451/8700. Keep bridge state/audit files even after a crash so pending restoration cannot be lost.

Restore the two `.env` mode lines to `DRONE_MODE=fake`, `AGENT_MODE=mistral` using the earlier Python snippet with those values. Then:

```powershell
docker compose up -d --no-deps backend
docker compose --profile copilot ps
Invoke-RestMethod http://localhost:8000/health |
    Select-Object ok,clickhouse,agent_mode,drone_mode
Invoke-RestMethod http://localhost:8000/runs/current
git status --short
Remove-Variable demoTokenValue,demoTokenLine,demoBridgeHeaders -ErrorAction SilentlyContinue
```

Require **three healthy core services** (`clickhouse`, `backend`, `frontend`) while copilot is stopped (or six if `--profile copilot` is running for the simulator-off segment), no active replay, `fake`/`mistral` modes, preserved volumes and a clean worktree. Stop OBS recording and close verification-only browser windows. See `M8F_REPORT.md` and `SLIDE_NUMBERS.md` for final locked verification numbers.
