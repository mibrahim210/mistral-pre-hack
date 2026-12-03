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
