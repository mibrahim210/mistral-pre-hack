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
