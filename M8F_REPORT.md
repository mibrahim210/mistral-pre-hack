# M8f Report — Locked Demo Configuration & Final Verified Numbers

**Ready to record: yes** (tag `demo-freeze`, stack fresh and `READY FOR OPERATOR`, Overview default, OBS 1080p30 NVENC verified).

---

## 1. Backend Event-Loop Pause Tuning (`cpus` vs `OMP/MKL=2`)

| `backend` `cpus` | `OMP/MKL` | Host CPU Mean | Pauses `> 2 s` (count / max) | Pauses `> 5 s` (count / max) | Live Outcome | Verdict |
|---:|---|---:|---|---|---|--|
| `2.0` (M8v baseline) | `2 / 2` | ~88–91% | — | `6` / `16.26 s` | `exit 0` (ruin ramp 14/30) | Baseline |
| **`3.0`** (M8f Run A #1) | **`2 / 2`** | **`90.4%`** | **`7` / `36.29 s`** | **`2` / `36.29 s`** | **`exit 0`, 30/30 ramp, `restore=True`** | **LOCKED (best)** |
| `4.0` (M8f Run A #2) | `2 / 2` | `91.4%` | `6` / `41.64 s` | `2` / `41.64 s` | Aborted (`HTTPError` — starved host SITL) | Dropped |

*Finding:* Raising `backend` to `cpus: 3.0` (`cpu_quota: 300000`) cut pauses `> 5 s` from `6` down to `2` while preserving full `30/30` ramp stability. Going to `4.0` stole host CPU from SITL.

---

## 2. Clearer Overview (`fog / dust × TOD` Matrix)

Source: `m8_out/m8f/fog-matrix.json` (all 6 ungraded + 6 `-graded.png` variants captured under `m8_out/m8f/`):

| Screenshot | Fog / Dust | `BRIDGE_SCENE_TOD` | `luma_mean` | `luma_std` | Selected |
|---|---|---|---:|---:|---|
| `m8_out/m8f/overview-fog-0_0-tod-on.png` (+ `-graded.png`) | `0.00 / 0.00` | `on` | 180.5 | 18.2 | — |
| `m8_out/m8f/overview-fog-0_0-tod-off.png` (+ `-graded.png`) | `0.00 / 0.00` | `off` | 179.2 | 19.4 | — |
| `m8_out/m8f/overview-fog-002_002-tod-on.png` (+ `-graded.png`) | `0.02 / 0.02` | `on` | 178.4 | 20.3 | — |
| **`m8_out/m8f/overview-fog-002_002-tod-off.png`** (+ `-graded.png`) | **`0.02 / 0.02`** | **`off`** | **177.9** | **20.7** | **LOCKED** (highest `luma_std`; live preflight reached `luma_std=27.6`) |
| `m8_out/m8f/overview-fog-004_003-tod-on.png` (+ `-graded.png`) | `0.04 / 0.03` | `on` | 177.8 | 20.6 | — |
| `m8_out/m8f/overview-fog-004_003-tod-off.png` (+ `-graded.png`) | `0.04 / 0.03` | `off` | 178.3 | 20.3 | — |

---

## 3. Overview Reliability Finding

- **Why M8v `overview-holding.png` showed `"Connecting to AirSim chase camera…"`:**
  1. **Wording bug (fixed):** `SimulatorViewport.tsx` hardcoded `"Connecting to AirSim chase camera…"` regardless of the selected view; fixed to `Connecting to AirSim ${activeCameraName} camera…` (frontend text only).
  2. **Timing + proxy failures:** `verify_live.cjs`'s `before.png` fired as soon as the onboard front `<img>` appeared (~200 ms before the first overview PNG finished decoding). During 5-min live runs, transient camera proxy failures (`76–93` out of `~206–234` requests, `~33–45%`) occurred during Timestral CPU bursts when `backend` proxied `/drone/camera/*`; the viewport retained the last valid frame without blanking and recovered automatically.

---

## 4. Locked Demo Configuration (`demo-freeze`)

- **AirSim:** `m4_out/settings-mode-a-overview.json` installed to `Documents\AirSim\settings.json` (backup saved as `settings.json.bak-m8f`); `-ExecCmds=t.MaxFPS 20`.
- **Docker:** `backend: cpus 3.0` (`cpu_quota: 300000`), `clickhouse: cpus 1.0`, copilot profile stopped during live sim.
- **`.env` (non-secret values):** `DRONE_MODE=bridge`, `AGENT_MODE=mistral`, `MISTRAL_MODEL=mistral-large-4-0`, `AGENT_MAX_TOKENS=2500`, `AGENT_HEDGE=on`, `HEDGE_AFTER_S=7.0`, `AGENT_EARLY_DRAFT=on`, `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, `BRIDGE_SCENE_TRACES=off`, `BRIDGE_AIRSIM_SERIALIZE=on`, `BRIDGE_SCENE_YAW_DEG=0`, `BRIDGE_SCENE_FOG=0.02`, `BRIDGE_SCENE_DUST=0.02`, `BRIDGE_SCENE_TOD=off`, `BRIDGE_SCENE_DRESSING=off`, `BRIDGE_SCENE_DEBRIS=off`, `NEXT_PUBLIC_SIM_CAMERA=on`, `NEXT_PUBLIC_SIM_GRADE=off` (toggle at recording time via `?grade=on|off`).

---

## 5. Final Run A & Run B Live Results (All Attempts Kept)

| Attempt | Run ID | Exit | `alert -> proposal` | `decision - drift` | ACK / Observed (`ALT_HOLD`) | Home Drift | Vel at Switch (N, E) | True Disp (`+30 s` / `+60 s` / max) | Ramp / Restore | Notes |
|---|---|---:|---:|---:|---|---:|---|---|---|--|
| **Run A #1** (`cpus 3.0`) | `run-20261204T160212-d13d` | `0` | 20.97 s (`hedge` won) | +8.55 s (after) | `12.7 ms` / `30.3 ms` | 0.03 m | `-0.57, 0.03 m/s` | `6.35 / 13.99 / 13.99 m` | 30/30 / `True` | Approved after drift onset |
| **Run A #2** (`cpus 4.0`) | `run-20261204T162009-2b99` | `1` | — | — | — | — | — | — | — | Aborted (`HTTPError`; `cpus 4.0` dropped) |
| **Run A #3** (`cpus 3.0`) | `run-20261204T163208-5429` | **`0`** | **10.02 s** (`primary`) | **-1.02 s (before)** | `30.6 ms` / `32.9 ms` | 0.02 m | `0.01, 0.00 m/s` | **`9.54 / 23.28 / 23.32 m`** | **30/30 / `True`** | Verified before-drift Run A |
| **Run A #4** (`cpus 3.0`) | `run-20261204T164412-9ada` | `1` | 11.08 s (`primary`) | -17.54 s (before) | — | — | — | — | 0/30 / `False` | `waitForResponse` timeout on modal confirm |
| **Run A #5** (`cpus 3.0`) | `run-20261204T165217-83b7` | **`0`** | 12.48 s (`hedge` won) | +1.21 s (after) | `50.6 ms` / `86.1 ms` | 0.01 m | `-0.19, 0.00 m/s` | `3.80 / 22.31 / 22.31 m` | **30/30 / `True`** | Proposal arrived before drift; click finished +1.21 s |
| **Run B** (`cpus 3.0`) | `run-20261204T170909-4125` | **`0`** | **7.56 s** (`primary`) | **-3.61 s (before)** | None (rejected) | 0.02 m | N/A (`LOITER`) | **`12.25 / 14.93 / 14.96 m`** | **30/30 / `True`** | Textbook ~15 m spoof following |

### Explanation of Earlier `S4-pass3` `6.83 m`
From `m8_out/m8s/soak-S4-pass3/live-verify-A-hover.json` and `live-verify-A-samples.csv`: `S4-pass3` started `51.3 m` from the first-boot origin (`true_ned=[51.25, -2.95, -16.79]`) after prior soaks without a simulator restart, entered `ALT_HOLD` at `(51.26, -2.98)` with `glitch_m=0.0`, and drifted linearly over 69 s to `(55.19, -8.52)` (`+3.93 m N, -5.54 m E`, `6.83 m` total, `~0.10 m/s`). This is unbraked horizontal drift in `ALT_HOLD` (which removes GPS position following without actively braking residual trim/attitude), not GPS-spoof following (which pulls strictly `+15.0 m` along `+N` in `LOITER`).

---

## 6. Post-M8L ClickHouse Latency Table (`action_events`, read-only `SELECT`)

All `n=12` Mistral runs since the M8L rebuild (`2026-12-04 13:02:00 UTC`, saved in `m8_out/m8f/post-m8l-latency.json`):
- **Count:** `12`
- **Min:** `4.52 s`
- **Median:** **`12.55 s`** (down from pre-M8L `17.74 s`, `-29%`)
- **p90:** **`25.07 s`** (down from pre-M8L `28.69 s`)
- **Max:** **`41.55 s`** (down from pre-M8L `49.75 s`)
- **Decisions before vs after `disturbance_started`:** **`7` before drift**, **`5` after drift** (2 of the 5 were `expired` during cold-load/stall).

---

## 7. `SLIDE_NUMBERS.md` Summary

Created `SLIDE_NUMBERS.md` containing strictly `exit 0` verified figures: Run A vs Run B displacement (`14.93–15.01 m` `LOITER` spoof-following vs unbraked `ALT_HOLD`), ACK `12.0–50.6 ms` / observed `14.2–179.8 ms`, post-M8L latency (`12.55 s` median, `25.07 s` p90, `41.55 s` max), held-out `backtest_results.json` (`2.1.2`: `21.0 s` lead, `100%` precision; `3.3.1`: `331.0 s` lead, `33.3%` precision), one physically accurate comparison sentence, and an explicit exclusions section.

---

## 8. Dry Run, OBS NVENC & Regressions

- **60 s OBS NVENC dry run (`m8_out/verify_obs.cjs` on live `READY FOR OPERATOR` stack):**
  - Output file: `m8_out/2026-12-04 18-20-34.mp4` (`4.36+ MB`, `1920×1080`, `30.0 FPS`, `60.24 s`)
  - OBS CPU usage: **`0.94% – 1.98%`**, `averageFrameRenderTime = 2.38 ms`, `outputSkippedFrames = 25/1634` (`1.53%`), `renderSkippedFrames = 13/1900` (`0.68%`).
- **Regressions:** Bridge **27/27 passed** (`7.30 s`), Backend **74/74 passed** (`6.32 s`), Frontend Playwright stub **12/12 passed** (`26.3 s`).
- **Final state:** Fresh simulator boot (`0.02 m` from first-boot home, `LOITER` at `19.97 m`, Overview `luma_mean=176.6, luma_std=27.6`), `scripts/preflight.ps1` = **`READY FOR OPERATOR`**, git clean, tag **`demo-freeze`** created.
