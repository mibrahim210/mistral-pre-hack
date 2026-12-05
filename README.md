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
| `AGENT_MODE` | `mistral` / `stub` | `stub` returns deterministic, labelled proposals mirroring the jamming/spoofing policy (no API key needed) |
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

## Jamming vs. spoofing decision policy
Alerts raise on 2 consecutive forecasts with `q10 < 22 dB-Hz`, 10 s of consecutive signal loss (`signal_loss`), or 20 s of suspected spoofer capture (`capture_suspected`: C/N0 > baseline + 5 dB on ≤ 5 satellites).

Mistral Large 4 (and the read-only copilot / stub fallback) differentiates the two interference cases:
| Case | Signal / trigger heuristic (experimental) | Proposed action | Operational rationale |
|---|---|---|---|
| **Jamming** | `no_obs_s_60s >= 10` or `sats_min_60s <= 4` (without `capture_suspected`) | `ALT_HOLD` | Jamming degrades or blocks GNSS and can be overcome by switching control to a human operator; `ALT_HOLD` holds barometric altitude without GPS for operator handover. |
| **Spoofing** | `capture_suspected == true` | `LAND` | Spoofing risks loss of control via falsified navigation, so the drone must avoid the spoofed area; `LAND` terminates exposure immediately (RTL is never allowed because it trusts false coordinates). |
| **Unknown** | Interference detected without a clear jamming/spoofing signature | `ALT_HOLD` | Default non-GPS stabilization for operator assessment (or `LAND` under severe sustained loss). |

Classification remains experimental: C/N0 level or spread alone cannot distinguish jamming from overpowering spoofing.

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
`test_core.py` covers alert rules (including `capture_suspected`) and the approval store;
`test_classification_honesty.py` verifies the jamming/spoofing classification and action policy;
`test_flow.py` runs end-to-end replay → forecast → alert → proposal → approve → fake drone flows
for both forecast breaches (`ALT_HOLD`) and high-C/N0 spoofer capture (`LAND`).
