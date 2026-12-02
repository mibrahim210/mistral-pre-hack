# M5 drone-bridge — 2 December 2026 (Europe/Paris)

Simulation-only adapter for the Windows M4 AirSim / ArduCopter Mode A setup.
Implementation and live evidence are recorded here as each step completes.

## Completed steps

1. Bridge implementation: `48730f0`. Fake-link suite: **13 passed**. AirSim and
   pymavlink still import after installing FastAPI / Uvicorn / httpx / pytest
   into `.venv-airsim`. Starlette emits a TestClient httpx deprecation warning.
2. Token example: `1e668fa`. A 32-byte random hexadecimal BRIDGE_TOKEN was
   generated with .NET RandomNumberGenerator in the ignored root `.env`.
   No secret was displayed or committed.
3. Docker reachability **PASS** using the default **127.0.0.1:8700** binding.
   `docker compose exec -T -e BRIDGE_TOKEN backend python ...` requested
   `http://host.docker.internal:8700/state` with its private header and received
   **HTTP 503**, detail `fresh SITL identity required (vendor_id=0, product_id=0)`.
   SITL was stopped, so this is the expected authenticated response.
   No wildcard bind, firewall prompt, rule or network profile change was needed.
4. Backend adapter: `bridge_token` setting and header on all bridge requests.
   HTTP 400/401/503 raise DroneError for existing dispatch_failed handling;
   other HTTP errors return sent=false and an error. Read timeouts remain
   conservatively sent=true / outcome unknown. Safety logic was unchanged.
   `docker compose build backend` passed; the requested disposable-container
   pytest command passed **26 tests** (13 existing + 13 adapter cases).

## Contract and safety

See [drone_bridge/README.md](drone_bridge/README.md) for all endpoints and startup
commands. Every route requires X-Bridge-Token. Only ALT_HOLD / LAND are exposed
to the backend. Fresh SITL identity is required before flight, RC or parameter
sends. Persistent proposal reservations prevent duplicate dispatch after restart.
Only SIM_GPS1_GLTCH_X is writable, with confirmed restoration. No force arming,
arming-check changes, backend safety-logic edits or firewall changes are allowed.

## Live evidence

Not measured yet. Final run IDs, proposal IDs, events, command timing,
maximum horizontal separation and cleanup state will be added after live testing.
