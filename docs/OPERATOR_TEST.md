# Forewarn — Operator Manual Test Checklist (M8f Locked Config)

> **Locked demo config (`demo-freeze`):** `DRONE_MODE=bridge`, `AGENT_MODE=mistral`, `AGENT_MAX_TOKENS=2500`, `AGENT_HEDGE=on`, `HEDGE_AFTER_S=7.0`, `AGENT_EARLY_DRAFT=on`, `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, `BRIDGE_SCENE_TRACES=off`, `BRIDGE_AIRSIM_SERIALIZE=on`, `BRIDGE_SCENE_FOG=0.02`, `BRIDGE_SCENE_DUST=0.02`, `BRIDGE_SCENE_TOD=off`, `BRIDGE_SCENE_DRESSING=off`, `BRIDGE_SCENE_DEBRIS=off`, `NEXT_PUBLIC_SIM_GRADE=off`, AirSim `-ExecCmds=t.MaxFPS 20`, Docker CPU limits (`backend: 3.0`, `clickhouse: 1.0`), copilot profile stopped during simulator runs.

## 0. Before you start
1. Keep only **one** console browser tab open (`http://localhost:3000`); close extra heavy tabs/observers.
2. Run preflight in PowerShell and confirm the final line prints **`READY FOR OPERATOR`**:
   ```powershell
   .\scripts\preflight.ps1
   ```
3. Open `http://localhost:3000` and **sign in** with your operator name and `OPERATOR_TOKEN` (from `.env`). Keep the header **Chime** toggle ON (default) so you hear a short tone when a proposal arrives.
4. Confirm the main viewport defaults to **`Overview`** (selector **`Overview / Chase / Track`**) showing the high-angle park view with the green+white-dashed corridor, hollow **`DRONE`** reticle, and `ONBOARD CAM` bottom-right.

---

## 1. Run A — Approve `ALT_HOLD` (Human-Gated Mitigation)
1. In the top bar, select Scenario **`2.1.2`**, Speed **`1x`**, check **"Start from data start"**, and click **Start**.
2. **Expected timeline (real S4 measurements):**
   - **`~0:58`** — `baseline` event appears; Timestral forecasting begins (every 5 s).
   - **`~4:07`** — `alert_raised` appears; status shows **`drafting`** while Mistral Large 4 generates the proposal.
   - **`~4:12 – 4:23`** (post-M8L median `12.6 s`, range `4.5 – 25.5 s` p90 after alert) — Proposal arrives with **4 attention cues**:
     1. Top viewport banner **`DECISION REQUIRED: ALT_HOLD · 24 s`** with a **`Review proposal`** button (scrolls/focuses the card; never auto-approves).
     2. Proposal card pulsing border + live countdown **`Decision required · expires in 24 s`** (turns red in the last `10 s`).
     3. Browser tab title flashes **`(!) Decision required`**.
     4. Short notification chime (if header **Chime** is ON).
   - **Real operator window:** The proposal typically arrives **`5 – 12 s` before simulated GPS drift starts** (`08:20:51` GPS). You have **`~5 – 12 s`** to click **Approve → Confirm** to switch modes *before* drift begins (and up to `30 s` before TTL expiry). If it expires, the card shows **`Expired - no command sent (fail-safe)`**.
3. Click **Approve** on the proposal card.
4. In the confirmation modal, verify:
   - **Proposal ID** matches the card (`prop-...`).
   - **Action** is **`ALT_HOLD`**.
5. Click **Confirm**.
6. Watch the status badge progress within `< 1 s`:
   - **Dispatched → ACK accepted** (`12 – 51 ms` verified) → **Mode observed: `ALT_HOLD`** (`14 – 180 ms` verified).
7. Watch the simulated GPS drift run for **`+60 s`** (30 steps to `15.0 m` GPS offset, then automatic restore to `0.0 m`):
   - **PASS signs:** Mode shows `ALT_HOLD`, separation reaches `~15 m`, AirSim overview/onboard feeds stay live, GPS-spoof following is stopped (note: `ALT_HOLD` holds altitude without horizontal braking, so unbraked drift over `+60 s` varies with residual trim/velocity — `3.8–9.5 m` at `+30 s` and up to `~22–23 m` at `+60 s` in M8f runs, vs `~15.0 m` GPS-driven displacement in rejected `LOITER`), and glitch restores to `0.0 m` without errors.
   - **FAIL signs:** Mode never leaves `LOITER`, AirSim window closes, or telemetry freezes/alerts stale.

---

## 2. Between Runs (Reset, Home-Drift Check & Re-prepare)
Run the automated between-runs helper and confirm it ends with **`READY FOR OPERATOR`**:
```powershell
.\scripts\between-runs.ps1
```
*(Stops any active replay → bridge `/reset` → waits for disarm → checks home drift `<= 3 m` from first-boot origin and automatically calls `.\scripts\restart-sim.ps1` if drifted → `/prepare` to 20 m `LOITER` → reruns `preflight.ps1` including overview scene-visibility check.)*

To force a fresh origin and clean lighting manually at any time:
```powershell
.\scripts\restart-sim.ps1
```

---

## 3. Run B — Reject (Control / Unmitigated `LOITER` Drift)
1. Start Scenario **`2.1.2`**, Speed **`1x`**, **"Start from data start"** checked.
2. Wait for the **`ALT_HOLD`** proposal (`~4:15 – 4:19`).
3. Click **Reject** → verify the modal proposal ID → click **Confirm**.
4. **PASS signs:** Status shows **`Rejected`** (no MAVLink dispatch), drone stays in **`LOITER`**, and over the `+60 s` drift window it follows the spoofed GPS (`~13.0 m` displacement at `+30 s`, `~15.0 m` at `+60 s`).

---

## 3.5 After each manual run (Passive Summary & Displacement)
- **Optional (before clicking Start):** open a second PowerShell window and run the passive read-only sampler (`GET` only; safe if closed/crashed):
  ```powershell
  .\scripts\watch-run.ps1
  ```
  It automatically attaches to the replay, samples true position at 1 Hz through `drift +60 s` (or stop), and prints + merges true displacement (`+30 s`, `+60 s`, `max`) into the run summary.
- **After any manual run:** print a one-screen summary (scenario, operator, alert/proposal timing, reaction time, decision vs drift, ACK/observed ms, ramp/restore) and save it to `m8_out/manual/<run_id>-summary.json`:
  ```powershell
  .\scripts\run-summary.ps1
  ```

---

## 4. What to do if something goes wrong
- **Proposal arrives after drift has already started:** Still click **Approve → Confirm** if within the 30 s TTL (or note the late arrival and re-run after `.\scripts\between-runs.ps1`). Mistral cloud variance occasionally pushes `alert -> proposal` past `~20 s`.
- **Proposal expires (TTL 30 s):** No command is sent (fail-safe). Stop the run, run `.\scripts\between-runs.ps1`, and retry.
- **3D camera falls back to 2D Track:** Transient camera frames may drop under peak CPU; the 3D view recovers automatically on the next valid PNG. If it stays on 2D Track for `> 10 s`, check `.\scripts\preflight.ps1` to verify AirSim is still alive.
- **Visual overlays & M8v flags:** In Overview, the EW zone is **magenta** (`#C026D3` / `#D946EF` active) with a white halo, true path is **red**, GPS-reported is **blue**, the DRONE reticle includes a real-heading arrow + status label (`HOLDING · Checkpoint 2` / `GPS DRIFT ACTIVE (simulated)`), and the bottom-right onboard PiP carries a live SVG HUD (`EO-SIM · simulated`). Optional CSS display grade (`NEXT_PUBLIC_SIM_GRADE=on` or `?grade=on`) has zero simulator cost and leaves SVG overlays ungraded. Runtime scene dressing (`BRIDGE_SCENE_DRESSING=ruin`, `BRIDGE_SCENE_DEBRIS=on`) is kept `off` by default after a SITL heartbeat stall at ramp 14/30 during live verification; if enabled manually, re-textured objects persist until AirSim restarts.
- **`between-runs.ps1` times out waiting for disarm:** After several flights, the drone may land on uneven terrain in AbandonedPark and stay armed in `LAND`. Shut down the simulator stack (Section 5) and restart `m8_out/verify_simulator.py --fps 20` to reset to flat origin.

---

## 5. Clean Shutdown (after testing)
Run these commands in order (**AirSim first**, then SITL, bridge, supervisor; restore `DRONE_MODE=fake` and restart backend):
```powershell
# 1. Signal supervisor to shut down cleanly (AirSim -> SITL -> bridge) and release sleep lease
Set-Content -Path "m8_out/verify-stop" -Value "stop"
Start-Sleep -Seconds 6

# 2. Verify AirSim, SITL, and bridge are stopped (safe fallback if needed)
Get-Process -Name "*AbandonedPark*" -ErrorAction SilentlyContinue | Stop-Process -Force
wsl -d Ubuntu-22.04 -u ardu -- bash -lc "pkill -f '[s]im_vehicle.py|[a]rducopter|[m]avproxy.py' || true"

# 3. Restore DRONE_MODE=fake and restart backend
.\.venv-airsim\Scripts\python.exe -c "from scripts.m8s_common import update; update({'DRONE_MODE': 'fake'})"
docker compose up -d --no-deps backend
```
