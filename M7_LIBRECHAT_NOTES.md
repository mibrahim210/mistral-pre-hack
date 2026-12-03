# M7 LibreChat notes

## Step 1 configuration (2026-12-03)

- Pinned image: `registry.librechat.ai/librechat-ai/librechat:v0.8.9`.
- Release manifest digest: `sha256:4a3967a47031c1fdba8302a6a341be7671101e40b617f7934ba25aac69fcea2b`.
- Configuration schema: `1.3.19`, checked against the v0.8.9 example and release notes.
- Mistral custom endpoint: `https://api.mistral.ai/v1`, `mistral-large-latest`, `titleConvo: false`.
- API permissions: `interface.remoteAgents.use/create: true`; sharing/public disabled.
- API authentication: `endpoints.agents.remoteApi.auth.apiKey.enabled: true`. Removed obsolete `remoteApi.enabled`.
- No tools, actions or MCP servers configured. Optional ClickHouse MCP has not been authorized.
- Healthchecks for all six services; restart policy `unless-stopped`; dependencies await health.
- Existing data volumes preserved. DRONE_MODE forced to fake in the ignored environment file.
- Registration temporarily enabled for the manual account/agent setup; disable after the user's `done`.
- Missing infrastructure secrets generated privately using .NET RandomNumberGenerator; existing nonempty secrets retained.
- Environment names checked: CREDS_KEY, CREDS_IV, JWT_SECRET, JWT_REFRESH_SECRET, MEILI_MASTER_KEY, DOMAIN_CLIENT, DOMAIN_SERVER, ALLOW_REGISTRATION, ALLOW_EMAIL_LOGIN, DEBUG_LOGGING, DEBUG_CONSOLE. Examples contain no secret values.
- MISTRAL_API_KEY: set; LANGFUSE_PUBLIC_KEY: set; LANGFUSE_SECRET_KEY: set; LIBRECHAT_API_KEY: empty; LIBRECHAT_AGENT_ID: empty.
- Corrected an initial status check that counted CRLF line endings as nonempty; final checks trim whitespace.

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

## User browser steps (step 2)

1. Open http://localhost:3080 and register an account.
2. In Agents create **Forewarn Copilot**, provider **Mistral**, model `mistral-large-latest`, temperature `0.2`. No tools, actions, file search, or code execution. Paste SYSTEM from `backend/app/copilot.py` as the instructions.
3. Save and copy the agent ID from Advanced Settings.
4. Settings > Data & Privacy > API keys > Agent API Keys > Manage > Create API Key. Copy the key immediately.
5. Put LIBRECHAT_AGENT_ID and LIBRECHAT_API_KEY into `.env` privately; keep LIBRECHAT_URL as `http://librechat:3080`. Do not send the key in chat.
6. Reply `done`. Registration will then be disabled and LibreChat recreated.

## Verification

Compose config validation, YAML assertions and git diff whitespace checks passed. All six services healthy; LibreChat /health HTTP 200; backend confirms ClickHouse query succeeds and drone mode fake; no replay running. Runtime package version verified as v0.8.9. Evidence: m7_out/health.json and m7_out/memory.txt. Docker stats sampled once but returned 0B / 0B for all six services; memory accounting is unavailable in this Docker setup. Cgroup counters also unavailable for the containers checked. No usable per-container memory total can be reported. Backend and Playwright suites have not been run at this step. Steps 3-5 await the explicit step 2 manual checkpoint. Screenshots/evidence belong in ignored `m7_out/`.

## Storage limitation

With user approval, ran docker builder prune -f; Docker reports 4.28 GB of unused build cache reclaimed. No containers, images or volumes were removed. Host C: remains low on free space (about 0.15 GiB); Docker virtual disk reclamation did not return comparable space to the host. This may block later builds; do not delete data volumes to make room.
