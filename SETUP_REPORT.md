# SIEVAXIS Forewarn — Setup Report

Date: 2026-12-02  
Project root: `C:\Users\mdibr\Desktop\French Defense Project\Mistral ClickHouse\mistral-pre-hack`

---

## Step 1 — Clean Up Leftovers (Report Only, No Deletion)

### Hackathon Plan Markdown Comparison
Checked `LastWriteTime` and file size of both copies without deleting either:

| Path | Size (B) | LastWriteTime | Newer? |
| --- | ---: | --- | --- |
| `..\Hackathon Plan GNSS Jamming Forecast & Human-Gated Response.md` | 28,362 | `2026-12-02 03:59:22` | No |
| `.\Hackathon Plan GNSS Jamming Forecast & Human-Gated Response.md` | 33,630 | `2026-12-02 04:57:52` | **Yes (project root copy)** |

### `..\full_ui` Contents

**Top-level files:**

| Name | Size (B) |
| --- | ---: |
| `approval_confirmation_png.png` | 360,002 |
| `assurance_record_png.png` | 179,968 |
| `backtest_png.png` | 121,729 |
| `code1.html` | 13,537 |
| `code2.html` | 23,893 |
| `code3.html` | 21,123 |
| `forewarn.zip` | 31,774 |
| `mission_control_png.png` | 699,251 |
| `stitch_sievaxis_forewarn_mission_control (1).zip` | 3,967 |
| `stitch_sievaxis_forewarn_mission_control (2).zip` | 4,584 |
| `stitch_sievaxis_forewarn_mission_control (3).zip` | 4,736 |
| `stitch_sievaxis_forewarn_mission_control.zip` | 10,188 |

**Subdirectories present (untouched):**
- `forewarn\`
- `stitch_sievaxis_forewarn_mission_control\`
- `stitch_sievaxis_forewarn_mission_control (1)\`
- `stitch_sievaxis_forewarn_mission_control (2)\`
- `stitch_sievaxis_forewarn_mission_control (3)\`

**Failures / Issues:** None.

---

## Step 2 — `.env` Merge & Timestral Usage Check

### Actions Taken
- Backed up existing `.env` to `.env.bak-20261202-174755`.
- Preserved all existing values (`CLICKHOUSE_HOST=localhost`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`).
- Appended all missing variables from `.env.example` with overrides:
  - `AGENT_MODE=stub`
  - `DRONE_MODE=fake`
  - `TIMESTRAL_MODEL=mistralai/Timestral-123M`
  - Left `MISTRAL_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LIBRECHAT_API_KEY`, `LIBRECHAT_AGENT_ID` empty.
  - Generated random hex values via `[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes(...)`: 32-byte (64 hex chars) for `OPERATOR_TOKEN`, `JWT_SECRET`, `JWT_REFRESH_SECRET`, `MEILI_MASTER_KEY`, `CREDS_KEY`; 16-byte (32 hex chars) for `CREDS_IV`.
  - *(Note: initial PowerShell 5.1 call to `RandomNumberGenerator::Fill` threw `MethodNotFound`; `.env` was immediately restored from `.env.bak-20261202-174755` and re-merged using `RandomNumberGenerator::Create().GetBytes($buf)`, verified non-zero and exact expected hex lengths without printing values.)*

### Timestral Comparison (`forecast_probe.py` vs `backend/app/forecast.py`)
Both files match identically (no edits made):

| Aspect | `forecast_probe.py` | `backend/app/forecast.py` | Match? |
| --- | --- | --- | --- |
| Default model | `--model` default `"mistralai/Timestral-123M"` (L100) | Passed from `TIMESTRAL_MODEL` (`mistralai/Timestral-123M`) | Yes |
| `from_pretrained` | `TimestralForecaster.from_pretrained(name, device="cpu")` (L38) | `TimestralForecaster.from_pretrained(name, device="cpu")` (L22) | Yes |
| `forecast()` call | `model.forecast(np.asarray(context, dtype=np.float32), prediction_length=horizon)` (L49) | `model.forecast(np.asarray(context, dtype=np.float32), prediction_length=horizon)` (L33) | Yes |
| Quantile extraction | `{q: fc.quantile(q)[0, 0].cpu().numpy() for q in QUANTILES}` (L50) | `{k: fc.quantile(k)[0, 0].cpu().numpy() for k in QUANTILES}` (L34) | Yes |

### Final `.env` Status (Names Only)

| Variable | Status |
| --- | --- |
| `CLICKHOUSE_HOST` | set |
| `CLICKHOUSE_PORT` | set |
| `CLICKHOUSE_USER` | set |
| `CLICKHOUSE_PASSWORD` | set |
| `MISTRAL_API_KEY` | empty |
| `MISTRAL_MODEL` | set |
| `AGENT_MODE` | set |
| `LANGFUSE_PUBLIC_KEY` | empty |
| `LANGFUSE_SECRET_KEY` | empty |
| `LANGFUSE_HOST` | set |
| `TIMESTRAL_MODEL` | set |
| `FORECAST_CONTEXT_S` | set |
| `FORECAST_HORIZON_S` | set |
| `FORECAST_STEP_S` | set |
| `REVIEW_THRESHOLD_DBHZ` | set |
| `SIGNAL_LOSS_S` | set |
| `OPERATOR_TOKEN` | set |
| `PROPOSAL_TTL_S` | set |
| `ALLOWED_ACTIONS` | set |
| `VEHICLE_ID` | set |
| `DRONE_MODE` | set |
| `DRONE_BRIDGE_URL` | set |
| `LIBRECHAT_URL` | set |
| `LIBRECHAT_API_KEY` | empty |
| `LIBRECHAT_AGENT_ID` | empty |
| `CREDS_KEY` | set |
| `CREDS_IV` | set |
| `JWT_SECRET` | set |
| `JWT_REFRESH_SECRET` | set |
| `MEILI_MASTER_KEY` | set |

**Failures / Issues:** None (after re-running with `.NET Framework`-compatible `RandomNumberGenerator::Create()`).

---

## Step 3 — Git Setup & Initial Commit

### Actions Taken
- Edited `backend/Dockerfile`: added `COPY tests ./tests` directly after `COPY app ./app`.
- Replaced `.gitignore` with the deduplicated union of the existing entries and all required ignore rules.
- Ran `git init -b main`, `git add -A`, and `git status --short`.
- Verified all 48 staged files:
  - No `.env` or `.env.bak-*` staged (only `.env.example`).
  - No files from dataset folders (`Jamming/`, `Meaconing/`, `Multiple_vectors/`, `Spoofing/`, `Unintentional_RFI/`).
  - No file larger than 5 MB.
- Committed with message: `"Forewarn: data pipeline, M3 backtest, M4 simulator probes, backend"`.

### Results
- `git log --oneline -1`: `b357017 Forewarn: data pipeline, M3 backtest, M4 simulator probes, backend`
- Tracked files: `48`

**Failures / Issues:** None.

---

## Step 4 — Switch to Compose ClickHouse & Load Data

### Actions Taken
- Ran `docker stop clickhouse` (container stopped, **not** removed).
- Ran `docker compose up -d clickhouse` and waited until `forewarn-clickhouse-1` reached `running (healthy)`.
- Loaded data with `.\.venv\Scripts\python.exe load_clickhouse.py` (reported `M2 PASSED`).
- Verified row counts via `curl.exe` to `http://localhost:8123/` using credentials from `.env`.

### Verification Results

`SELECT scenario_id, count(), sum(gap), sum(no_obs) FROM gnss_telemetry GROUP BY scenario_id ORDER BY scenario_id`:

| `scenario_id` | `count()` | `sum(gap)` | `sum(no_obs)` | Expected | Match? |
| --- | ---: | ---: | ---: | --- | --- |
| `1.8.1` | 4799 | 350 | 155 | 4799 / 350 / 155 | Yes |
| `2.1.1` | 2849 | 3 | 864 | 2849 / 3 / 864 | Yes |
| `2.1.2` | 1319 | 0 | 476 | 1319 / 0 / 476 | Yes |
| `3.3.1` | 2279 | 0 | 0 | 2279 / 0 / 0 | Yes |

`SELECT count() FROM scenarios`: `4` (expected `4`).

**Failures / Issues:** None.

---

## Step 5 — Backend Build, Tests & Startup

### Actions Taken
- Ran `docker compose build backend`.
- Checked image size with `docker images forewarn-backend`.
- Ran `docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"`.
- Ran `docker compose up -d backend` and waited until `forewarn-backend-1` reached `running (healthy)`.
- Queried `http://localhost:8000/health` and `http://localhost:8000/scenarios`.

### Results
- Image: `forewarn-backend:latest` (`841f0869cc74`), size **`1.44GB`**.
- Pytest: **`13 passed in 2.41s`**.
- `GET /health`:
```json
{
  "ok": true,
  "clickhouse": true,
  "agent_mode": "stub",
  "drone_mode": "fake",
  "langfuse": false,
  "allowed_actions": ["ALT_HOLD", "LAND"],
  "settings": {
    "context_s": 600,
    "horizon_s": 60,
    "step_s": 5,
    "threshold_dbhz": 22.0,
    "ttl_s": 30,
    "model": "mistralai/Timestral-123M"
  }
}
```
- `GET /scenarios` (4 scenarios returned):
```json
[
  {
    "scenario_id": "1.8.1",
    "attack_type": "jamming",
    "split": "tune",
    "window_start": "2025-09-15T14:30:18",
    "window_end": "2025-09-15T15:45:18",
    "note": "pyramid of ~5 min step dips",
    "data_start": "2025-09-15T14:27:20",
    "data_end": "2025-09-15T15:47:18",
    "rows": 4799
  },
  {
    "scenario_id": "2.1.1",
    "attack_type": "spoofing",
    "split": "tune",
    "window_start": "2025-09-17T07:00:18",
    "window_end": "2025-09-17T07:40:18",
    "note": "power ramp 5 dB / 3 min; degradation 07:00-07:21, capture 07:22-07:40",
    "data_start": "2025-09-17T06:57:20",
    "data_end": "2025-09-17T07:44:48",
    "rows": 2849
  },
  {
    "scenario_id": "2.1.2",
    "attack_type": "spoofing",
    "split": "holdout",
    "window_start": "2025-09-17T08:20:18",
    "window_end": "2025-09-17T08:35:18",
    "note": "L1 only; file name says J but it is spoofing",
    "data_start": "2025-09-17T08:16:20",
    "data_end": "2025-09-17T08:38:18",
    "rows": 1319
  },
  {
    "scenario_id": "3.3.1",
    "attack_type": "meaconing",
    "split": "holdout",
    "window_start": "2025-09-16T09:20:18",
    "window_end": "2025-09-16T09:56:18",
    "note": "ramped power; observed onset ~09:16, before JSON start; file ends ~09:51",
    "data_start": "2025-09-16T09:13:20",
    "data_end": "2025-09-16T09:51:18",
    "rows": 2279
  }
]
```

**Failures / Issues:** None.

---

## Step 6 — Smoke Run on Scenario `2.1.1` (Stub Agent, Fake Drone)

### Actions Taken
- Started run via `POST http://localhost:8000/runs` with `{"scenario_id":"2.1.1","speed":10}` → `run_id = run-20261202T165705-f279`.
- Monitored `GET /runs/current` every ~30 s and polled `GET /proposals` to catch any proposal within the 30 s TTL.
- Timestral `mistralai/Timestral-123M` weights downloaded into `forewarn_model-cache` and loaded in `57.0 s` (no errors in `docker compose logs backend`; only the standard unauthenticated HF Hub warning).
- Approved proposal `prop-95f91f1985` (`ALT_HOLD`) via `POST /proposals/prop-95f91f1985/approve` with `X-Operator-Token` (from `.env`) and `X-Operator-Name: ibrahim`.
- Stopped the run via `POST /runs/run-20261202T165705-f279/stop`.

### Periodic `/runs/current` Snapshots

| UTC Time | `status` | `cutoff` | `forecasts_made` | `forecasts_skipped` | `alert_active` | `episode` |
| --- | --- | --- | ---: | ---: | --- | ---: |
| `16:57:05Z` | `running` | `2025-09-17T06:57:20+00:00` | 0 | 1 | `False` | 0 |
| `16:57:38Z` | `running` | `2025-09-17T07:02:43+00:00` | 0 | 12 | `False` | 0 |
| `16:58:09Z` | `running` | `2025-09-17T07:07:55+00:00` | 0 | 12 | `False` | 0 |
| `16:58:40Z` | `running` | `2025-09-17T07:13:01+00:00` | 56 | 12 | `False` | 0 |
| `post-approval` | `running` | `2025-09-17T07:15:57+00:00` | 88 | 12 | `True` | 1 |

### Proposal Approval Result
- Proposal ID: `prop-95f91f1985`
- Action: `ALT_HOLD`
- Final state: **`mode_observed`** (expected `mode_observed`)

### Run Events (`GET /runs/run-20261202T165705-f279/events`)

| # | `wall_ts` | Event | `actor` |
| ---: | --- | --- | --- |
| 1 | `2026-12-02T16:57:05.806000` | `run_started` | `operator` |
| 2 | `2026-12-02T16:57:11.952000` | `baseline` | `system` |
| 3 | `2026-12-02T16:57:23.857000` | `disturbance_started` | `system` |
| 4 | `2026-12-02T16:58:55.262000` | `alert_raised` | `system` |
| 5 | `2026-12-02T16:58:55.381000` | `proposed` | `agent` |
| 6 | `2026-12-02T16:58:55.863000` | `approved` | `ibrahim` |
| 7 | `2026-12-02T16:58:55.934000` | `dispatching` | `system` |
| 8 | `2026-12-02T16:58:56.303000` | `ack_accepted` | `autopilot` |
| 9 | `2026-12-02T16:58:56.381000` | `mode_observed` | `autopilot` |
| 10 | `2026-12-02T16:58:57.770000` | `run_stopped` | `system` |

### Forecast Latency (`step = 1`)
Query: `SELECT quantile(0.5)(latency_ms), count() FROM forecasts WHERE run_id = 'run-20261202T165705-f279' AND step = 1`
- Median `latency_ms`: **`215.25 ms`** (`215.25374603271484`)
- Forecast count (`step = 1`): **`88`**

**Failures / Issues:** None.

---

## Step 7 — Frontend Design References

### Actions Taken
- Created `frontend\design\` and copied (not moved) all 7 top-level `.png` and `.html` files from `..\full_ui` (excluding `forewarn.zip`, `forewarn\`, and other `.zip`/subfolders).
- Committed with message: `"Add UI design references"`.

### Copied Files
- `frontend/design/approval_confirmation_png.png` (360,002 B)
- `frontend/design/assurance_record_png.png` (179,968 B)
- `frontend/design/backtest_png.png` (121,729 B)
- `frontend/design/code1.html` (13,537 B)
- `frontend/design/code2.html` (23,893 B)
- `frontend/design/code3.html` (21,123 B)
- `frontend/design/mission_control_png.png` (699,251 B)

Commit: `3acaa3e Add UI design references`

**Failures / Issues:** None.

---

## Code / Configuration Observations (Reported, Not Modified)
- No functional defects were found in `backend/`, `docker-compose.yml`, `load_clickhouse.py`, or `forecast_probe.py`.
- `backend/app/forecast.py` and `forecast_probe.py` use identical Timestral loading (`from_pretrained(name, device="cpu")`), inference (`model.forecast(..., prediction_length=horizon)`), and quantile extraction (`fc.quantile(k)[0, 0].cpu().numpy()`).
- Minor note: `huggingface_hub` logs a warning about unauthenticated requests (`HF_TOKEN` not set) when downloading `mistralai/Timestral-123M` on first run; now that weights are cached in `forewarn_model-cache`, subsequent runs will reuse the cached weights.
