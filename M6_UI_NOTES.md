# M6 Web Console (`frontend/`) — Build & Verification Notes

- **Date:** 2026-12-03
- **Stack:** Next.js 16.5 (App Router, TypeScript strict, standalone output), React 19, Tailwind CSS v4 (`4.1.18`), `@fontsource/ibm-plex-sans`, `@fontsource/ibm-plex-mono`, `lucide-react`
- **External CDNs at runtime:** None (all fonts, styles, and icons bundled via npm).
- **Backend safety logic:** Untouched (`store.py`, `executor.py`, `alerts.py`, `engine.py`, `agent.py`, `drone.py` have zero diff vs M5).

## What Was Built

1. **Backend read-only additions (`cd9d511`):**
   - `backend/app/backtest_results.json` parsed from `m3_out/final.csv` with `split`, `profile`, `frozen_before_holdout`, and `notes`.
   - `GET /backtest`, `GET /backtest/{scenario_id}/series?bucket_s=5` (404 on unknown scenario), `GET /runs/{run_id}/record` (404 on unknown run).
   - `/health` extended with `langfuse_trace_url` (built from `LANGFUSE_HOST` + `LANGFUSE_PROJECT_ID` when keys are set) and `operator_token_configured`.
   - `/readonly/snapshot` extended with `backtest_holdout` and `backtest_notes`.
   - `backend/tests/test_m6_endpoints.py` (4 new tests; **30/30 backend tests pass** in Docker).
2. **Next.js 16 web console (`ab01f5f`, `9ca860d`, plus hydration fix & E2E):**
   - Shared dark header shell (`Shell.tsx`) with WebSocket Live/Offline indicator, operator sign-in link, and 4 routed tabs (`/`, `/backtest`, `/record`, `/system`), all with 44 px minimum touch targets and focus rings.
   - Single `LiveProvider` React context managing one auto-reconnecting `/ws` connection, per-run hydration (`/runs/current`, `/telemetry`, `/forecasts`, `/proposals`, `/events`), debounced event refresh (250 ms), 1 s `/drone/state` polling (300-point NED trail), 15 s `/health` polling, and `sessionStorage`-only operator credentials.
   - **Mission Control (`/`):** Context bar + run controls (scenario selector, 1/2/5/10× speed, jump-before-attack checkbox, Start/Stop), top-down SVG simulator track view, schematic 2D tactical map, 4 live KPI tiles, Timestral quantile forecast chart, prominent Agent Proposal card, Confirmation Modal (`Esc`/outside-click/Cancel/Confirm with 401/403/409/410 handling), 3-step Execution card, 40-row ClickHouse Event log, and collapsed-by-default streaming Copilot drawer.
   - **Backtest (`/backtest`):** Side-by-side held-out REVIEW cards (`2.1.2`, `3.3.1`) with real `m3_out/final.csv` numbers and 5 s ClickHouse C/N0 charts, plus the complete 8-row tuning/holdout table (WATCH greyed as dropped) and methodology notes.
   - **Assurance Record (`/record`):** Run picker (`?run=` supported), 5-stage vertical decision timeline per proposal, honest Real vs Simulated provenance panel, JSON Blob export (`forewarn-record-<run_id>.json`), and full ClickHouse event table.
   - **System (`/system`):** Operator sign-in/sign-out (`sessionStorage`), `/health` status cards (with explicit `AGENT_MODE=stub` warning), frozen settings, live drone state, WebSocket/API URL, and links to `/docs` and LibreChat.
   - **Docker:** `frontend/Dockerfile` (multi-stage `node:22-alpine` standalone) + `frontend` service in `docker-compose.yml` + `README.md` sign-in instructions.

## Deliberate Differences from Stitch Mockups (Placeholder Data Replaced)

Every placeholder number, photo, or unmeasured claim from `frontend/design/` was removed or replaced with real backend data:

| Mockup element | Implemented UI | Reason |
|---|---|---|
| `28 dB-Hz safe floor` | `alert threshold (22.0 dB-Hz)` from `GET /health` | Frozen M3 review threshold is `22.0 dB-Hz`, not a certified safe floor. |
| `TTL 25 s` | Live countdown from `proposal.expires_wall` (`30 s`) | Backend `PROPOSAL_TTL_S=30`. |
| `ALT 120 m AGL · HDG 064°` | `MODE <mode> · ARMED/DISARMED · ALT <relative_alt_m>` | Uses live `/drone/state`; heading is not reported by bridge. |
| `Clock bias +412 ns`, `GNSS-INS residual 18 m` | Evidence rows built strictly from `proposal.evidence` (q10 min vs threshold, 60 s C/N0 & min sats vs baseline, `no_obs`, `capture_suspected`) | Clock bias and GNSS-INS residual are not measured. |
| `E. Lindqvist (OP-04)` | Signed-in operator name from `sessionStorage` | Uses actual operator header sent to backend. |
| 3D terrain photo & `ONBOARD CAM EO-01` | Top-down north-up SVG trail plot (bridge mode) or explicit fake-mode notice | No live video stream; external `googleusercontent` images banned. |
| `off-corridor: 18 m` & `Progress: 61% · 1.84 km remaining` | `GPS error: X m` (`separation_m`), schematic label `"schematic, not to scale; fictional terrain"`, progress removed | Corridor progress is not measured; `separation_m` is true vs GPS-reported horizontal error. |
| Backtest `42 runs`, `94.2%`, `16.4 s`, `-67%`, `Clean nominal transit`, `forewarn-cn0-v2.4.1`, synthetic forecast bands | Exact `m3_out/final.csv` metrics for held-out `2.1.2` and `3.3.1` (`mistralai/Timestral-123M`), recorded 5 s C/N0 charts only, plus full 8-row table and methodology notes | No per-step quantiles are stored in `final.csv`; both held-out scenarios have interference, and pre-roll is short. |
| `CRYPTOGRAPHICALLY LINKED AUDIT TRAIL` & fake trace IDs | `Append-only audit trail (ClickHouse action_events)` + real Langfuse trace IDs or `Langfuse tracing off` | ClickHouse `action_events` is append-only, not hash-chained. |
| Execution latencies `18 / 64 / 142 ms` | Real `dispatching` wall time, `ack_ms`, `observed_ms`, plus `(simulated values)` when `simulated=true` | Sourced directly from ClickHouse `action_events`. |
| Copilot drawer open by default with canned answers | Collapsed by default (`fixed bottom-4 right-4`), streams real `POST /copilot` responses | Never obscures approval buttons; no canned answers. |
| Extra context-bar row | Added run controls row (scenario, speed, jump checkbox, Start/Stop) on Mission Control | Needed to control live replays from the console. |

## Visual Comparison with Design PNGs (`m6_out/` vs `frontend/design/`)

All 5 full-page screenshots were captured by Playwright at `1440×1024` and inspected side-by-side against the Stitch PNGs:

- `m6_out/mission_control.png` vs `mission_control_png.png`: Matches the dark header, light `#F4F5F7` canvas, 60/40 split, KPI strip, forecast chart card, primary-bordered proposal card, 3-step execution card, and full-width event table. Differences are all intentional (second context-bar row for run controls, dark SVG simulator viewport instead of photo, collapsed copilot drawer at bottom-right so it never overlaps proposal evidence/buttons).
- `m6_out/approval_modal.png` vs `approval_confirmation_png.png`: Matches flat `#0E1622/75` scrim, centered 540 px card, warning pill, structured definition list, and Cancel/Confirm footer; adds live `ALERT EPISODE STATUS` row.
- `m6_out/backtest.png` vs `backtest_png.png`: Matches two-column held-out comparison cards and metric tiles; adds 6th tile (`Forecasts / Latency`), real 5 s C/N0 charts with `window` / `first alert` / `crossing` markers, and the full 8-row tuning+holdout table + notes card below.
- `m6_out/record.png` vs `assurance_record_png.png`: Matches 2/3 vertical 5-stage timeline + 1/3 provenance card; replaces static run ID with a run selector dropdown, updates header to append-only ClickHouse wording, and adds the full event table below.
- `m6_out/system.png`: No Stitch PNG existed for `/system`; follows the exact same card, typography, and spacing tokens. *(Minor capture note: Playwright took `system.png` immediately on route navigation before Next.js finished repainting the active tab pill from Assurance Record to System.)*

## Test Results

- **Backend unit/API tests** (`docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"`): **30 passed** in 3.16 s.
- **Frontend typecheck & production build** (`npx tsc --noEmit && npm run build`): **0 errors** (all 4 routes statically prerendered).
- **Docker Compose stack** (`docker compose up -d --build`): `forewarn-clickhouse-1`, `forewarn-backend-1`, and `forewarn-frontend-1` all **healthy**.
- **Playwright E2E suite** (`npx playwright test --reporter=list`, against `http://localhost:3000` with `AGENT_MODE=stub`, `DRONE_MODE=fake`): **9 passed** in 3.2 m:
  1. All 4 routes render with 0 console errors, tabs navigate, `Live` indicator on (`3.0 s`).
  2. Start `2.1.1` at `10×` with jump checkbox → telemetry & forecast update → proposal appears → modal opens, `Esc` closes, reopens, Confirm approves → `Mode observed`, execution latencies shown, event log shows `approved → dispatching → ack_accepted → mode_observed` (`1.9 m`).
  3. Reject proposal → state `Rejected`, no `dispatching` event (`8.8 s`).
  4. `Override: LAND` → new `operator_override` proposal reaches `Mode observed` with action `LAND` (`9.7 s`).
  5. Proposal expiry wait (`39.9 s`) → **outcome: `expired`** (recorded in `m6_out/expiry_outcome.json`; proposal state transitioned to `Expired` after 30 s TTL and action buttons hid). *(An earlier run on the brief `07:13:15` dip also confirmed the HTTP 409 `"refused by the safety gate: the alert that triggered this proposal has cleared"` modal error path.)*
  6. Signed-out operator → proposal buttons disabled and `/system` sign-in link shown (`8.9 s`).
  7. `/record?run=<id>` → timeline stages + event table rendered; Export downloaded valid `forewarn-record-<run_id>.json` with `events` and `proposals` (`1.1 s`).
  8. `/backtest` → both held-out cards (`2.1.2`, `3.3.1`) match `m3_out/final.csv` and render SVG C/N0 charts (`468 ms`).
  9. Copilot chip `"Why ALT_HOLD and not RTL?"` → called `POST /copilot` and displayed streamed `[copilot unavailable: …]` with no Mistral key (`418 ms`).

## Screenshots Saved (`m6_out/`, git-ignored)

- `m6_out/mission_control.png`
- `m6_out/approval_modal.png`
- `m6_out/backtest.png`
- `m6_out/record.png`
- `m6_out/system.png`

## Known Gaps / Notes

- **Tailwind CSS v4 pinned to `4.1.18`:** Tailwind 4.2+ pulled in ESM-only `magic-string@1.x`, which fails under `require()` on host Node `v22.11.0`. Pinning `tailwindcss` and `@tailwindcss/postcss` to `4.1.18` ensures `npm run build` succeeds cleanly on both host Node 22.11 and Docker `node:22-alpine`.
- **Bridge-mode SVG trail:** Verified in `DRONE_MODE=fake` per M6 instructions (no AirSim/SITL started). Live NED trail rendering in `SimulatorViewport` activates automatically when `DRONE_MODE=bridge` returns `true_ned`/`reported_ned`.
- **Copilot & Langfuse:** With `MISTRAL_API_KEY` and `LANGFUSE_*` empty in `.env`, Copilot honestly displays `[copilot unavailable: …]` and proposal cards display `Langfuse tracing off`.
