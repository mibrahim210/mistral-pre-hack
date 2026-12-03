# M7 LibreChat notes

## Current status (2026-12-03)

Step 1 is complete (commit ba3f1f9). Backend wiring and drawer labels are implemented and built. The browser setup is incomplete: LIBRECHAT_AGENT_ID is set; LIBRECHAT_API_KEY is empty. The user must put the API key directly in the ignored root .env, then reply done. Registration remains temporarily enabled until that checkpoint.

All six copilot-profile services passed healthchecks. ClickHouse queries pass; data volumes were preserved. DRONE_MODE remains fake. The console safety suite used stub proposals temporarily; normal operation is restored to AGENT_MODE=mistral after testing.

## Image and configuration

- Image: registry.librechat.ai/librechat-ai/librechat:v0.8.9
- Verified digest: sha256:4a3967a47031c1fdba8302a6a341be7671101e40b617f7934ba25aac69fcea2b
- Runtime package version verified as v0.8.9; config schema 1.3.19 checked against release source.
- Mistral custom endpoint: https://api.mistral.ai/v1; default mistral-large-latest; titleConvo false.
- interface.remoteAgents.use/create true; share/public false.
- endpoints.agents.remoteApi.auth.apiKey.enabled true replaces obsolete remoteApi.enabled.
- No tools, actions or MCP servers configured. Agent-builder verification remains pending.
- Healthchecks for all six services; restart unless-stopped; health-gated dependencies.

Environment names checked/added: CREDS_KEY, CREDS_IV, JWT_SECRET, JWT_REFRESH_SECRET, MEILI_MASTER_KEY, DOMAIN_CLIENT, DOMAIN_SERVER, ALLOW_REGISTRATION, ALLOW_EMAIL_LOGIN, DEBUG_LOGGING, DEBUG_CONSOLE. Missing infrastructure secrets were generated privately using .NET RandomNumberGenerator. No secret values were committed. LANGFUSE_PROJECT_ID was discovered from the single project associated with the existing keys so the console trace link can be rendered.

## User browser steps

1. Open http://localhost:3080 and register an account.
2. Create Forewarn Copilot: provider Mistral; model mistral-large-latest; temperature 0.2. No tools, actions, file search, or code execution. Paste SYSTEM from backend/app/copilot.py.
3. Save and copy the agent ID from Advanced Settings (ID received and saved).
4. Settings > Data & Privacy > API keys > Agent API Keys > Manage > Create API Key.
5. Put LIBRECHAT_API_KEY into .env privately; keep LIBRECHAT_URL=http://librechat:3080.
6. Reply done. Then disable ALLOW_REGISTRATION and recreate LibreChat.

## Copilot wiring

The provider stream is primed before HTTP headers. All three LibreChat settings select the agent; startup failures and empty streams fall back to direct Mistral before any answer token. Fallback responses carry [LibreChat unavailable, answered by Mistral directly]. After a LibreChat token, errors are sanitized without switching providers. Both-provider startup failures return HTTP 503. Backend selection is logged without question/content/credentials and recorded in span metadata. X-Copilot-Backend is exposed through CORS on /copilot. Each drawer answer has its own provider label. Client-supplied system messages and tool-call fields are discarded. Structured text chunks are normalized; thinking/tool blocks are excluded.

## Approved dependency pins and tracing shim

- mistralai>=1.9,<2: mistralai v2 moved the import to mistralai.client. Installed version: 1.12.4. Existing root Mistral imports are preserved.
- langfuse>=4.7,<5: v5 removed update_current_trace; user requires SDK 4.x rather than v3. Installed version: 4.18.0.
- pip check: No broken requirements found. No timestral or Langfuse dependency conflict with Mistral 1.x.
- Langfuse 4.18.0 also lacks update_current_trace. With explicit user approval, tracing.py now wraps clients lacking that method. The shim maps session_id/tags/metadata onto the active span via a short-lived propagate_attributes context and delegates all other calls unchanged. It avoids leaving context active for unrelated work. Initialization failures no longer print exception text.
- engine.py, agent.py, store.py, executor.py, alerts.py, drone.py and drone_bridge were not modified.

## Verification results

- Backend tests: 46 passed in 3.39 seconds against pinned SDKs (before a final equivalent generator-prefix cleanup). No deprecation warnings reported by pytest.
- Frontend typecheck passed; backend and frontend production builds passed.
- Full Playwright suite: 16 passed, 1 failed, 0 skipped (3.7 minutes). The live LibreChat test fails explicitly because LIBRECHAT_API_KEY is empty; it cannot silently skip or pass on an unavailable message. Its fixture is independent of stub proposal tests and checks real answer content, label, and header.
- Deployed /copilot returned HTTP 200, backend mistral-direct, CORS-exposed X-Copilot-Backend, and real Mistral text.
- Langfuse Cloud observations confirm copilot backend=mistral-direct and status=complete.
- Root forecast-breach-run trace for attempted real replay run-20261203T162252-4763: session matches run ID; tags forewarn and forecast. Trace 1d0f19d67f19144113599f999edda546 includes mistral.decide generation, model mistral-large-latest, usage input 738/output 2946/total 3684, and Timestral forecast spans.
- The 2x real replay produced no proposal: Large 4 returned a structured content list, while the protected agent passes content directly to Decision.model_validate_json, which requires a JSON string. No real proposal was approved. User decision requested for configuration-only MISTRAL_MODEL=mistral-large-2512 while LibreChat stays on latest. No protected-file workaround was attempted.
- One inspection accidentally printed SDK-added public-key metadata in tool output. Subsequent queries whitelist only required backend/status/trace/model/usage fields; no key values are recorded in these notes or evidence files.

## Screenshots and remaining checks

Evidence directory m7_out is git-ignored. Initial health and memory snapshots: health.json, memory.txt. Real direct response: direct-response.json. Playwright console screenshots are in ignored m6_out; they show deterministic stub proposals, not successful real-Mistral evidence.

Real proposal screenshots, approval scores, LibreChat builder screenshot, LibreChat models/API/answer verification, no-approval copilot check, and stopped-container fallback remain pending. Both browser automation runtimes failed initialization with failed to write kernel assets (OS error 3); this blocks authenticated LibreChat/Langfuse screenshots. A direct drawer screenshot check also needs diagnosis/retry; no success is claimed.

## Memory and storage

Docker stats sampled once returned 0B / 0B for all six services; cgroup memory counters were unavailable. Usable per-container memory accounting could not be recorded. CPU and raw readings are in memory.txt.

With user approval, docker builder prune -f reclaimed 4.28 GB internally without removing images, containers or volumes. Earlier 0.15 GiB host free-space reading was transient; subsequent check showed 2.13 GiB, then about 2.02 GiB during rebuild. No volumes were removed.

## Sources

- https://www.librechat.ai/docs/features/agents_api
- https://www.librechat.ai/docs/configuration/librechat_yaml
- https://www.librechat.ai/docs/configuration/librechat_yaml/object_structure/custom_endpoint
- https://www.librechat.ai/docs/configuration/librechat_yaml/object_structure/interface
- https://www.librechat.ai/docs/configuration/librechat_yaml/object_structure/agents
- https://www.librechat.ai/docs/configuration/dotenv
- https://www.librechat.ai/changelog/v0.8.9
- https://raw.githubusercontent.com/LibreChat-AI/LibreChat/v0.8.9/librechat.example.yaml
- https://raw.githubusercontent.com/LibreChat-AI/LibreChat/v0.8.9/.env.example
- https://docs.mistral.ai/inference/conversations/reasoning (Large 4 always returns thinking/text chunk lists; no plain-string mode)
