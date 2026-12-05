# SIEVAXIS Forewarn

GNSS denial forecasting with a human gate. Real FGI Jammertest 2025 data → Timestral forecast →
Mistral Large 4 proposes a drone fallback → operator approves → ArduPilot SITL (Mode A) executes.
Every agent run is traced in Langfuse; every decision is in ClickHouse `action_events`.

## Run

```bash
cp .env.example .env          # fill in keys; never commit .env
docker compose up -d --build  # clickhouse + backend + frontend
docker compose --profile copilot up -d   # adds LibreChat + MongoDB + Meilisearch
```

The compose ClickHouse replaces the standalone container you used for M2. Stop the old one first
(it uses the same ports), then reload the data once from the repo root with the data venv:
`python load_clickhouse.py` (it reads `CLICKHOUSE_*` from a `.env` next to the script, so keep `CLICKHOUSE_HOST=localhost` there; compose overrides the host for the backend).

Web console: http://localhost:3000 · API docs: http://localhost:8000/docs · LibreChat: http://localhost:3080

### Web console sign-in
Open http://localhost:3000 and navigate to **System** (`/system`) to enter your operator name and
`OPERATOR_TOKEN` (from `.env`). Credentials are stored in browser `sessionStorage` only and sent
on each approval, override, or rejection decision.

### Modes for working without everything running
| Variable | Values | Use |
|---|---|---|
| `AGENT_MODE` | `mistral` / `stub` | `stub` returns a fixed, labelled proposal (no API key needed) |
| `DRONE_MODE` | `fake` / `bridge` | `fake` simulates acknowledgements; `bridge` calls drone-bridge on Windows (Mode A) |

Langfuse is off when its keys are empty (no-op tracing).

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | `/health`, `/scenarios` | status, frozen settings, scenario list |
| POST | `/runs` `{scenario_id, speed, start?, end?}` | start a replay (one at a time) |
| POST | `/runs/{id}/stop` | stop; open proposals expire |
| GET | `/runs/current`, `/runs`, `/runs/{id}/telemetry`, `/runs/{id}/forecasts`, `/runs/{id}/events` | live state and the assurance record |
| GET | `/proposals`, `/proposals/{id}` | proposals with evidence |
| POST | `/proposals/{id}/approve` · `/reject` · `/override-land` | headers `X-Operator-Token`, `X-Operator-Name` |
| GET | `/drone/state`, `/readonly/snapshot` | drone state; read-only snapshot used by the copilot |
| POST | `/copilot` `{question, history}` | streamed text; LibreChat Agents API, falls back to Mistral |
| WS | `/ws` | messages `{type: run|telemetry|forecast|alert|agent|proposal|disturbance, data}` |

## Safety rules enforced in code
- The agent only creates proposals. `executor.execute` is the only path to the drone and runs only
  after an approval by the same operator.
- Atomic claim in SQLite: approved → dispatching once, re-checking run, vehicle, allowed action
  (`ALT_HOLD`, `LAND`) and time-to-live (30 s). Concurrent approvals dispatch at most once.
- A proposal expires if its alert cleared, its run ended, or its time-to-live passed.
- Evidence cutoff: forecasts and agent evidence only read `gnss_live` rows with `ts <= cutoff`.
- The GPS disturbance starts at the scenario's recorded attack window, not from the forecast.
- Outcomes are reported honestly: `ack_rejected`, `outcome_unknown`, `dispatch_failed` exist.

## Tests
```bash
cd backend && pip install -r requirements.txt pytest && python -m pytest -q tests
```
`test_core.py` covers the alert rules and the approval store; `test_flow.py` runs
replay → forecast → alert → proposal → approve → fake drone with in-memory fakes.

## Docs
- [docs/](docs/): demo runbook, operator test, slide numbers, dataset and data preparation notes, setup report, hackathon plan
- [docs/milestones/](docs/milestones/): per-milestone notes, reports and verification logs (M4 to M8)
- [docs/archive/](docs/archive/): progress logs and the generated repo snapshot, kept for history
