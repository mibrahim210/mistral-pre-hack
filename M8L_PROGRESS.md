# M8L Progress — Reduce Mistral Large 4 Proposal Latency

Timebox: started 2026-12-04 11:43 Europe/Paris (deadline 13:43 Paris). Base commit: `ff3dcf8`.
Phase 1 is strictly **OFFLINE** (no replays, no container restarts, no simulator interaction until user replies `"manual test done"`).

## Step 1 — Baseline Measurement (DONE)
- **ClickHouse (`action_events`, all `n=40` Mistral runs):** `min = 7.84 s`, `median = 17.74 s`, `p90 = 28.69 s`, `max = 49.75 s`. Evidence: `m8_out/m8l/baseline-metrics.json`, script: `scripts/m8l_measure.py`.
- **Backend `agent.timing` logs (today's live runs):**
  - `run-20261204T101501-fdce`: `client_init_ms=0.0`, `mistral_call_s=18.514`, `prompt_tokens=811`, `output_tokens=1255`, `validate_ms=118.6`.
  - `run-20261204T102714-1aea`: `client_init_ms=0.0`, `mistral_call_s=20.764`, `prompt_tokens=813`, `output_tokens=1640`, `validate_ms=3.3`.
- **Where the time goes:** Client init (`0.0 ms`), JSON validation (`3–119 ms`), and prompt prefill (`~812 tokens`) are negligible. **>95% of latency is Mistral Large 4 generating `1,255–1,640` output tokens** (mostly internal thinking tokens before emitting the ~70-token JSON object) plus occasional API tail spikes (`26.6–49.8 s`).
- **Mistral Large 4 `reasoning_effort` docs check:** Supported values are exclusively `low`, `medium`, `high` (`none` and `minimal` return HTTP 400). `agent.py` already uses the lowest supported value (`reasoning_effort="low"`).

## Step 2 — Shorter Output & Compact Prompt (DONE)
- Added M8L settings in `backend/app/config.py`: `agent_max_tokens=512`, `agent_hedge="on"`, `hedge_after_s=7.0`, `agent_early_draft="on"` (with `hedge_enabled` / `early_draft_enabled` properties).
- Updated `backend/app/agent.py`: pass `max_tokens=s.agent_max_tokens` (`512`), compact user evidence JSON (`separators=(",", ":")`), and explicit concise-reasoning instruction (`<= 60 words`, `rationale <= 45 words`) while keeping the classification-honesty rule verbatim.
- Added Step 2 test in `backend/tests/test_m8l_latency.py`.

## Step 3 — Hedged Request (`AGENT_HEDGE`, `HEDGE_AFTER_S=7.0`) (DONE)
- Implemented hedged Mistral calls in `backend/app/agent.py` (`decide_with_meta` + `decide`): fires one identical second call if primary has not returned a valid `Decision` after `hedge_after_s` (at most 2 calls per alert), takes the first valid response, cancels the other, and records `metadata={"hedge": "primary"|"hedge", "winner": True|False}` on both Langfuse generation spans.
- Added 4 unit tests in `backend/tests/test_m8l_latency.py` (slow primary -> hedge wins, fast primary -> no hedge, invalid first -> waits for second, both fail -> error).

## Step 4 — Early Drafting on First Breaching Forecast (`AGENT_EARLY_DRAFT=on|off`) (DONE)
- Implemented internal pre-alert drafting in `backend/app/engine.py`: starts an internal draft task on the first breaching forecast (`q10 < threshold`), never creates a proposal or event before `alert_raised`. When the 2nd consecutive breaching forecast confirms, awaits/uses the draft and builds fresh alert-confirming `evidence` (preserving both the confirming forecast and `early_draft_cutoff`). If the next forecast does not confirm, discards the draft (no event, no proposal) and records a `draft_discarded` Langfuse trace span only.
- Added 3 unit tests in `backend/tests/test_m8l_latency.py` (confirm -> published at alert time; no confirm -> discarded silently with `draft_discarded` span; alert before draft ready -> published when draft completes).

## Step 5 + Offline Add-on (DONE — waiting for `"manual test done"` before Phase 2)
- Added passive manual-run helpers: `scripts/run-summary.ps1` (reads `/runs/{id}/events` + bridge jsonl, prints one-screen summary, saves `m8_out/manual/<run_id>-summary.json`), `scripts/watch-run.ps1` (passive GET-only 1 Hz sampler, auto-stops at drift +60 s or replay stop, merges displacement into summary), and documented both in `OPERATOR_TEST.md`.
- Offline backend suite (isolated ephemeral `forewarn-backend` container, zero impact on live stack): **74/74 passed** (66 existing + 8 new M8L tests). Protected files (`store.py`, `executor.py`, `alerts.py`), bridge, and frontend untouched.
