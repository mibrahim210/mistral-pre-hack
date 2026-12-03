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
   - `backend/tests/test_m6_endpoints.py` (6 endpoint tests; **32/32 backend tests pass** in Docker).
2. **Next.js 16 web console (`ab01f5f`, `9ca860d`, plus hydration fix & E2E):**
   - Shared dark header shell (`Shell.tsx`) with WebSocket Live/Offline indicator, operator sign-in link, and 4 routed tabs (`/`, `/backtest`, `/record`, `/system`), all with 44 px minimum touch targets and focus rings.
   - Single `LiveProvider` React context managing one auto-reconnecting `/ws` connection, per-run hydration (`/runs/current`, `/telemetry`, `/forecasts`, `/proposals`, `/events`), debounced event refresh (250 ms), 1 s `/drone/state` polling (300-point NED trail), 15 s `/health` polling, and `sessionStorage`-only operator credentials.
   - **Mission Control (`/`):** Context bar + run controls (scenario selector, 1/2/5/10× speed, jump-before-attack checkbox, Start/Stop), top-down SVG simulator track view, schematic 2D tactical map, 4 live KPI tiles, Timestral quantile forecast chart, prominent Agent Proposal card, Confirmation Modal (`Esc`/outside-click/Cancel/Confirm with 401/403/409/410 handling), 3-step Execution card, 40-row ClickHouse Event log, and collapsed-by-default streaming Copilot drawer.
   - **Backtest (`/backtest`):** Side-by-side held-out REVIEW cards (`2.1.2`, `3.3.1`) with real `m3_out/final.csv` numbers and 5 s ClickHouse C/N0 charts, plus the complete 8-row tuning/holdout table (WATCH greyed as dropped) and methodology notes.
   - **Assurance Record (`/record`):** Run picker (`?run=` supported), per-run recorded settings/provenance (`run_config` audit event; older runs explicitly unrecorded), 5-stage vertical decision timeline per proposal, honest Real vs Simulated provenance panel, JSON Blob export (`forewarn-record-<run_id>.json`), and full ClickHouse event table.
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

The original five screenshots were captured by Playwright at `1440×1024` and inspected side-by-side against the Stitch PNGs:

- `m6_out/mission_control.png` vs `mission_control_png.png`: Matches the dark header, light `#F4F5F7` canvas, 60/40 split, KPI strip, forecast chart card, primary-bordered proposal card, 3-step execution card, and full-width event table. Differences are all intentional (second context-bar row for run controls, dark SVG simulator viewport instead of photo, collapsed copilot drawer at bottom-right so it never overlaps proposal evidence/buttons).
- `m6_out/approval_modal.png` vs `approval_confirmation_png.png`: Matches flat `#0E1622/75` scrim, centered 540 px card, warning pill, structured definition list, and Cancel/Confirm footer; adds live `ALERT EPISODE STATUS` row.
- `m6_out/backtest.png` vs `backtest_png.png`: Matches two-column held-out comparison cards and metric tiles; adds 6th tile (`Forecasts / Latency`), real 5 s C/N0 charts with `window` / `first alert` / `crossing` markers, and the full 8-row tuning+holdout table + notes card below.
- `m6_out/record.png` vs `assurance_record_png.png`: Matches 2/3 vertical 5-stage timeline + 1/3 provenance card; replaces static run ID with a run selector dropdown, updates header to append-only ClickHouse wording, and adds the full event table below.
- `m6_out/system.png`: No Stitch PNG existed for `/system`; follows the exact same card, typography, and spacing tokens. The independently retaken capture waits for `aria-current="page"` on the System tab.

## Independent Verification and Fixes (M6c)

Full evidence, baseline PASS/FAIL table, fixes with commits, and final re-verification table: [VERIFY_M6c.md](VERIFY_M6c.md).

- Confirmation holds `{kind, proposalId}`, displays the ID, and disables Confirm when the pinned proposal is no longer proposed. Opening a dialog resets its local state. Keyboard focus stays inside and returns to its opener on close.
- `/health` publishes consecutive-forecast, loss-of-signal and capture policy settings. The UI has no numeric policy fallbacks; unavailable health disables approval. Missing counters/fractions stay unknown.
- `POST /runs` appends a `run_config` system audit event. Assurance Record reads that run's settings, modes, model and allowed actions; older runs say "configuration not recorded". The heading is "Policy recorded for this run".
- Fake drone GPS error is unmeasured (em dash, no tactical offset, explicit note). Start is disabled while replay is running.
- Backtest cards use split/profile metadata. The header explicitly excludes the post-hoc loss-of-signal rule from the historical numbers; series failures show an error.
- E2E tests assert proposal-specific API events, a three-second pre-Confirm guard, numeric millisecond latencies, exact override linkage/dispatch counts, open-modal TTL/API 410, wrong-token 401, injected 409, incoming-proposal retargeting, external decisions, health outages, unknown data, and assistant-only Copilot response text.
- Every test owns a fresh stub/fake replay with cleanup. Traces/videos are disabled to avoid recording operator headers. Only idempotent audit/data reads retry ECONNRESET; decision mutations and whole tests are never retried.

## Test Results

- Baseline independently rerun: **30 backend tests passed**; original Playwright suite **9 passed, 0 failed, 0 skipped**, twice (3.3 m / 3.1 m). Several required safety assertions were absent, despite these passes.
- Final backend unit/API tests (exact requested Docker command): **32 passed** in 5.44 s; zero failed/skipped.
- Final frontend typecheck and production build: **pass**, all four routes; Docker frontend build also passes.
- Final Playwright: **17 passed, 0 failed, 0 skipped**, twice (2.5 m / 2.4 m), both exit 0.
- Stability: **PASS**, eleven healthy minute-by-minute samples from 10:55:10 to 11:05:10 Europe/Paris. `/health` 0.224 s; required endpoints HTTP 200; all four ClickHouse row/gap/no-observation counts preserved; deployed main.py hash matches workspace.
- Protected backend/drone files unchanged since ee9a438. Final private secret scan: 110 tracked/output/log/report files plus ZIP contents, zero token matches; Docker logs also clear. AirSim/SITL never started.

## Screenshots Saved (`m6_out/`, git-ignored)

All eight screenshots are generated by the committed E2E suite at a 1440 x 1024 viewport. The modal is a viewport capture; other captures are full-page. System is separately retaken after its active-tab attribute and final background color are verified.

- `mission_control_idle.png` - replay stopped, controls idle.
- `mission_control_live.png` - running replay with telemetry.
- `mission_control_pending.png` - pending proposal.
- `approval_modal.png` - open confirmation with pinned proposal ID.
- `mission_control.png` - mode observed and numeric execution latencies.
- `backtest.png` - held-out cards, recorded charts and qualified methodology.
- `record.png` - complete assurance timeline and recorded run policy/provenance.
- `system.png` - settled System tab highlighted.

## Known Gaps / Notes

- **Tailwind CSS v4 pinned to `4.1.18`:** Tailwind 4.2+ pulled in ESM-only `magic-string@1.x`, which fails under `require()` on host Node `v22.11.0`. Pinning `tailwindcss` and `@tailwindcss/postcss` to `4.1.18` ensures `npm run build` succeeds cleanly on both host Node 22.11 and Docker `node:22-alpine`.
- **Bridge-mode SVG trail:** Verified in `DRONE_MODE=fake` per M6 instructions (no AirSim/SITL started). Live NED trail rendering in `SimulatorViewport` activates automatically when `DRONE_MODE=bridge` returns `true_ned`/`reported_ned`.
- **Copilot & Langfuse:** With `MISTRAL_API_KEY` and `LANGFUSE_*` empty in `.env`, Copilot honestly displays `[copilot unavailable: …]` and proposal cards display `Langfuse tracing off`.

Final state: replay stopped; AGENT_MODE=stub, DRONE_MODE=fake; all services healthy; no restarts/OOM exits; temporary sleep-prevention leases released. Failed diagnostic runs and the host-suspension interruption are retained separately in VERIFY_M6c.md. No remaining failures.
