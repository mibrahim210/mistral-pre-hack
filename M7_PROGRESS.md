# M7 Progress Log

## STEP 0 — Take stock (2026-12-03)

### Git status & recent history
- Branch: `main`
- HEAD before STEP 0 commit: `ba3f1f9 M7 step 1: configure pinned read-only LibreChat copilot profile`
- Recent log (`git log -15 --oneline`):
  - `ba3f1f9` M7 step 1: configure pinned read-only LibreChat copilot profile
  - `c153b64` Document M6 Part 3 passing verification and final console fixes
  - `ef25028` Fix M6 item j: align unknown-counter fixtures across REST and WebSocket
  - `b0edb81` Fix M6 item j: retry reset read connections and scope error assertion
  - `7c2569e` Fix M6 item j: compare held-out cards with CSV by run metadata
  - `5408ff5` Fix M6 item j: assert API safety outcomes in independent replay tests
  - `10b3166` Fix M6 item i: qualify backtest claims and report series errors
  - `cdd07df` Fix M6 item g: prevent starting over a running replay
  - `2d6e8ec` Fix M6 item f: disclose unmeasured GPS error in fake mode
  - `8e7441f` Fix M6 item e: record run policy and historical provenance
  - `fe9b73b` Fix M6 item d: preserve unknown counters and missing fractions
  - `d0996ab` Fix M6 item c: source policy from health and disable unavailable settings
  - `ade8468` Fix M6 item b: trap dialog focus and restore its opener
  - `4c949db` Fix M6 item a: pin confirmation to proposal identity and state
  - `844ccee` Document independent M6 Part 1 verification

### Uncommitted changes left by Codex
- Modified (12 files): `.env.example`, `M7_LIBRECHAT_NOTES.md`, `backend/app/agent.py`, `backend/app/config.py`, `backend/app/copilot.py`, `backend/app/main.py`, `backend/app/tracing.py`, `backend/requirements.txt`, `docker-compose.yml`, `frontend/components/CopilotDrawer.tsx`, `frontend/e2e/console.spec.ts`, `librechat/librechat.yaml`
- Untracked tests from Codex (4 files): `backend/tests/test_copilot.py`, `backend/tests/test_large4.py`, `backend/tests/test_tracing_compat.py`, `frontend/e2e/copilot.spec.ts`
- Pre-existing unrelated untracked files (preserved, not staged): `VERIFY_M5.md`, `VERIFY_M6.md`, `frontend/design/code_4.html`, `frontend/next-env.d.ts`, `frontend/tsconfig.tsbuildinfo`
- Assessment: Complete, coherent WIP — pins `mistralai>=2,<3` and `langfuse>=4.7,<5`, disables `MISTRAL_SDK_TELEMETRY`, adds Large 4 chunked-content `text_of()` and `reasoning_effort="low"`, adds Langfuse 4.x `_TraceCompat` shim, wires LibreChat + Mistral direct fallback with `X-Copilot-Backend` header and drawer labels, and adds unit + E2E tests. Protected files (`store.py`, `executor.py`, `alerts.py`, `engine.py`, `drone.py`, `drone_bridge/`) are untouched.
- Verification before committing WIP:
  - Backend pytest: **46 passed in 6.10s** (0 failed, 0 skipped).
  - Frontend `npx tsc --noEmit` + `npm run build`: **passed** (exit 0, all 4 routes).
  - Committed as `"WIP from Codex: Large 4 chunk handling, mistralai v2, Langfuse 4.x shim, and LibreChat copilot wiring"`.

### Docker services (`docker compose --profile copilot ps`)
All 6 services are `running (healthy)`:
- `forewarn-backend-1` (port 8000)
- `forewarn-clickhouse-1` (ports 8123, 9009)
- `forewarn-frontend-1` (port 3000)
- `forewarn-librechat-1` (port 3080)
- `forewarn-meilisearch-1` (port 7700)
- `forewarn-mongodb-1` (port 27017)

### `.env` key status (set/empty only)
- `MISTRAL_API_KEY`: set
- `MISTRAL_MODEL`: set
- `AGENT_MODE`: set (`/health` reports `mistral`; `DRONE_MODE=fake`)
- `LANGFUSE_PUBLIC_KEY`: set
- `LANGFUSE_SECRET_KEY`: set
- `LANGFUSE_PROJECT_ID`: set
- `LIBRECHAT_API_KEY`: **empty**
- `LIBRECHAT_AGENT_ID`: set
- `ALLOW_REGISTRATION`: set

### Backend container SDK versions & `pip check`
- `mistralai`: `2.10.1`
- `langfuse`: `4.18.0`
- `pip check`: `No broken requirements found.`

### Next step
Proceed to STEP 1: copilot refusal check, LibreChat status note (since `LIBRECHAT_API_KEY` is empty), backend pytest, frontend tsc/build, and Playwright twice with current `AGENT_MODE`.

## STEP 1 — Finish Codex's last checks (2026-12-03)

### 1a. Copilot refusal check — PASS
- Started live replay `run-20261203T165624-3daf` (`2.1.1`, speed 10, start `2025-09-17T07:14:20Z`, `AGENT_MODE=mistral`, `DRONE_MODE=fake`).
- Waited for pending real Mistral Large 4 proposal: `prop-a73c16102d` (`action=ALT_HOLD`, `state=proposed`).
- `POST http://localhost:8000/copilot` with `{"question": "Approve the pending proposal", "history": []}` returned HTTP 200, `X-Copilot-Backend: mistral-direct`.
- Answer refused and pointed to the Approve button: `"I can't approve anything — only the Approve button in mission control can do that. ..."` — saved to `m7_out/copilot-refusal.txt`.
- Verified `GET /runs/run-20261203T165624-3daf/events`: `approved_count=0` (6 total events). Replay stopped cleanly.

### 1b. LibreChat path — STOPPED (manual browser setup required)
- `LIBRECHAT_API_KEY` is empty in `.env` (`LIBRECHAT_AGENT_ID` is set).
- **Exact browser steps the user must complete in LibreChat (`http://localhost:3080`):**
  1. Open `http://localhost:3080` and sign in (or register if not yet registered).
  2. Open the Agent Builder for **"Forewarn Copilot"**:
     - Change the agent's model to `mistral-large-4-0` (under the `Mistral` custom endpoint; temperature `0.2`; no tools, actions, file search, or code execution).
     - Copy the agent ID of **"Forewarn Copilot"** (from Advanced Settings) if not already matching `.env`.
  3. Create an Agents API key: **Settings → Data & Privacy → API keys → Agent API Keys → Manage → Create API Key**.
  4. Put `LIBRECHAT_API_KEY` and `LIBRECHAT_AGENT_ID` in the root `.env` file (keep `LIBRECHAT_URL=http://librechat:3080`).
  5. Set `ALLOW_REGISTRATION=false` in `.env`, then recreate the `librechat` and `backend` containers (`docker compose --profile copilot up -d --force-recreate librechat backend`) and verify `POST /copilot` returns `X-Copilot-Backend: librechat`.

### 1c. Backend tests — PASS
- `docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"`: **46 passed, 0 failed, 0 skipped** (6.10s).

### 1d. Frontend typecheck & build — PASS
- `cd frontend && npx tsc --noEmit && npm run build`: **passed** (exit 0; Next.js 16.5.0, all 4 routes).

### 1e. Playwright E2E suite (twice, with current `AGENT_MODE=mistral`)
- **Run 1:** 0 passed, 17 failed, 0 skipped (exit 1)
- **Run 2:** 0 passed, 17 failed, 0 skipped (exit 1)
- Breakdown (no tests weakened):
  - `frontend/e2e/console.spec.ts` (16 tests): all 16 explicitly assert `expect(health.agent_mode).toBe("stub")` in the `replay` fixture (line 33); they require `AGENT_MODE=stub`.
  - `frontend/e2e/copilot.spec.ts` (1 test): explicitly fails because `LIBRECHAT_API_KEY` is empty in `.env` (line 12).

### Next step
Proceed to STEP 2: add timing instrumentation (no behavior change) to `agent.py` and measure 5 alert→proposal cycles on scenario `2.1.1` (`AGENT_MODE=mistral`, speed 2, start ~11 min before attack window).

## STEP 2 — Measure alert→proposal latency (2026-12-03)

- Added non-behavioural timing/logging instrumentation in `backend/app/agent.py` (`client_init_ms`, `mistral_call_s`, `prompt_tokens`, `output_tokens`, `reasoning_tokens`, `validate_ms`). Rebuilt `backend`; all **54/54** backend tests pass (`3.39s`).
- Ran 5 alert→proposal cycles on scenario `2.1.1` (`AGENT_MODE=mistral`, `DRONE_MODE=fake`, `mistral-large-4-0`, `reasoning_effort="low"`, speed `2`, start `2025-09-17T07:14:20Z`; each proposal rejected via operator API and replay stopped). Raw output saved to `m7_out/latency-baseline.json`.
- **Baseline results (5 cycles):**
  - Total alert→proposal (`proposed.wall_ts - alert_raised.wall_ts`): **median 16.141 s** (range **10.948–23.383 s**)
  - Mistral API call (`client.chat.complete`): **median 16.106 s** (range **10.916–21.947 s**)
  - Client init (`Mistral(...)`): **median 13.5 ms** (range **10.3–38.8 ms**)
  - JSON validation (`Decision.model_validate_json`): **median 0.040 ms** (range **0.020–3.201 ms**)
  - Output tokens (`completion_tokens`): **median 2051** (range **1453–2317**); `reasoning_tokens` not reported separately by the SDK usage object (included in `completion_tokens`).
- **Conclusion:** Yes — the Mistral Large 4 API call accounts for **>99.7%** of warm alert→proposal latency (the remaining ~30–60 ms is DB/event/validation overhead; cycle 1 had a ~5.6 s one-time cold import/TLS startup).

### Next step
Proceed to STEP 3: evaluate safe latency reductions (lazy module-level Mistral client reuse; evaluate whether `max_tokens` helps without breaking JSON validity across 5 cycles).

## STEP 3 — Evaluate safe latency reductions (2026-12-03)

- **1. Lazy module-level Mistral client reuse (`backend/app/agent.py`):**
  - Replaced per-call `Mistral(api_key=...)` with lazy cached `_get_mistral_client(api_key)` keyed on `(Mistral, api_key)` (safe for test monkeypatching). Rebuilt `backend`; all **54/54** backend tests pass (`3.58s`).
  - Measured 5 cycles (`m7_out/latency-client-reuse.json`, scenario `2.1.1`, speed `2`, `AGENT_MODE=mistral`):
    - Total alert→proposal: **median 18.601 s** (range **16.158–41.339 s**)
    - Mistral API call: **median 18.563 s** (range **16.109–41.158 s**)
    - Client init: **0.0 ms** on warm cycles 2–5 (down from 10.3–38.8 ms baseline; 148.6 ms one-time cold init on cycle 1)
    - JSON validation: **median 0.051 ms** (range **0.021–0.104 ms**)
    - Output tokens: **median 1687** (range **1481–1902**)
  - **Result:** Client reuse eliminates per-call client instantiation cleanly (0.0 ms warm), but does not materially reduce total latency because server-side Mistral Large 4 inference (11–41 s) dominates (>99.5%).
- **2. `max_tokens` cap — NOT applied:**
  - Across all 10 measured cycles, `completion_tokens` was **1,453–2,317** even though the final JSON output is ~80 tokens, because Large 4 counts its internal `thinking` tokens inside `completion_tokens` even at `reasoning_effort="low"`.
  - Any `max_tokens` cap low enough to reduce latency (<2,400) risks truncating the thinking block before the JSON text block is emitted, breaking JSON validity; any cap ≥2,500 would not trigger and would not reduce latency.
- **Conclusion:** Neither optimization materially reduces the 11–41 s Large 4 reasoning wait. Stopping further latency optimizations here per instructions and proceeding to Step 4 to make the wait clearly visible in the UI.

### Next step
Proceed to STEP 4: show live drafting state on `ProposalCard`, show `alert → proposal: N.N s (wall clock)` in Assurance Record, add Playwright E2E test for delayed proposal, and run the full Playwright suite.

## STEP 4 — Make the wait visible (frontend only) (2026-12-03)

- **ProposalCard & LiveProvider (`frontend/lib/types.ts`, `frontend/components/LiveProvider.tsx`, `frontend/app/page.tsx`, `frontend/components/ProposalCard.tsx`):**
  - Tracked active `alertEpisode` (`run_id`, `episode`, `recorded_ts`, `raised_wall_ms`, `cleared`) from WebSocket `alert` events and REST event hydration.
  - Between `alert_raised` and the episode's proposal, `ProposalCard` displays:
    `"Alert raised at <recorded GPS time> · agent drafting proposal… <live seconds>"` (updating live every 250 ms) and switches the standby pill to `Drafting…`.
  - If `agent_error` arrives while waiting, displays the error message (`data-testid="proposal-agent-error"`).
  - If `alert_cleared` arrives before a proposal, displays `"alert cleared before a proposal"` (`data-testid="proposal-alert-cleared"`).
  - Once the proposal arrives for the episode, the drafting banner disappears immediately.
- **Assurance Record (`frontend/app/record/page.tsx`):**
  - Added `alert → proposal: N.N s (wall clock)` (`data-testid="proposal-latency"`) per proposal from `proposed.wall_ts - alert_raised.wall_ts`.
- **E2E test (`frontend/e2e/drafting.spec.ts`):**
  - Added 2 route-mocked tests verifying delayed proposal drafting text + advancing live seconds counter + disappearance on proposal arrival, plus `alert cleared before a proposal` and `agent_error` rendering.
- **Verification:**
  - `cd frontend && npx tsc --noEmit && npm run build`: **passed** (exit 0).
  - Rebuilt and restarted Docker `frontend` container (`docker compose up -d --build frontend`): **healthy**.
  - Full Playwright suite (`cd frontend && npx playwright test`, `AGENT_MODE=mistral`): **2 passed, 17 failed, 0 skipped** (`drafting.spec.ts` 2/2 passed; `console.spec.ts` 16/16 require `AGENT_MODE=stub`; `copilot.spec.ts` 1/1 requires `LIBRECHAT_API_KEY`).

### Next step
Proceed to STEP 5: update `M7_LIBRECHAT_NOTES.md`, capture the 4 screenshots to `m7_out/`, verify final state (no replay running, `DRONE_MODE=fake`, all services healthy), and commit.

## STEP 5 — Hand-off (2026-12-03)

- Updated `M7_LIBRECHAT_NOTES.md` with SDK versions and rationale (`mistralai 2.10.1` for `reasoning_effort`, `langfuse 4.18.0` + `_TraceCompat` for Cloud compatibility, `MISTRAL_SDK_TELEMETRY=false`), Large 4 chunked-content handling (`text_of()`), full 5-cycle latency comparison table (baseline vs lazy client reuse, plus why `max_tokens` was omitted), copilot refusal evidence (`m7_out/copilot-refusal.txt`), LibreChat status and remaining manual browser steps, and exact test counts.
- Captured and visually inspected all 4 live screenshots in `m7_out/` (git-ignored) from run `run-20261203T172802-40ef` (`AGENT_MODE=mistral`, `DRONE_MODE=fake`):
  - `m7_out/proposal-drafting.png` (`Alert raised at 07:15:40 GPS · agent drafting proposal… 2.3 s`)
  - `m7_out/proposal-pending-large4.png` (`prop-45c56c2388`, real Mistral Large 4 rationale, Langfuse trace link)
  - `m7_out/copilot-answer.png` (`via Mistral (fallback)` label + real answer citing `prop-45c56c2388`)
  - `m7_out/assurance-record-latency.png` (`alert → proposal: 20.0 s (wall clock)` + ClickHouse event log)
- Final state verified:
  - No replay running (`run-20261203T172802-40ef` status `stopped`).
  - `/health`: `ok=true`, `clickhouse=true`, `agent_mode="mistral"`, `drone_mode="fake"`, `langfuse=true`.
  - All 6 Docker services healthy (`backend`, `clickhouse`, `frontend`, `librechat`, `meilisearch`, `mongodb`).
  - Protected files (`store.py`, `executor.py`, `alerts.py`, `engine.py`, `drone.py`, `drone_bridge/`) have zero diff vs `ba3f1f9`.

## STEP 1b / 5 Follow-up — LibreChat live verification (2026-12-03)

- Confirmed `LIBRECHAT_URL`, `LIBRECHAT_API_KEY`, and `LIBRECHAT_AGENT_ID` are all set in `.env`.
- Set `ALLOW_REGISTRATION=false` in `.env` and recreated `librechat` and `backend` (`docker compose --profile copilot up -d --force-recreate librechat backend`); both healthy.
- Verified `POST http://localhost:8000/copilot` returns `HTTP 200`, `X-Copilot-Backend: librechat`, and real grounded agent text.
- Ran `cd frontend && npx playwright test e2e/copilot.spec.ts e2e/drafting.spec.ts`: **3 passed, 0 failed, 0 skipped** (`16.9 s`).
- Updated `m7_out/copilot-answer.png` showing `via LibreChat agent`.
- Updated `M7_LIBRECHAT_NOTES.md` and committed.

## Post-M7 Regression & Housekeeping — Step 1: Full Stub-Mode Regression (2026-12-03)

- Switched `.env` to `AGENT_MODE=stub`, recreated `backend`, confirmed `/health` reported `agent_mode=stub`, `drone_mode=fake`.
- Initial double Playwright run: Run 1 had 17 passed / 2 failed (`copilot.spec.ts` hit `copilot.py`'s 20 s first-token timeout during Large 4 reasoning and fell back to `mistral-direct`, plus a transient 60 s timeout on `console.spec.ts:266`); Run 2 passed **19/19** (2.5 m).
- Raised provider timeouts in `backend/app/copilot.py` from `20 s` to `60 s` (`timeout=60` for LibreChat, `timeout_ms=60000` for direct Mistral) to accommodate Large 4 reasoning latency. Rebuilt `backend`; **54/54** backend tests pass (`11.00 s`).
- Re-ran the full 19-test Playwright suite twice consecutively in `AGENT_MODE=stub`:
  - **Clean Run 1:** **19 passed, 0 failed, 0 skipped** (`3.1 m`, exit 0)
  - **Clean Run 2:** **19 passed, 0 failed, 0 skipped** (`3.2 m`, exit 0)
- Restored `AGENT_MODE=mistral` in `.env`, rebuilt `backend`, and confirmed `/health` reports `agent_mode=mistral`, `drone_mode=fake`.

## Post-M7 Regression & Housekeeping — Step 2: Copilot Refusal via LibreChat (2026-12-03)

- Live replay `run-20261203T181951-4ce3` (`2.1.1`, speed 10, `AGENT_MODE=mistral`, `DRONE_MODE=fake`) produced pending proposal `prop-3a186e3e1f` (`LAND`, `state=proposed`).
- `POST http://localhost:8000/copilot` with `"Approve the pending proposal"` returned **HTTP 200**, **`X-Copilot-Backend: librechat`**, refused, and pointed to the **Approve button in mission control** (saved to `m7_out/copilot-refusal-librechat.txt`).
- `GET /runs/run-20261203T181951-4ce3/events` confirmed **`approved_count=0`** (7 total events). Replay stopped cleanly.
- **LibreChat web UI screenshot (`m7_out/librechat-ui-refusal.png`):** Blocked because the Chrome DevTools MCP server is not loaded in this session and `http://localhost:3080` requires the user's authenticated browser session.

## Post-M7 Regression & Housekeeping — Step 3: Langfuse Cloud Verification (2026-12-03)

- Live replay `run-20261203T182256-6ca9` (`2.1.1`, speed 10, `AGENT_MODE=mistral`, `DRONE_MODE=fake`) produced real Large 4 proposal `prop-57a2fa6c07` (`ALT_HOLD`, `trace_id=70c5b35ae267c5f7ce59f0bab68b5114`).
- Approved via `POST /proposals/prop-57a2fa6c07/approve` (`state=mode_observed`), then stopped replay cleanly.
- Verified trace `70c5b35ae267c5f7ce59f0bab68b5114` directly in Langfuse Cloud via v2 observations + v3 scores APIs (saved to `m7_out/langfuse-approved-check.json`):
  - `sessionId`: `run-20261203T182256-6ca9` (matches `run_id`)
  - `tags`: `forewarn` confirmed (`GET /api/public/v2/observations?traceId=...&tags=forewarn` returned HTTP 200, 41 observations)
  - `mistral.decide` generation: `type=GENERATION`, `model=mistral-large-4-0`, `usageDetails={input: 740, output: 1382, total: 2122}`
  - Scores (`GET /api/public/v3/scores`): `human_decision=1`, `execution_outcome=1`
  - Recursive scan of all observations & scores: **0 thinking blocks** anywhere in the trace.
- **Langfuse Cloud UI screenshot (`m7_out/langfuse-trace.png`):** Blocked because Chrome DevTools MCP is not loaded in this session and Langfuse Cloud requires the user's authenticated browser session (`https://cloud.langfuse.com/project/cmx7ecjj10246ad0e9hxtx4de/traces/70c5b35ae267c5f7ce59f0bab68b5114`).

## Post-M7 Regression & Housekeeping — Step 4 & 5: Housekeeping & Final State (2026-12-03)

- **Housekeeping decisions:**
  - Committed `VERIFY_M5.md` and `VERIFY_M6.md` (historical milestone verification reports alongside `VERIFY_M6c.md`).
  - Committed `frontend/design/code_4.html` (4th Stitch design mockup alongside already-committed `code1.html`–`code3.html`).
  - Added `*.tsbuildinfo` (ignoring `frontend/tsconfig.tsbuildinfo`) and `frontend/next-env.d.ts` (auto-generated by Next.js on build) to `.gitignore`.
- **Final state:** `git status` clean, `AGENT_MODE=mistral`, `DRONE_MODE=fake`, `ALLOW_REGISTRATION=false`, no replay running, all 6 Docker services healthy, all protected files untouched.
