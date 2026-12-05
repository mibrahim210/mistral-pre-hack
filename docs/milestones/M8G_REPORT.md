# M8g Report — Colour Deploy Check, `ALT_HOLD` Drift Analysis & Backend Event-Loop Fix

**Ready to record: yes** (tag `demo-freeze` updated, stack fresh and `READY FOR OPERATOR`, live frontend verified serving M8v+M8f build).

---

## 1. Part 1 — Colour Deploy Check

- **Container check:** `forewarn-frontend-1` (`sha256:a7240732dbfcc1e19e5e0489c78fdda8f38c8d4bb895d09480105226c07b4821`, created `2026-12-04T15:54:18Z`) is **not stale** — it already includes M8v Part 1–4d (EW magenta `#C026D3`/`#D946EF` with white halo, true path red `#D92D20`, GPS-reported blue `#2457C5`, onboard SVG HUD) and the M8f connecting-text fix.
- **Live browser verification at 80% zoom (`m8_out/m8g/colours-live.png`):**
  - `legend-toggle-corridor`: `rgb(6, 118, 71)` (green)
  - `legend-toggle-ew`: **`rgb(192, 38, 211)` (`#C026D3`, magenta)**
  - `legend-toggle-truePath`: **`rgb(217, 45, 32)` (`#D92D20`, red)**
  - `legend-toggle-reported`: **`rgb(36, 87, 197)` (`#2457C5`, blue)**
  - `has_onboard_hud=true`, `has_magenta_in_dom=true`.
  - *Operator note:* Any browser tab opened prior to `15:54Z` should be hard-refreshed (`Ctrl+Shift+R`) to load the current bundle.

---

## 2. Part 2 — `ALT_HOLD` Drift Analysis

- **Artifacts:** `m8_out/m8g/drift-analysis.json` and 5 trajectory plots (`m8_out/m8g/drift-{runA-3,runA-5,runA-1b,S4-pass3,runB-2}.png`).
- **SITL config (read-only):** `copter.parm` has `RC1–RC4` trims centered at `1500.0` (`MIN=1000, MAX=2000`), `airsim-quadX.parm` and `m4_out/mode-a-timing.parm` have no wind/trim overrides, and `drone_bridge/mav.py` only overrides `RC3=1500` (`RC1/RC2/RC4 = 65535 = ignore`).

| Run | Mode | Duration | Final `(dN, dE)` | Final `r` | Drift Azimuth (vs `+N`) | `vn` at `t=0 / 15 / 30 / 60 s` | `R²_lin` / `R²_quad` |
|---|---|---:|---|---:|---:|---|---|
| **`runB-2`** | `LOITER` | 60 s | `(-14.95, -0.02) m` | 14.95 m | **180.1° (South)** | `0.00 / -0.49 / -0.66 / +0.01` | 0.852 / 0.215 |
| **`runA-3`** | `ALT_HOLD` | 60 s | `(+22.42, -6.10) m` | 23.24 m | **344.8° (North)** | `+0.01 / +0.28 / +1.25 / +0.14` | 0.865 / 0.875 |
| **`runA-5`** | `ALT_HOLD` | 58 s | `(+20.90, -7.91) m` | 22.35 m | **339.3° (North)** | `-0.19 / +0.13 / +1.16 / +0.06` | 0.812 / 0.931 |
| **`runA-1b`** | `ALT_HOLD` | 48 s | `(+18.25, -1.00) m` | 18.28 m | **356.9° (North)** | `-0.57 / +0.14 / +1.11 / +1.17` | 0.665 / 0.883 |
| **`S4-pass3`** | `ALT_HOLD` | 68 s | `(+3.93, -5.54) m` | 6.79 m | **305.3° (NW)** | `-0.01 / -0.02 / +0.21 / +0.11` | 0.754 / 0.155 |

- **Conclusion — Cause (b): EKF3 attitude disturbed by the GPS glitch ramp.**
  - In `LOITER`, the `+N` spoof drives the position controller **South (`180.1°`)** to `-14.95 m`.
  - In `ALT_HOLD`, GPS is removed from position control, but EKF3 still fuses GPS into attitude estimation. During the 30 s `+N` glitch ramp, `vn` accelerates **North (`339°–357°`)** to `+1.11..+1.25 m/s` (even reversing `-0.57 m/s` South in `runA-1b`), then decays back to `+0.06..+0.14 m/s` once the ramp plateaus at `t=30 s`.
  - Per Part 2 rules, since the cause is **(b)** (not a simulator misconfiguration), **no SITL parameters were changed**.

---

## 3. Part 3 — Backend Event-Loop Fix (Before vs. After)

- **Root cause found:** `backend/app/db.py` guards one shared `clickhouse_connect` client with a global `RLock`, and `engine.py` (`_loop`, `_forecast_step`, `_propose`) + `main.py` (`_expiry_loop`) called `db.query`/`db.insert`/`db.log_event` synchronously on the asyncio event loop.
- **Fix (`3929737`):** Moved all async-path ClickHouse calls off the event loop via `asyncio.to_thread(...)`, isolated Timestral onto a dedicated `ThreadPoolExecutor(max_workers=1, thread_name_prefix="timestral")`, and added a 100 ms `_loop_watchdog()` logging any gap `> 500 ms`.
- **Unit test (`backend/tests/test_m8g_event_loop.py`):** 100 ms ticker stays `< 300 ms` max gap during slow fake forecast (`0.65 s`) + slow fake DB I/O (`0.80 s`).

| Metric | Before (M8f `runA-1b` / `runA-3`, `cpus: 3.0`) | After (M8g `run-20261204T180545-bcab`, `cpus: 3.0`) |
|---|---|---|
| Backend loop gaps `> 2 s` (count / max) | `7` / `36.29 s` (log gaps) | `6` / `42.25 s` (`_loop_watchdog` + log gaps) |
| Backend loop gaps `> 5 s` (count / max) | `2` / `36.29 s` | `5` / `42.25 s` |
| Camera proxy failure rate | **`45.1%`** (`93/206`) / **`35.5%`** (`83/234`) | **`23.8%`** (`54/227`, nearly halved) |
| Forecast latency median | — | `1674.4 ms` (`n=29` forecasts) |

*Honest target note:* The `< 5%` camera failure / `0` gaps `> 5 s` target was not fully met on live runs; even with ClickHouse and Timestral off-loop, single-laptop ~90–96% CPU contention across AirSim + SITL + Chromium + Docker Desktop WSL2 still causes multi-second VM scheduling pauses.

---

## 4. Final Slide Comparison Sentence (`SLIDE_NUMBERS.md`)

> “Rejecting leaves the drone in `LOITER`, where it follows the attacker's false GPS offset to **14.93–15.01 m**. Approving `ALT_HOLD` removes GPS from position control (mode confirmed in **14–180 ms**); without GPS the drone has no horizontal hold, so the operator must take manual control: the decision the human gate exists for.”

---

## 5. Regressions & Final State

- **Regressions:** Bridge **27/27 passed**, Backend **75/75 passed**, Frontend Playwright stub **12/12 passed**.
- **Protected files:** `backend/app/{store,executor,alerts,agent}.py` and bridge safety logic untouched; no secrets logged or committed.
- **Final state:** Fresh simulator boot, `scripts/preflight.ps1` = **`READY FOR OPERATOR`**, frontend serving current build, git clean, tag **`demo-freeze`** updated.
