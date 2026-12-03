# M8a Progress Log — Demo Polish & Scenario Timing

## Item 1 — Drift timing (`drift_start`) (2026-12-03)

- ClickHouse `scenarios` table altered in place (`ALTER TABLE scenarios ADD COLUMN IF NOT EXISTS drift_start Nullable(DateTime64(3, 'UTC'))`) and populated with the 4 REVIEW-row crossing timestamps (GPS) from `m3_out/final.csv`:
  - `2.1.1 = 2025-09-17 07:15:35`
  - `1.8.1 = 2025-09-15 14:55:25`
  - `2.1.2 = 2025-09-17 08:20:51`
  - `3.3.1 = 2025-09-16 09:33:56`
  All 4 `gnss_telemetry` `(rows, gap, no_obs)` triples verified unchanged. Added the same `ALTER`/`UPDATE` block to `load_clickhouse.py`.
- `backend/app/engine.py` (minimal authorised edit): `Run` and `Run.summary()` now include `drift_start`, `Engine.start` queries `coalesce(drift_start, window_start) AS drift_start`, and `Engine._loop` triggers disturbance at `run.drift_start or run.window_start`. Added `backend/tests/test_drift_timing.py`.
- `backend/app/main.py`: `GET /scenarios` returns `drift_start`; `run_config` event records `drift_start` and `mistral_model`.
- `frontend/lib/types.ts` & `frontend/app/page.tsx`: added `drift_start` chip (`Simulated GPS drift starts at the recorded signal crossing (HH:MM:SS GPS)`) and set default replay start to `data_start` for scenarios with `drift_start`.

## Item 2 — Classification honesty (`agent.py` `SYSTEM`) (2026-12-03)

- Added the single classification honesty rule to `backend/app/agent.py` `SYSTEM` (no changes to `Decision`, model, or flow).
- Added `backend/tests/test_classification_honesty.py` covering the `SYSTEM` rule and 3 evidence fixtures (`spoofing` on `capture_suspected=True`, `jamming` on `no_obs_s_60s>=10`/`sats_min_60s<=4`, `unknown` on `2.1.1` C/N0 drop with 15 sats and 0 `no_obs`).
- Backend pytest: **60 passed in 3.30 s**.
- Real Mistral Large 4 (`mistral-large-4-0`, `reasoning_effort="low"`) call on `2.1.1` crossing evidence (`avg_cn0=21.5`, `sats_min_60s=15`, `no_obs_s_60s=0`, `capture_suspected=False`): returned `suggested_type="unknown"`, `action="ALT_HOLD"`, `type_confidence=0.6`, explicitly citing that neither capture nor jamming criteria were met.

## Item 3 — Copilot DOMAIN BRIEF & `latest_run` snapshot (2026-12-03)

- Added `DOMAIN BRIEF` (covering `ALT_HOLD`/`LAND`, why `RTL` is disallowed under spoofing, jamming vs spoofing experimental classification, held-out backtest summary `2.1.2` / `3.3.1`, and `latest_run` fallback when no run is active) to `backend/app/copilot.py` `SYSTEM`.
- Wrote identical instructions to `librechat/AGENT_INSTRUCTIONS.md` for the user to paste into the **"Forewarn Copilot"** agent in LibreChat (`http://localhost:3080`).
- Extended `GET /readonly/snapshot` in `backend/app/main.py` with `latest_run` (plus its proposals and events when no run is active).

## Item 4 — Copilot layout (left-column card under Tactical Map) (2026-12-03)

- Converted `frontend/components/CopilotDrawer.tsx` from a `fixed bottom-4 right-4` floating drawer to a collapsible inline card.
- Moved `<CopilotDrawer />` in `frontend/app/page.tsx` into the left column directly under `<TacticalMapCard />` so nothing can overlap `ProposalCard`.
- Added bounding-box non-overlap assertion between `copilot-drawer` and `agent-proposal-card` in `frontend/e2e/copilot.spec.ts`.

## Item 5 — Event log `run_config` formatting (2026-12-03)

- Mapped `run_config` in `frontend/components/EventLogTable.tsx` to `"Run configuration recorded"`.
- Summarized `run_config` detail as `"Run configuration recorded · threshold 22 dB-Hz · TTL 30 s · agent mistral-large-4-0 · drone fake"` (using `stub` when `agent_mode === "stub"`), plus a collapsible `<details>` block (`summary` = `"details"`) rendering wrapped JSON with zero horizontal overflow.
