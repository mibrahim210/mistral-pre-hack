# Forewarn — Slide Numbers (Verified `exit 0` Only)

Every number below comes from verified `exit 0` runs or the frozen held-out backtest (`backend/app/backtest_results.json`). Unverified, aborted, or non-`exit 0` figures are explicitly excluded.

---

## 1. Live SITL / AirSim Mitigation Comparison (Scenario `2.1.2`, `1x`, 15 m GPS Spoof Ramp)

| Metric | Run A — Approve `ALT_HOLD` (before drift, `exit 0`) | Run B — Reject / stay `LOITER` (before drift, `exit 0`) |
|---|---|---|
| Verified Run ID(s) | M8f `run-20261204T163208-5429` (`-1.02 s`); M8s `S4-pass3` (`-7.99 s`) | M8f `run-20261204T170909-4125` (`-3.61 s`); M8s `Run B --ui` |
| Home drift at start | `0.02 m` (M8f fresh origin) | `0.02 m` (M8f fresh origin) |
| Spoof ramp / restore | `30/30` steps to `15.0 m` / `restore=True` | `30/30` steps to `15.0 m` / `restore=True` |
| True displacement at **drift +30 s** | `9.54 m` (M8f `runA-3`, unbraked `ALT_HOLD` drift; `vel_at_switch=[0.01, 0.0] m/s`) | **`12.25 m`** (M8f `runB-2`, GPS-driven `LOITER`) |
| True displacement at **drift +60 s** | `23.28 m` (M8f `runA-3`) / `6.83 m` (M8s `S4-pass3`) | **`14.93 m`** (M8f `runB-2`) / **`15.01 m`** (M8s `Run B --ui`) |
| Max true horizontal displacement | `23.32 m` (M8f `runA-3`) / `6.83 m` (M8s `S4-pass3`) | **`14.96 m`** (M8f `runB-2`) / **`15.04 m`** (M8s `Run B --ui`) |

> **Physically correct comparison sentence (for slides):**
> “Rejecting leaves the drone in `LOITER`, where it follows the attacker's false GPS offset to **14.93–15.01 m**. Approving `ALT_HOLD` removes GPS from position control (mode confirmed in **14–180 ms**); without GPS the drone has no horizontal hold, so the operator must take manual control: the decision the human gate exists for.”

---

## 2. Human-Gated Transport & Mistral Large 4 Proposal Latency

| Metric | Verified Value | Source / Scope |
|---|---|---|
| **Approval ACK latency** | **`12.0 – 50.6 ms`** | Verified `exit 0` live runs (M8L + M8f) |
| **Mode observed latency (`ALT_HOLD`)** | **`14.2 – 179.8 ms`** | Verified `exit 0` live runs (M8L + M8f) |
| **`alert -> proposal` median (post-M8L)** | **`12.55 s`** (baseline `17.74 s`, `-29%`) | ClickHouse `action_events`, all `n=12` Mistral runs since `2026-12-04 13:02:00 UTC` |
| **`alert -> proposal` p90 / max (post-M8L)** | **`25.07 s` / `41.55 s`** (`min 4.52 s`) | ClickHouse `action_events` (`n=12`; `7` decisions before drift, `5` after drift) |

---

## 3. Held-Out Backtest Results (`backend/app/backtest_results.json`, Frozen `REVIEW` Profile)

Frozen before holdout: `mistralai/Timestral-123M`, `context_s=600`, `horizon_s=60`, `step_s=5`, `threshold_dbhz=22.0`, alert rule `2 consecutive forecasts with q10 < 22.0 dB-Hz` (`WATCH` 120 s profile dropped by pre-declared rule).

| Held-Out Scenario | Lead (`crossing - first_alert`) | False Alerts (pre-roll) | Episodes (True / Total) | Episode Precision | `q10–q90` Coverage (nom. 80%) | `q50` MAE vs Naive MAE | Median Forecast Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`2.1.2`** (`holdout`, `REVIEW`) | **`21.0 s`** | `0` | `1 / 1` | **`100%`** (`1.0`) | `67.3%` | `2.61` vs `2.53 dB-Hz` | `142.6 ms` |
| **`3.3.1`** (`holdout`, `REVIEW`) | **`331.0 s`** | `0` | `2 / 6` | **`33.3%`** (`0.333`) | `76.6%` | `0.86` vs `0.91 dB-Hz` | `156.5 ms` |

*Notes from `backtest_results.json`:* On held-out data, `q50` is about as accurate as the naive persistence baseline (the operational value is the `q10` early warning); pre-rolls were short, so `0` pre-roll false alerts is a weak claim.

---

## 4. Explicitly Excluded (Not Verified / Non-`exit 0`)

- **M8f Run A Attempt 1 (`run-20261204T160212-d13d`)** and **Attempt 5 (`run-20261204T165217-83b7`)**: `exit 0` runs, excluded from the "approved before drift" column because approval completed `+8.55 s` and `+1.21 s` *after* `disturbance_started` (included in ClickHouse post-M8L latency and ACK/observed ranges).
- **M8f Run A Attempt 2 (`run-20261204T162009-2b99`, `cpus: 4.0`)** and **Attempt 4 (`run-20261204T164412-9ada`)**: non-`exit 0` (excluded from slide displacement/transport claims).
- **M8v live check (`run-20261204T153149-ddc7`, `dressing=ruin`)**: ramp stopped at `14/30` due to SITL heartbeat lag (`4.11 s`) — excluded from slide claims; `BRIDGE_SCENE_DRESSING=off` locked.
- **Unverified `0.15 m` live-UI Run A (`M8s run-ab`)**: excluded from slide displacement range because that run did not complete with `exit 0` (only `exit 0` runs appear in Section 1).
- **M8g Part 2 (`ALT_HOLD` drift mechanism):** Read-only analysis of all 5 runs (`m8_out/m8g/drift-analysis.json`) and SITL parameters (`copter.parm` `RC1–RC4` trim `1500.0`, no wind/trim misconfiguration) confirmed **Cause (b): EKF3 attitude disturbed by the GPS glitch ramp**. In `ALT_HOLD`, GPS is removed from position control, but EKF3 still fuses GPS into attitude estimation; during the 30 s `+N` ramp, `vn` accelerates North (`339°–357°`) to `+1.11..+1.25 m/s` (opposite to `LOITER`'s `-N` `180.1°` spoof-following) and decays to `+0.06..+0.14 m/s` once the ramp plateaus. No SITL parameters were altered.
- **M8g Part 3 (Backend event-loop fix before/after):** Moving ClickHouse I/O off the asyncio event loop (`asyncio.to_thread`) and isolating Timestral on a dedicated 1-worker executor (`test_m8g_event_loop.py` max ticker gap `< 300 ms`) reduced live camera proxy failure rate from `45.1%` (M8f `runA-1b`) / `35.5%` (`runA-3`) to **`23.8%`** (`run-20261204T180545-bcab`, excluded from slide numbers as non-`exit 0`); `5` watchdog gaps `> 5 s` (max `42.25 s`) remain under single-laptop ~90–96% CPU contention across AirSim + SITL + Chromium + Docker Desktop WSL2.
