# M8L Report — Reduce Mistral Large 4 Proposal Latency

## Executive Summary

- **Goal:** Reduce `alert_raised -> proposed` latency for `mistral-large-4-0` on live scenario `2.1.2` (`1x`, `AGENT_MODE=mistral`, `DRONE_MODE=bridge`) without changing the model, alert rule, TTL (`30 s`), classification-honesty rule, or human Approve + Confirm gate.
- **Target vs. Measured (4 clean `exit 0` live runs):**
  - Baseline (`n=40` historical Mistral runs in ClickHouse): `min = 7.84 s`, **`median = 17.74 s`**, `p90 = 28.69 s`, **`max = 49.75 s`**.
  - M8L (`n=4` clean `verify_live.cjs A --ui` runs): `min = 4.52 s`, **`median = 13.80 s`** (`-22%` / `-3.94 s`), **`max = 15.88 s`** (`-68%` / `-33.87 s`).
  - **3 of 4 runs were approved before GPS drift started** (`-2.36 s`, `-6.89 s`, `-5.16 s`).
- **Honest assessment against target (`median <= 8 s`, `max <= 15 s`):**
  - Target was **not fully met** (`median 13.80 s` vs `<= 8 s`, `max 15.88 s` vs `<= 15 s`).
  - **Why:** Even at the lowest supported `reasoning_effort="low"` (Mistral Large 4 rejects `none`/`minimal` with HTTP 400) and with a concise reasoning prompt (`<= 60 words`), `mistral-large-4-0` still emits **`878–1,764` output tokens** (predominantly internal thinking tokens before ~70 JSON text tokens), producing an intrinsic `10–19 s` API floor.
  - **Best measured settings kept active:** `AGENT_MAX_TOKENS=2500`, `AGENT_HEDGE=on`, `HEDGE_AFTER_S=7.0`, `AGENT_EARLY_DRAFT=on`.

---

## Step 0 — `max_tokens` Truncation Probe (Live `mistral-large-4-0`)

Before running the live benchmarks, a single direct call through the rebuilt `backend` agent path (`SYSTEM` prompt, compact user JSON, `reasoning_effort="low"`, `response_format={"type": "json_object"}`) was executed:

| `AGENT_MAX_TOKENS` | `finish_reason` | `prompt_tokens` | `output_tokens` | `chunk_types` | `text_len` | `valid_json` | `call_s` | Verdict |
|---:|---|---:|---:|---|---:|---|---:|---|
| `512` | `length` | 520 | 512 | `["thinking"]` | 0 | `false` | 5.35 s | **Truncated thinking** before JSON text block |
| `2500` | `stop` | 523 | 1875 | `["thinking", "text"]` | 189 | `true` (`ALT_HOLD`) | 40.56 s | **Valid** — final value used (`<=0` disables cap) |

Raising `AGENT_MAX_TOKENS` to `2500` eliminated thinking truncation while keeping a safe upper bound.

---

## Before / After Latency & Token Breakdown

### Aggregate Comparison

| Metric | Baseline (`n=40`, ClickHouse) | M8L 4 Clean Runs (`exit 0`) | Delta |
|---|---:|---:|---:|
| `alert -> proposal` min | 7.84 s | **4.52 s** | -3.32 s (-42%) |
| `alert -> proposal` median | 17.74 s | **13.80 s** | -3.94 s (-22%) |
| `alert -> proposal` p90 / max | 28.69 s / 49.75 s | **15.88 s** (max) | -33.87 s (-68% max) |
| `prompt_tokens` | 811–813 | **725–735** | -10% |
| `output_tokens` (winner) | 1,255–1,640 | **878–1,764** | Unchanged floor (thinking-bound) |

### Per-Run Live Benchmark Results (`verify_live.cjs A --ui`, Scenario `2.1.2`, `1x`)

| Run | Run ID | `alert -> proposal` | `decision - drift` | Early Draft Used | Hedge Fired / Winner | Primary (`s` / in / out) | Hedge (`s` / in / out) | ACK / `ALT_HOLD` Observed | Ramp / Restore |
|---|---|---:|---:|---|---|---|---|---|---|
| **Bench 1** | `run-20261204T133043-d011` | **15.88 s** | **-2.36 s** (before) | `True` (~3.55 s saved) | `True` / `primary` | 19.42 s / 726 / 1,764 | 12.36 s / 726 / 1,237 | 23.7 ms / 144.4 ms | 30/30 / `True` |
| **Bench 2** | `run-20261204T134423-1e5d` | **4.52 s** | **-6.89 s** (before) | `True` (~5.57 s saved) | `True` / `primary` | 10.09 s / 735 / 878 | 14.19 s / 735 / 1,549 | 12.2 ms / 70.9 ms | 30/30* / `True` |
| **Bench 3b** | `run-20261204T135903-b0e3` | **14.98 s** | +15.82 s (after**) | `True` (~1.75 s saved) | `True` / `primary` | 16.73 s / 726 / 1,562 | 15.81 s / 726 / 1,448 | 13.7 ms / 179.8 ms | 30/30 / `True` |
| **Bench 4b** | `run-20261204T141550-dcd8` | **12.62 s** | **-5.16 s** (before) | `True` (~4.28 s saved) | `True` / `primary` | 16.89 s / 729 / 1,323 | 16.42 s / 729 / 1,761 | 25.3 ms / 122.3 ms | 30/30 / `True` |

\* Bench 2 bridge executed all ramp steps and confirmed `restore=True` (`run-summary.ps1` counted 7 backend-polled `disturbance_step` events).  
\*\* On Bench 3b, the replay cadence raised `alert_raised` only `9.14 s` before `disturbance_started`, so even a `14.98 s` proposal arrived after drift began.

#### Additional Non-Clean Runs Observed During Phase 2 (Reported for Completeness)
- `run-20261204T131841-f387` (first run after backend rebuild): Timestral cold-loaded for `87.1 s`; `primary` finished in `22.20 s` (`726` in / `1,689` out, `early_draft=True`, `hedge_fired=True`, `winner=primary`, `alert->proposal = 25.53 s`), aborted on `/drone/state` timeout during cold load.
- `run-20261204T135139-61c6` (Bench 3): `primary` finished `19.84 s` after alert (`22.63 s` call, `731` in / `1,703` out), then a `21.7 s` backend event-loop pause delayed `proposed` to `41.55 s` and tripped `verify_live.cjs`'s `/drone/state` timeout.
- `run-20261204T140613-cdcc` (Bench 4): `primary` finished in `10.68 s` (`725` in / `1,214` out), but SITL heartbeat drifted (`5.43 s` old) after 5 consecutive runs on one simulator instance; restarting the simulator resolved it cleanly for Bench 4b.

---

## Which Change Actually Helped?

1. **Early drafting (`AGENT_EARLY_DRAFT=on`) — biggest measured win:**
   - Used on **4/4** clean runs.
   - Directly overlapped `1.75–5.57 s` (median **`3.91 s`**) of Mistral thinking time with the 5-second confirmation window between the 1st and 2nd breaching forecasts, without ever publishing or making a proposal approvable before `alert_raised`.
   - Enabled Bench 2 to hit **`4.52 s`** `alert -> proposal` (`-6.89 s` before drift).
2. **Compact prompt & user JSON — modest input reduction:**
   - Cut `prompt_tokens` from `811–813` to `725–735` (`-10%`) while keeping the classification-honesty rule and all required output fields unchanged.
   - Did not materially reduce `mistral-large-4-0`'s internal thinking token count (`878–1,764` tokens).
3. **Hedged request (`AGENT_HEDGE=on`, `HEDGE_AFTER_S=7.0`) — tail-latency insurance:**
   - Fired on **4/4** clean runs; `primary` won **4/4** (in Bench 1 the hedge finished within `0.06 s` of primary).
   - Non-blocking `ThreadPoolExecutor.shutdown(wait=False)` ensured the winning primary returned immediately without waiting for the losing hedge. Left `on` to protect against 30–49 s API tail spikes.

---

## Verified Langfuse Trace Example

From **Bench 2** (`run-20261204T134423-1e5d`), Langfuse trace `1c7c18b8c88846a0f966ae3fe91dc535` (queried via `/api/public/v2/observations`):

- `forecast-breach-run` (`SPAN`, `087b6c7ae101dd9f`): `13:48:31.464Z -> 13:48:41.583Z` (`10.12 s`), `sessionId="run-20261204T134423-1e5d"`, `metadata={"scenario_id": "2.1.2"}`
  - `agent.decide` (`SPAN`, `6251b6ddd4eaf586`): `13:48:31.477Z -> 13:48:41.583Z` (`10.11 s`), `metadata={"hedge_fired": true, "winner": "primary"}`
    - `mistral.decide` (`GENERATION`, `0e8236dfaaaa1aa9`, `mistral-large-4-0`): `13:48:31.482Z -> 13:48:41.582Z` (`10.10 s`), `usage={"input": 735, "output": 878, "total": 1613}`, `metadata={"hedge": "primary", "winner": true}`
    - `mistral.decide` (`GENERATION`, `064ea10b97459ad6`, `mistral-large-4-0`): `13:48:38.497Z -> 13:48:52.687Z` (`14.19 s`, launched `7.015 s` after primary), `usage={"input": 735, "output": 1549, "total": 2284}`, `metadata={"hedge": "hedge", "winner": false}`

Note that `agent.decide` completed at `13:48:41.583Z`, `11.1 s` before the losing hedge completed, confirming non-blocking winner selection.

---

## Passive Manual-Run Scripts & Test Verification

- **`scripts/run-summary.ps1`**: Tested live on all benchmark runs; prints one-screen summary (no secrets) and writes `m8_out/manual/<run_id>-summary.json`.
- **`scripts/watch-run.ps1`**: Tested live passively on `run-20261204T131841-f387` (`GET`-only at 1 Hz, 291 samples, auto-stopped on replay end, merged displacement into summary).
- **Backend unit tests (`pytest -q`):** **74/74 passed** (66 existing + 8 new M8L tests in `backend/tests/test_m8l_latency.py`).
- **Scope & safety invariants verified:** Protected backend files (`store.py`, `executor.py`, `alerts.py`), `drone_bridge/*`, and `frontend/*` unchanged; model remains `mistral-large-4-0`; allowed actions `ALT_HOLD`/`LAND`; `PROPOSAL_TTL_S=30` and alert rule unchanged; human Approve + Confirm required; no secrets logged or committed.
