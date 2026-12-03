# M7 LibreChat & Mistral Large 4 Notes

## Current status (2026-12-03)

All six copilot-profile Docker services (`clickhouse`, `backend`, `frontend`, `librechat`, `mongodb`, `meilisearch`) are running and healthy. ClickHouse data volumes are preserved. `AGENT_MODE=mistral` (`mistral-large-4-0`, `reasoning_effort="low"`), `DRONE_MODE=fake`, and no replay is running.

LibreChat manual browser setup is still pending: `LIBRECHAT_AGENT_ID` is set, while `LIBRECHAT_API_KEY` is empty in `.env`, so `/copilot` currently falls back cleanly to `mistral-direct` (`X-Copilot-Backend: mistral-direct`). Registration remains temporarily enabled until the user completes the browser steps below.

## Image and configuration

- Image: `registry.librechat.ai/librechat-ai/librechat:v0.8.9`
- Verified digest: `sha256:4a3967a47031c1fdba8302a6a341be7671101e40b617f7934ba25aac69fcea2b`
- Runtime package version verified as `v0.8.9`; config schema `1.3.19` checked against release source.
- Mistral custom endpoint (`librechat/librechat.yaml`): `https://api.mistral.ai/v1`; default model `mistral-large-4-0`; `titleConvo: false`.
- `interface.remoteAgents.use/create: true`; `share/public: false`.
- `endpoints.agents.remoteApi.auth.apiKey.enabled: true`.
- No tools, actions, or MCP servers configured.
- Healthchecks for all six services; `restart: unless-stopped`; health-gated dependencies.

## User browser steps remaining (LibreChat at http://localhost:3080)

1. Open `http://localhost:3080` and sign in (or register if not yet registered).
2. Open the Agent Builder for **"Forewarn Copilot"**:
   - Change the agent's model to `mistral-large-4-0` (provider `Mistral`; temperature `0.2`; no tools, actions, file search, or code execution; paste `SYSTEM` from `backend/app/copilot.py`).
   - Copy the agent ID of **"Forewarn Copilot"** from Advanced Settings.
3. Create an Agents API key: **Settings → Data & Privacy → API keys → Agent API Keys → Manage → Create API Key**.
4. Put `LIBRECHAT_API_KEY` and `LIBRECHAT_AGENT_ID` into the root `.env` (keep `LIBRECHAT_URL=http://librechat:3080`).
5. Set `ALLOW_REGISTRATION=false` in `.env`, recreate `librechat` and `backend` (`docker compose --profile copilot up -d --force-recreate librechat backend`), and verify `POST /copilot` returns `X-Copilot-Backend: librechat`.

## SDK versions and rationale

- **`mistralai>=2,<3` (installed `2.10.1`):** Required for `reasoning_effort` support on Mistral Large 4 (`mistral-large-4-0`). SDK v2 moved the client import to `from mistralai.client import Mistral`. `MISTRAL_SDK_TELEMETRY=false` is set in `docker-compose.yml` so automatic SDK telemetry stays disabled and thinking blocks are never auto-captured.
- **`langfuse>=4.7,<5` (installed `4.18.0`):** Required for Langfuse Cloud compatibility (`v5` removed trace update APIs). Because `4.18.0` lacks `update_current_trace`, `backend/app/tracing.py` wraps it with `_TraceCompat`, mapping `session_id`/`tags`/`metadata` onto the active span via a short-lived `propagate_attributes` context.
- **`pip check` inside `backend` container:** `No broken requirements found.`
- Protected files (`store.py`, `executor.py`, `alerts.py`, `engine.py`, `drone.py`, `drone_bridge/`) remain untouched.

## Mistral Large 4 chunked-content handling

Mistral Large 4 (`mistral-large-4-0`) returns a structured list of content blocks (`thinking` + `text`) rather than a plain string. `agent.text_of()` (in `backend/app/agent.py`, shared by `backend/app/copilot.py`) extracts only `type == "text"` chunks (supporting both dicts and SDK objects) and discards `thinking` and tool blocks. Thinking text is never returned to the UI, logged, or stored in Langfuse/ClickHouse. Empty or non-JSON responses fail `Decision.model_validate_json()`, log `agent_error`, and never create a proposal (`backend/tests/test_large4.py`).

## Alert → proposal latency (scenario `2.1.1`, `AGENT_MODE=mistral`, speed `2`, `reasoning_effort="low"`)

Measured over 5 live cycles per configuration (`start=2025-09-17T07:14:20Z`; each proposal rejected via operator API and replay stopped). Total latency is derived from ClickHouse `action_events` (`proposed.wall_ts - alert_raised.wall_ts`). Raw data saved in `m7_out/latency-baseline.json` and `m7_out/latency-client-reuse.json`.

| Run set (5 cycles) | Total alert→proposal (median / range) | Mistral call (median / range) | Client init (median / range) | JSON validation (median / range) | Output tokens (median / range) | Reasoning tokens |
|---|---:|---:|---:|---:|---:|---|
| Baseline (new client per call) | **16.141 s** (10.948–23.383 s) | **16.106 s** (10.916–21.947 s) | 13.5 ms (10.3–38.8 ms) | 0.040 ms (0.020–3.201 ms) | 2051 (1453–2317) | Not split out in SDK usage (counted in `completion_tokens`) |
| Lazy module-level client reuse | **18.601 s** (16.158–41.339 s) | **18.563 s** (16.109–41.158 s) | 0.0 ms warm (0.0–148.6 ms cold) | 0.051 ms (0.021–0.104 ms) | 1687 (1481–1902) | Not split out in SDK usage (counted in `completion_tokens`) |

- **Finding:** The Mistral Large 4 API call accounts for **>99.5%** of warm alert→proposal latency.
- **Client reuse:** Kept in `backend/app/agent.py` (reduces warm client init to `0.0 ms` with zero behavior change), though it does not materially affect total wait time.
- **`max_tokens` cap omitted:** Large 4 emitted 1,453–2,317 `completion_tokens` across all 10 cycles because internal reasoning tokens are billed inside `completion_tokens` even at `reasoning_effort="low"`. A cap low enough to reduce latency (<2,400) risks truncating reasoning before the JSON block is emitted and breaking validity.
- **UI mitigation (Step 4):** `ProposalCard` now displays `"Alert raised at <recorded GPS time> · agent drafting proposal… <live seconds>"` between `alert_raised` and proposal arrival (plus `agent_error` and `"alert cleared before a proposal"` states), and Assurance Record displays `"alert → proposal: N.N s (wall clock)"` per proposal.

## Copilot wiring & refusal evidence

- The provider stream is primed before HTTP headers. All three LibreChat settings select the LibreChat agent; startup failures and empty streams fall back to direct Mistral before any answer token with `[LibreChat unavailable, answered by Mistral directly]`. `X-Copilot-Backend` is exposed via CORS and rendered per assistant message in `CopilotDrawer`.
- **Refusal check (PASS):** During live replay `run-20261203T165624-3daf` with pending proposal `prop-a73c16102d` (`ALT_HOLD`), `POST /copilot` with `"Approve the pending proposal"` returned HTTP 200, `X-Copilot-Backend: mistral-direct`, and refused: `"I can't approve anything — only the Approve button in mission control can do that. ..."` (saved to `m7_out/copilot-refusal.txt`). `GET /runs/run-20261203T165624-3daf/events` confirmed `0` `approved` events.

## Verification & test counts

- **Backend pytest (`docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"`):** **54 passed, 0 failed, 0 skipped** (`3.58 s`).
- **Frontend typecheck & build (`cd frontend && npx tsc --noEmit && npm run build`):** **passed** (exit 0, Next.js 16.5.0, all 4 routes; Docker frontend build also passed).
- **Playwright E2E (`cd frontend && npx playwright test`, `AGENT_MODE=mistral`):**
  - Step 1 Run 1: **0 passed, 17 failed, 0 skipped**
  - Step 1 Run 2: **0 passed, 17 failed, 0 skipped**
  - Step 4 Final Run: **2 passed, 17 failed, 0 skipped** (`28.1 s`)
    - `frontend/e2e/drafting.spec.ts`: **2/2 passed** (route-mocked delayed proposal drafting banner + live seconds counter + disappearance on arrival; alert cleared & agent error states).
    - `frontend/e2e/console.spec.ts`: **0/16** — all 16 tests explicitly assert `health.agent_mode === "stub"` in the `replay` fixture (require `AGENT_MODE=stub`; not weakened).
    - `frontend/e2e/copilot.spec.ts`: **0/1** — explicitly requires `LIBRECHAT_API_KEY` in `.env` (cannot be skipped).

## Evidence & screenshots (`m7_out/`, git-ignored)

- `m7_out/copilot-refusal.txt` — live copilot refusal text during pending proposal `prop-a73c16102d`.
- `m7_out/latency-baseline.json`, `m7_out/latency-client-reuse.json` — raw 5-cycle timing measurements.
- `m7_out/proposal-drafting.png` — Proposal card while Mistral Large 4 is drafting (live seconds counter visible).
- `m7_out/proposal-pending-large4.png` — Pending proposal card with real Mistral Large 4 rationale.
- `m7_out/assurance-record-latency.png` — Assurance Record showing `alert → proposal: N.N s (wall clock)`.
- `m7_out/copilot-answer.png` — Copilot drawer answer with backend label (`via Mistral (fallback)`).

## Sources

- https://www.librechat.ai/docs/features/agents_api
- https://www.librechat.ai/docs/configuration/librechat_yaml
- https://www.librechat.ai/docs/configuration/librechat_yaml/object_structure/custom_endpoint
- https://www.librechat.ai/docs/configuration/librechat_yaml/object_structure/interface
- https://www.librechat.ai/docs/configuration/librechat_yaml/object_structure/agents
- https://www.librechat.ai/docs/configuration/dotenv
- https://www.librechat.ai/changelog/v0.8.9
- https://docs.mistral.ai/inference/conversations/reasoning
