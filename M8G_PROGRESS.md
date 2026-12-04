# M8g Progress — Colour Deploy Check, ALT_HOLD Drift Analysis & Backend Event-Loop Fix

Timebox: 1.5 h (started 2026-12-04 18:50 Europe/Paris, deadline 20:20 Paris). Base commit: `fcf167f` (`demo-freeze`).

## Part 1 — Colour Deploy Check (DONE)
- Checked `forewarn-frontend-1`: image `sha256:a7240732` built `2026-12-04T15:54:18Z` (includes M8v Part 1–4d + M8f connecting wording fix; not stale).
- Live Playwright check at 80% zoom (`m8_out/m8g/colours-live.png`): `legend_corridor=rgb(6, 118, 71)` (green), `legend_ew=rgb(192, 38, 211)` (magenta `#C026D3`), `legend_truePath=rgb(217, 45, 32)` (red `#D92D20`), `legend_reported=rgb(36, 87, 197)` (blue `#2457C5`), `has_onboard_hud=true`, `has_magenta_in_dom=true`. Any browser tab opened before `15:54Z` needs a hard refresh (`Ctrl+Shift+R`).

## Part 2 — `ALT_HOLD` Drift Analysis (DONE — Cause (b), no SITL change)
- Analyzed all 5 runs (`m8_out/m8g/drift-analysis.json`) and generated 5 plots (`m8_out/m8g/drift-{runA-3,runA-5,runA-1b,S4-pass3,runB-2}.png`).
- SITL params verified read-only (`copter.parm`, `airsim-quadX.parm`, `m4_out/mode-a-timing.parm`, `drone_bridge/mav.py`): `RC1–RC4` trims centered at `1500.0`, no wind/trim misconfiguration, bridge only overrides `RC3=1500` (`RC1/RC2/RC4=65535`).
- **Evidence & conclusion — Cause (b) (EKF3 attitude disturbed by the GPS glitch ramp):**
  - Run B (`LOITER`, `runB-2`): flies **South (`180.1°`)** to `-14.95 m` (`de=-0.02 m`) canceling the `+N` spoof.
  - All 4 Run A (`ALT_HOLD`) runs accelerate **North (`339°–357°`)** to `+1.11..+1.25 m/s` specifically during the 30 s `+N` glitch ramp (even reversing `-0.57 m/s` South in `runA-1b`), then decay back to `+0.06..+0.14 m/s` once the ramp plateaus at `t=30 s`.
  - Because `ALT_HOLD` disables GPS position control but EKF3 still fuses GPS into attitude estimation, the `+N` ramp tilts EKF3's pitch estimate and causes the attitude controller to drift North. Per Part 2 rules, **no SITL changes made**.

## Part 3 — Backend Event-Loop Fix (CODE DONE, LIVE CHECK IN PROGRESS)
- Root cause: `db.py` guards one shared `clickhouse_connect` client with a global `RLock`, and `engine.py` (`_loop`, `_forecast_step`, `_propose`) + `main.py` (`_expiry_loop`) called `db.insert`/`db.query`/`db.log_event` synchronously on the asyncio event loop.
- Fix: dedicated single-worker `ThreadPoolExecutor(max_workers=1, thread_name_prefix="timestral")` for `forecast` in `engine.py`, `asyncio.to_thread(...)` for all ClickHouse calls in async coroutines (`engine.py` + `main.py`), and a 100 ms asyncio `_loop_watchdog()` in `main.py` logging any loop gap `> 500 ms`.
- Unit test: `backend/tests/test_m8g_event_loop.py` verifies a 100 ms ticker has no gap `> 300 ms` during slow forecast + slow DB I/O. Full backend suite: **75/75 passed** (`5.97 s`).
- Live check (`run-20261204T180545-bcab`): camera proxy failure rate dropped from `45.1%` (`93/206`) / `35.5%` (`83/234`) to **`23.8%`** (`54/227`); `_loop_watchdog` logged `6` gaps `> 2 s` and `5` gaps `> 5 s` (max `42.25 s`), forecast median `1674.4 ms` (`n=29`). Remaining multi-second stalls come from single-laptop ~90–96% CPU contention across AirSim + SITL + Chromium + Docker Desktop WSL2.

## Part 4 & 5 — Docs, Slide Numbers, Regressions, Report, Re-Freeze (DONE)
- Updated `SLIDE_NUMBERS.md` with honest framing sentence, Part 2 drift explanation, and Part 3 before/after.
- Fixed stale `DEMO_RUNBOOK.md` lines (`backend: 3.0`, post-M8L `n=12` latency, Part 2/3 notes).
- Wrote `M8G_REPORT.md`, ran regressions (bridge 27/27, backend 75/75, Playwright 12/12), moved tag `demo-freeze`, and left fresh stack `READY FOR OPERATOR`.
