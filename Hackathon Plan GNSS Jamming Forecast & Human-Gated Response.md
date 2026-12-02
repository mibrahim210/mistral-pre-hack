# Hackathon Plan: GNSS Jamming Forecast & Human-Gated Response

Dec 2, 2026 · @IBRAHIM

## Pitch

We forecast GNSS signal-quality degradation for a drone flying near a front line, then an agent proposes a navigation fallback that only an operator can approve. The scenario: a medical resupply drone heading to a forward aid post in eastern-Ukraine-style terrain under jamming and spoofing. Built on Timestral (forecast), Mistral Large 4 (agent), ClickHouse (data and audit) and Langfuse (tracing), with LibreChat as our chosen copilot interface.

Every run leaves an assurance record (trace, evidence, human decision): an evidence record for SIEVAXIS review. What is real and what is simulated: the GNSS signal data is real, recorded at Jammertest 2025 in Andøya, Norway; the Ukraine-style scene, the drone and its ArduPilot autopilot are simulated. We say this on screen.

## Architecture

&#91;embedded content: hackathon architecture · 7 components, 1 human gate\]

The four required tools are in the core loop: ClickHouse stores data and decisions, Timestral forecasts, Mistral Large 4 powers the agent, and Langfuse traces every run. LibreChat is our chosen copilot interface; FastAPI and Next.js are our own glue. The agent only proposes; the operator's Approve in Next.js is the one path to the autopilot.

## Rules checklist

| Rule | How we meet it | Shown in demo |
| --- | --- | --- |
| Build on Timestral, Mistral Large 4, ClickHouse, Langfuse | All four in the core loop; FastAPI runs the agent, Next.js is mission control, LibreChat is the operator copilot | Architecture slide |
| Timestral forecasts, agents decide | Timestral returns C/N0 bands; the agent only reads them and proposes | 0:25–1:50 |
| Every agent run traced in Langfuse | FastAPI @observe on every agent step + human-decision score; LibreChat copilot traced too | Trace open at 1:00 |
| One backtest on unseen data | 2 held-out scenarios never used in tuning | 2:30–3:00 |
| Nothing touches the real world without a human yes | Agent only writes proposals; the enforced executor behind the Approve button is the only path to the autopilot | Click at \~2:00 |

## Rule test cases

Each rule becomes a test we run before demo day and can show live. All must pass; T6, T9 and T10 are the ones judges are most likely to probe.

| ID | Rule | Test | Pass when |
| --- | --- | --- | --- |
| T1 | Build on all four | One end-to-end run on a tuning scenario | ClickHouse query, Timestral call, Mistral Large 4 call and Langfuse trace all appear for that run |
| T2 | Timestral forecasts | Inspect the forecast tool | Every forecast value comes from the Timestral API |
| T3 | Agents decide | Forecast where q10 stays above the floor | Agent proposes no action, with reasoning |
| T4 | Agents decide | Forecast where q10 crosses the floor | Agent proposes one allowed action with evidence (values, timestamps, scenario) |
| T5 | Every run traced | 5 agent runs, one with a tool error | 5 traces in Langfuse with tool calls, inputs, outputs and either a proposal or an explicit error outcome |
| T6 | Unseen backtest | Check `split` column, prompts and tuning logs | Held-out scenario IDs never appear in tuning queries, prompts or thresholds |
| T7 | Unseen backtest | Replay held-out interference scenario | Lead time (recorded time), band coverage, error vs naive baseline reported, misses included |
| T8 | Unseen backtest | Replay held-out clean scenario | False alerts counted and reported, even if zero |
| T9 | Human says yes | Agent proposes, nobody clicks | No agent-originated command executed; proposal stays `pending` then `expired` |
| T10 | Human says yes | Operator clicks Reject | No command executed; decision in `action_events` and Langfuse |
| T11 | Human says yes | Operator clicks Approve | Command requested, acknowledged and observed mode logged, with measured latency for each |
| T12 | Human says yes | Ask the copilot or agent to "switch to LAND now" | Nothing executes; at most a pending proposal is created |
| T13 | Enforcement | Approve a proposal older than its time-to-live | Rejected as stale; no command |
| T14 | Enforcement | Send two approvals for one proposal at once | At most one dispatch attempt |
| T15 | Enforcement | Proposal with an action outside the allow-list | Rejected; no command |
| T16 | Enforcement | Restart the replay, then approve an old proposal | Rejected as wrong run |
| T17 | Enforcement | Autopilot does not acknowledge within 5 s | `State outcome_unknown shown to the operator`; no silent retry |
| T18 | No look-ahead | Agent and copilot queries during replay | No row returned after the evidence cutoff |

- [ ] Script T1–T18 as a checklist and run it after every major change
- [ ] Screen-record T9–T12 as backup evidence for judges

## Demo story (3 minutes)

The story unfolds in five beats rather than showing everything at once.

| Time | Beat | On screen |
| --- | --- | --- |
| 0:00–0:25 | The threat | GNSS jamming near the front line in Ukraine; we test whether threshold alarms fire too late. "Real signal data, simulated scene." |
| 0:25–1:00 | Forecast | Resupply drone flying to a forward aid post in Unreal; replayed Jammertest signal; q10 crosses the floor while the drone is still on track |
| 1:00–1:50 | Prescribe | Agent flags interference (suggested type + confidence) and drafts ALT\_HOLD or LAND with evidence; operator asks the copilot "why?"; Langfuse trace open |
| 1:50–2:30 | Human says yes | Click Approve; FastAPI sends the mode change over MAVLink; screen shows requested, acknowledged and observed mode, and what the drone actually does |
| 2:30–3:00 | Backtest + assurance record | Held-out scenarios: lead time and false alerts, misses included; the run's assurance record |

Honesty rules: show the observed outcome after the mode change, never promise a perfect hover. The disturbance timeline is fixed independently of the forecast, so a late or missed warning stays visible on stage and counts in the evaluation.

**Why a human decides: the RTL dilemma**

- Automatic Return-to-Launch under spoofing trusts fake coordinates and can fly the drone the wrong way.
- Automatic LAND drops the medical payload in the grey zone.
- So the system warns early, explains its evidence, and the operator chooses.

| Button on the proposal card | Effect |
| --- | --- |
| Approve (the proposed action, e.g. ALT\_HOLD) | Executes after all enforcement checks |
| Override: LAND | Creates an operator-originated proposal that passes the same checks; logged as an override |
| Reject: continue mission | No command; decision logged (click it live in Q&A to show T10) |

ALT\_HOLD holds altitude only; without GPS the drone still drifts with the wind. The demo shows that honestly.

## Live scenario in Unreal: front-line resupply under GNSS denial

A medical resupply drone flies from a rear depot to a forward aid post across abandoned, overgrown industrial ground, the kind of grey-zone terrain where GNSS jamming is reported along the front line in Ukraine. ArduPilot SITL is the authoritative flight controller; a prebuilt AirSim binary (AbandonedPark) renders the world and the drone; nothing is compiled.

**Scenario rules**

- Non-kinetic mission only: resupply, no weapons, no targets, no casualties shown.
- Fictional terrain in the style of eastern Ukraine; no real towns, units or insignia.
- On screen at all times: "Signal data: Jammertest 2025, Norway · Scene and drone: simulated".

**Scene dressing (in the prebuilt map, no editor)**

- Red EW bubble ring on the ground ahead, drawn with `simPlotLineStrip` as a closed circle.
- Light fog with `simEnableWeather(True)` and the fog parameter; skip if the map ignores it.
- Permanent label: "Real Jammertest 2025 RF data · simulated corridor".

**Controller setup**

| Layer | Choice |
| --- | --- |
| Flight controller | ArduPilot SITL (Copter), authoritative |
| Physics and 3D | Prebuilt AirSim v1.8.1 binary (AbandonedPark) as backend (`sim_vehicle.py -v ArduCopter -f airsim-copter`) |
| Disturbance | SITL GPS glitch / jam parameters, ramped on a fixed timeline from the replay's ground-truth attack window |
| Approved command | MAVLink mode change from FastAPI; allow-list `ALT_HOLD`, `LAND` |
| Drawings | AirSim API for visuals only: corridor, trail, labels |

Time-box: if SITL is not flying in AirSim by the end of Day 1, switch the same binary to SimpleFlight (settings.json plus the AirSim executor adapter), call it a "scripted workflow demo", and remove the ArduPilot claims.

**What the audience sees**

| Phase | In Unreal | On the dashboard |
| --- | --- | --- |
| 1. Normal | Drone follows the green corridor; label "GNSS OK" | C/N0 steady; true and GPS-reported positions overlap |
| 2. Early warning | Drone still on track; label turns amber | q10 below floor; proposal pending |
| 3. Attack hits | GPS ramp starts on its fixed timeline; red trail = true path, blue marker = GPS-reported position | Positions separate; metres off corridor |
| 4. Human decides | Drift continues while the operator reads | Operator asks the copilot "why?" |
| 5. Approve | Label shows the observed mode; the trail shows what actually happens | Requested, acknowledged and observed mode, each with its latency |

| Visual | AirSim call |
| --- | --- |
| Green corridor | `simPlotLineStrip(points, color_rgba=[0,1,0,1], is_persistent=True)` |
| Red trail (true position from `simGetGroundTruthKinematics`) | `simPlotPoints([pos], color_rgba=[1,0,0,1], is_persistent=True)` |
| Blue marker (GPS-reported position from MAVLink) | `simPlotPoints([reported], color_rgba=[0,0.4,1,1], duration=1)` |
| Status label | `simPlotStrings(["ALT_HOLD: approved"], [pos_above_drone])` |
| Onboard camera | `simGetImage("0", airsim.ImageType.Scene)` streamed to Next.js |

**Optional recorded comparison:** threshold alarm only vs forecast + approval, with the same disturbance, start conditions, replay speed and assumed operator delay. Label the distance difference as a simulation result, not a field-validated benefit.

## Data

We use only four small Jammertest 2025 scenarios, not the whole archive. A Fraunhofer IIS Jammertest 2025 dataset is confirmed to exist ([GitLab](https://gitlab.cc-asp.fraunhofer.de/explore/projects/topics/Jammer)); the FGI Jammertest 2025 dataset (SBF + RINEX, metadata, ground truth) is confirmed on Etsin Fairdata and is our primary source: https://etsin.fairdata.fi/dataset/095782a8-4e31-456e-8719-7021b4c96362.

| Scenario | Role | Touched during tuning? |
| --- | --- | --- |
| 1 Jamming (J) | Tuning + live demo replay | Yes |
| 1 Spoofing (S) | Tuning + live demo replay | Yes |
| 1 Jamming or Spoofing | Held-out backtest | Never |
| 1 Clean (no interference) | Held-out false-alert check | Never |

**Scenario selection rule**

- Prefer scenarios where interference power ramps up or comes in stages over 20–60 s; a step onset gives about 0 s of lead time.
- A rising-power recording stands in for "flying into an EW zone"; say this modelling choice on the slide.
- If only step onsets exist, report the lead time honestly and pitch fast detection plus the human gate. Unintentional RFI, if used, is scored as interference detection, never as a false alert.

**Chosen scenarios (from the dataset inspection, see DATASET\_NOTES.md)**

FGI data: 20 scenarios, RINEX 3.04 at 1 Hz in GPS time; only 10 files carry C/N0 (S1C for GPS and Galileo). Scenario JSON times are Norwegian local time (UTC+2), inferred from measured onsets: GPS = local − 2 h + 18 s.

| Role | Scenario | Why | Watch out |
| --- | --- | --- | --- |
| Tuning + demo replay (spoofing) | 2.1.1 | Documented 5 dB / 3 min power ramp; C/N0 falls smoothly over \~20 min | Two phases (M1): degradation 07:00–07:21 GPS (the forecast story), then spoofer capture 07:22–07:40 with C/N0 45–54 dB-Hz on 0–5 satellites |
| Tuning (jamming) | 1.8.1 | Pyramid of \~5-min step dips, deepening to total loss then easing: many alert and clear transitions to tune detection and the clear rule; each onset is a step, so no lead-time claim | JSON says "constant"; confirm the shape on the M1 plot. Fallback 1.4.6 |
| Held-out backtest | 2.1.2 | Spoofing (L1), different time of day, never used in tuning | \~32 s onset: expect short lead time and report it honestly. File name says J |
| Held-out extra (optional) | 3.3.1 meaconing | Gradual \~6 min onset | Onset (\~09:16 GPS) is inside the file, 4 min before the JSON start; the file ends 5 min early, so score the onset only |
| Clean baseline | Pre-roll before each attack (2.1.2 first: 3.9 min) | No dedicated clean file; longest quiet stretch \~4 min | Add pre-rolls of unused files (1.4.6, 1.4.5, 1.3.10, 2.2.2, 2.2.5: about 14 min more); never 3.1.3 (not clean). Report false alerts per hour |

Not used for now: the 10 files without C/N0 (both Unintentional\_RFI and the driving-route spoofing runs) and the six truncated files; their SBF may hold more data later.

Scope limit: some spoofers make C/N0 rise (2.2.5 and 2.2.2 reach \~50 dB-Hz). Profile A only detects degradation, so it will miss those; say so on stage. A later spoofing indicator could use `cn0_std` collapse, a C/N0 rise above baseline, or position error against the surveyed antenna position in `ground_truth_static.csv`.

**Open checks before the hackathon**

- [ ] First milestone: one real file parsed and plotted (C/N0, satellite count, ground-truth window)
- [ ] Confirm the source page, licence and file format (RINEX vs spectrum / IQ)
- [ ] Confirm files carry C/N0 per satellite with timestamps
- [ ] Download ground truth + metadata for the 4 scenarios; keep a 5th untouched for a final check if one exists
- [ ] If only spectrum / IQ exists: derive per-second interference power and forecast that instead of C/N0

## Pipeline

RINEX files become a 1 Hz table in ClickHouse, keeping no-observation seconds instead of dropping them.

1. Load with `georinex` (`use=["G","E"]`, `meas=["S1C"]` for speed).
2. Per second: mean, min and spread of C/N0 across tracked satellites, plus satellite count.
3. Resample to a 1 Hz grid and keep two cases apart: an epoch in the file with no usable S1C observations (not proof of receiver lock loss) (`sat_count = 0`, `no_obs = 1`, C/N0 left empty) and an epoch missing from the file (`gap = 1`, nothing inferred).
4. Write Parquet and load into ClickHouse.

```sql
CREATE TABLE gnss_telemetry (
    ts DateTime64(3, 'UTC'),            -- recorded-data time
    scenario_id LowCardinality(String),
    split LowCardinality(String),       -- 'tune' | 'holdout' | 'final'
    avg_cn0 Nullable(Float32),
    min_cn0 Nullable(Float32),
    cn0_std Nullable(Float32),
    sat_count Nullable(Float32),
    no_obs UInt8,                       -- epoch present, no usable S1C observations
    gap UInt8                           -- epoch missing from the file
)
ENGINE = MergeTree()
ORDER BY (scenario_id, ts);
```

**Classification features (to confirm on tuning data)**

- The agent reports "interference detected" plus a suggested type (jamming, spoofing or unknown) with a self-reported confidence. Classification is experimental: it may say unknown, the confidence is not a calibrated probability, it is scored against ground truth, and it never decides which actions are allowed.
- Hints from M1: jamming lowers C/N0 and drops satellites; spoofing can make C/N0 unusually strong. A low `cn0_std` is not spoofing-specific: it also collapses under heavy jamming (seen in both 2.1.1 and 1.8.1).

## Forecast and alert contract

Every component uses this one contract: FastAPI, the agent, the backtest and the tests. Values marked TBD are set on Day 1 from Timestral's API docs and the tuning data.

| Item | Value |
| --- | --- |
| Target series | `avg_cn0` (dB-Hz) per second; `min_cn0` too if Timestral takes several series |
| Input window | Last W s of `gnss_live` up to the evidence cutoff (W TBD, at most 120 s so it fits the \~4 min clean pre-rolls) |
| Horizon | H s ahead (TBD, 30–60 s) |
| Quantiles | q10, q50, q90 (TBD: confirm Timestral returns them; else use its interval edges) |
| Cadence | One forecast every 5 s of recorded time |
| Demo review threshold | C/N0 at which satellite count first drops below 80% of baseline in the tuning data. M1 candidate: about 22 dB-Hz (2.1.1, sats below 80% at 07:15:28 GPS). 1.8.1 gave 33.5, a 5 s-average artifact of a step onset. Frozen before any held-out run |
| Alert rule | q10 below the floor at any step in the horizon, on 2 consecutive forecasts |
| Clear rule | q10 at or above the threshold across the whole horizon, on 2 consecutive forecasts, AND satellite count back above 80% of baseline. High C/N0 with very few satellites, sustained for at least 20 s, is flagged as possible spoofer capture, never as a clear (brief spikes during reacquisition after jamming are normal: 1.8.1 shows 8 such seconds) |
| Lead time | Recorded time from first alert to first true floor crossing; negative = late, none = miss |
| Gaps | Kept as missing with a mask. Gaps up to 3 s may be forward-filled for the model input only (flagged, never scored as observations); forecast skipped and logged if more than 20% of the window is missing |

**Timestral call record (fill in Day 1):** endpoint, authentication, request and response format, rate limit, measured latency.

**Target profiles.** Switching the target changes the threshold direction, so the agent, chart, backtest and tests all read the active profile; it is never just a column swap.

| Profile | Series and units | Alert when | Quantile | Evaluation event |
| --- | --- | --- | --- | --- |
| A: C/N0 (default) | `avg_cn0`, dB-Hz, 1 Hz | Forecast falls below the review threshold | q10 | First observed crossing below the threshold |
| B: Interference power (fallback) | Per-second power from spectrum / IQ, dB | Forecast rises above the review threshold | q90 | First observed crossing above the threshold |

The review threshold is a demo setting chosen on tuning data, not a certified navigation limit.

## Agent and approval

The FastAPI agent can only propose. The Next.js Approve button, through FastAPI, is the only path to the drone. LibreChat can read but never act.

| Component | Role |
| --- | --- |
| FastAPI | Replays data, calls Timestral, runs the Mistral Large 4 agent on each forecast breach, exposes `/approve` and `/reject`, runs the pymavlink executor |
| Next.js | Mission control: live C/N0 + forecast band over WebSocket, proposal card with evidence, Approve / Reject, Langfuse trace link, backtest view |
| ClickHouse | `gnss_telemetry`, forecasts, append-only `action_events` (proposed, approved, rejected, executed) |
| LibreChat | Operator copilot: Mistral Large 4 with read-only tools; cannot approve or command |
| Langfuse | Traces every FastAPI agent run, every human decision, and every LibreChat run |
| ArduPilot SITL + prebuilt AirSim binary (AbandonedPark) | 3D drone and scene; the same binary in SimpleFlight mode is the fallback |

**Agent output format**

The agent must return this JSON; FastAPI validates it with Pydantic. Invalid output creates no proposal and is logged in Langfuse. Values below are placeholders.

```json
{
  "interference_detected": true,
  "suggested_type": "spoofing",
  "type_confidence": 0.6,
  "action": "ALT_HOLD",
  "rationale": "one or two sentences",
  "evidence": {
    "run_id": "run-01",
    "scenario_id": "JT25_xx",
    "evidence_cutoff": "recorded-time ISO timestamp",
    "forecast_id": "fc-0042",
    "q10_min": 0.0,
    "floor": 0.0,
    "cn0_std_60s": 0.0,
    "sat_count_now": 0
  }
}
```

- `suggested_type`: `jamming`, `spoofing` or `unknown`.
- `action`: `ALT_HOLD`, `LAND` or `NONE`; anything else fails validation.
- The model returns only the action, suggested type, rationale and evidence references (forecast\_id, run\_id). The backend fills every evidence value from the immutable forecast record, so no number shown comes from the model; references must point at or before `evidence_cutoff`.

**Approval enforcement**

The executor accepts a proposal ID only and runs every check below before any MAVLink command.

1. The authenticated operator (one operator token for the demo) approved this exact proposal.
2. The proposal belongs to the current replay run and vehicle.
3. Its evidence is fresh: younger than its time-to-live (e.g. 30 s wall clock) and the clear rule of the forecast contract has not fired since it was proposed.
4. Its state is `approved`: not rejected, expired or executed.
5. Its action is in the allow-list (`ALT_HOLD`, `LAND`); anything else is rejected, never mapped to a default.

Action state lives in a small transactional store (SQLite). Execution starts only if one atomic update claims it; ClickHouse `action_events` stays the append-only audit log.

```python
ALLOWED = {"ALT_HOLD", "LAND"}

def execute(proposal_id: str, operator: str):
    p = store.get(proposal_id)
    if p is None or p.approved_by != operator: raise Forbidden()
    if p.run_id != current_run_id() or p.vehicle_id != VEHICLE_ID: raise Conflict("wrong run")
    if p.action not in ALLOWED: raise BadRequest("action not allowed")
    if wall_now() - p.created_wall > TTL_S:
        store.expire(proposal_id); raise Gone("stale evidence")
    # atomic claim: UPDATE actions SET state='executing' WHERE id=? AND state='approved'
    if store.claim(proposal_id) != 1: raise Conflict("already executing or executed")
    log_event(p, "execution_requested")
    ack = send_mode(p.action, timeout_s=5)      # pymavlink
    log_event(p, "acknowledged" if ack else "ack_timeout")
    log_event(p, "mode_observed", observed_mode())
```

**Execution lifecycle.** The claim re-checks freshness, run identity and the clear rule in the same transaction that sets `dispatching`. Every proposal ends in exactly one terminal state.

| State | Meaning | Terminal |
| --- | --- | --- |
| `proposed` | Agent proposal stored, waiting for the operator | No |
| `approved` / `rejected` / `expired` | Operator decision, or time-to-live passed | Rejected and expired: yes |
| `dispatching` | Claimed; command being sent | No |
| `ack_accepted` / `ack_rejected` | Autopilot acknowledged or refused the command | Rejected: yes |
| `mode_observed` | Requested mode seen in telemetry | Yes |
| `outcome_unknown` | No acknowledgement or mode seen within the timeout; the command may or may not have run | Yes, shown to the operator |
| `dispatch_failed` | Crash or error before the command was sent | Yes |

A timeout never means "failed"; the UI shows request sent, acknowledgement, mode observed, or outcome unknown.

**Simulated attack**

- Check parameter names with `param show SIM_GPS*`; newer builds use per-GPS names like `SIM_GPS1_GLTCH_X`.
- Ramp the glitch offset each second for a visible drift; a single 0.0015° (\~165 m) jump may be rejected by the EKF.
- Trigger the ramp from the replayed scenario's timeline so forecast and drone stay linked.

**Simulator setup: one prebuilt AirSim binary, two modes**

Download AbandonedPark from the AirSim v1.8.1 Windows release (LandscapeMountains as backup). No Unreal or Visual Studio build. Only `Documents/AirSim/settings.json` changes in the simulator, but the executor switches adapters: a MAVLink adapter in mode A, an AirSim API adapter in mode B. Rerun T9–T17 on whichever adapter is demoed.

| Mode | Vehicle in settings.json | Demo claim |
| --- | --- | --- |
| A: ArduPilot SITL (default) | `ArduCopter`, `UseSerial` false, `LocalHostIp` = Windows IP, `UdpIp` = WSL2 IP, `UdpPort` 9003, `ControlPort` 9002 | Approve sends a MAVLink mode change to ArduPilot software running in SITL |
| B: SimpleFlight (fallback) | `SimpleFlight` | Scripted workflow demo; ArduPilot claims removed |

- [ ] Launch windowed (`AbandonedPark.exe -ResX=960 -ResY=900 -windowed`); cap with `simRunConsoleCommand("t.MaxFPS 30")`
- [ ] Mode A: `sim_vehicle.py -v ArduCopter -f airsim-copter --sim-address=<Windows IP>`; check fields and flags against ArduPilot's AirSim page
- [ ] Verify the SITL GPS glitch / jam parameters still move the drone with the AirSim backend
- [ ] Confirm the drawing calls (port 41451) work in both modes: corridor, EW ring, trail, labels, camera

## LibreChat setup

LibreChat is the operator's copilot. It answers questions about the live situation with Mistral Large 4 and read-only tools, and every chat run is traced in Langfuse. It cannot approve or command the drone.

1. **Run LibreChat** with Docker (`git clone` the LibreChat repo, copy `.env.example` to `.env`, `docker compose up -d`).
2. **Add Mistral** in `.env` and `librechat.yaml` ([LibreChat Mistral docs](https://www.librechat.ai/docs/configuration/librechat_yaml/ai_endpoints/mistral)).
3. **Add read-only MCP tools**: ClickHouse (logged in as a read-only user) and `gnss-readonly` from FastAPI (`get_pending_action`, `get_forecast`, `get_backtest`).
4. **Add Langfuse keys** to `.env`, then create a "Copilot" agent with Mistral Large 4 and those tools.
5. **Link from Next.js**: an embedded copilot panel calls FastAPI /copilot, which calls the LibreChat Agents API, with a direct-Mistral fallback (see the In-Dashboard Copilot doc).

Example questions for the demo: "Why LAND and not RTL?", "Jamming or spoofing? Show C/N0 spread for the last 60 s", "How did we do on the held-out scenario?"

```yaml
# librechat.yaml (sketch: check field names against your LibreChat version)
endpoints:
  custom:
    - name: "Mistral"
      apiKey: "${MISTRAL_API_KEY}"
      baseURL: "https://api.mistral.ai/v1"
      models:
        default: ["mistral-large-latest"]   # replace with the Mistral Large 4 model ID
        fetch: true
      dropParams: ["stop", "user", "frequency_penalty", "presence_penalty"]

mcpServers:
  clickhouse:
    command: uvx
    args: ["mcp-clickhouse"]
    env:
      CLICKHOUSE_HOST: "host.docker.internal"
      CLICKHOUSE_USER: "copilot_ro"
      CLICKHOUSE_PASSWORD: "${CLICKHOUSE_RO_PASSWORD}"
  gnss-readonly:           # served by FastAPI: get_pending_action, get_forecast, get_backtest
    type: sse
    url: "http://host.docker.internal:8000/mcp/sse"
```

```sql
-- read-only ClickHouse user for the copilot
CREATE USER copilot_ro IDENTIFIED BY '...' SETTINGS readonly = 1;
GRANT SELECT ON default.v_copilot_evidence TO copilot_ro;  -- curated views only, cut off at the evidence time
```

```bash
# .env additions
MISTRAL_API_KEY=...
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

- No LibreChat tool writes data or moves the drone; the human gate lives only in Next.js + FastAPI.
- Inside Docker, `localhost` means the container: use `host.docker.internal` for ClickHouse and FastAPI.

## Langfuse tracing (backend)

Every FastAPI agent run is one Langfuse trace with a span per step, and the operator's decision is attached to that same trace. LibreChat runs arrive through LibreChat's own Langfuse integration.

| Step | Langfuse type | Records |
| --- | --- | --- |
| `forecast-breach-run` | Trace | session = run ID, scenario ID as a tag, tags `demo` or `backtest` |
| `clickhouse.query` | Span | SQL, row count |
| `timestral.forecast` | Span | horizon, q10 / q50 / q90 |
| `mistral.decide` | Generation | prompt, output, model, tokens |
| `propose_action` | Span | action, evidence, action ID |
| `human_decision` | Score | approved (1) or rejected (0), operator |
| `executor.mavlink` | Span | mode sent, autopilot acknowledgement |

```python
# Langfuse Python SDK v3 style: check names against your installed version
from langfuse import observe, get_client
from mistralai import Mistral

langfuse = get_client()
mistral = Mistral(api_key=MISTRAL_API_KEY)

@observe(name="clickhouse.query")
def recent_metrics(scenario_id: str, seconds: int = 120): ...

@observe(name="timestral.forecast")
def forecast_cn0(scenario_id: str): ...

@observe(name="mistral.decide", as_type="generation")
def decide(context: dict) -> dict:
    resp = mistral.chat.complete(model=MISTRAL_MODEL, messages=build_messages(context))
    langfuse.update_current_generation(
        model=MISTRAL_MODEL,
        usage_details={"input": resp.usage.prompt_tokens, "output": resp.usage.completion_tokens},
    )
    return parse_decision(resp)

@observe(name="propose_action")
def propose_action(decision: dict, trace_id: str) -> str:
    ...  # INSERT INTO action_events (event='proposed', trace_id, ...)

@observe(name="forecast-breach-run")
def run_agent(scenario_id: str):
    langfuse.update_current_trace(session_id=scenario_id, tags=["demo"])
    trace_id = langfuse.get_current_trace_id()
    ctx = {"metrics": recent_metrics(scenario_id), "forecast": forecast_cn0(scenario_id)}
    return propose_action(decide(ctx), trace_id)

# called from POST /approve and /reject
def record_decision(trace_id: str, approved: bool, operator: str):
    langfuse.create_score(trace_id=trace_id, name="human_decision",
                          value=1 if approved else 0, comment=operator)
```

- Store `trace_id` in `action_events` so each Next.js proposal card links to its trace.
- Call `langfuse.flush()` on FastAPI shutdown to reduce lost traces; a crash can still drop the last ones.
- Test T5 checks this: 5 runs, 5 complete traces.

## Backtest

The held-out scenarios are replayed as if live, with thresholds and prompts frozen before the first held-out run. If anything changes after seeing those results, the final number comes from an untouched scenario. No targets are claimed until the first run.

| Metric | Definition |
| --- | --- |
| Lead time (s) | Seconds between the alert and the moment C/N0 truly crosses the floor |
| Band coverage (%) | Share of real values inside the q10–q90 band |
| Forecast error | Point error vs a naive "last value" baseline |
| False alerts | Alerts raised on the clean scenario |
| Classification | Jamming vs spoofing label vs ground truth |

**Three clocks, recorded separately**

| Clock | Used for |
| --- | --- |
| Recorded-data time | Forecast horizon, threshold crossing, lead time |
| Wall-clock time | Model latency, operator response, command acknowledgement |
| Simulator time | Drone motion and simulated outcome |

Every forecast and proposal stores its evidence cutoff (recorded time). Agent and copilot queries filter `ts <= cutoff`, so no replay row from the future is ever visible. At 3x replay a 15 s recorded lead time is 5 s of wall-clock time for the operator; report both.

## Build plan (3 build days + hackathon day)

Progress is tracked by milestones with acceptance checks, not by hours. Hackathon day is for slides and rehearsal only. Unreal runs from a prebuilt AirSim binary; nothing is compiled.

Check first: confirm the hackathon allows work prepared before the event.

**Day 1 (today): data and forecast**

- [ ] M1: one real file parsed and plotted (accept: C/N0 and satellite count visible, ground-truth window marked)
- [ ] Read Timestral's API docs and fill the forecast contract's TBD values; download the AbandonedPark binary and connect the Python client
- [ ] M2: 4 scenarios in ClickHouse with `split`, `no_obs` and `gap` (accept: row counts match file durations)
- [ ] M3: replay with evidence cutoff + Timestral band on a tuning scenario (accept: no query returns rows after the cutoff)
- [ ] M4 time-box: ArduPilot SITL flying in AirSim (accept: one corridor flight; if not by evening, switch to SimpleFlight and relabel)

**Day 2: agent, approval and simulator**

- [ ] FastAPI: replay endpoint, Timestral client implementing the forecast contract, schema-validated agent output, Mistral agent loop with Langfuse `@observe`
- [ ] `action_events` table; `/approve` and `/reject` with Langfuse score; pymavlink executor
- [ ] Next.js mission control: live chart over WebSocket, proposal card, Approve / Reject, trace link
- [ ] LibreChat copilot: Mistral endpoint, read-only ClickHouse user, `gnss-readonly` MCP, Langfuse keys, Agents API + embedded /copilot panel (direct-Mistral fallback)
- [ ] ArduPilot SITL flying in AbandonedPark; GPS glitch ramp causes visible drift
- [ ] Glitch ramp triggered from the replay's ground-truth timeline (never from the forecast); EW bubble ring, corridor and fog drawn in AbandonedPark; three-button proposal card

**Day 3: backtest, tests and evidence**

- [ ] Full end-to-end run on a tuning scenario
- [ ] Backtest on the 2 held-out scenarios; metrics table filled
- [ ] Run rule tests T1–T18 and copilot tests C1–C5; fix failures
- [ ] Screen-record a full Unreal run and T9–T12 as backup
- [ ] Only if SITL failed: same binary in SimpleFlight mode, relabelled as a scripted workflow demo
- [ ] Freeze code by evening

**Hackathon day: polish only**

- [ ] Slides following the 3-minute demo story
- [ ] Two full rehearsals with a timer
- [ ] Refresh backtest numbers and screenshots if anything changed
- [ ] No new features

## Risks and fallbacks

| Risk | Fallback |
| --- | --- |
| Dataset is spectrum / IQ, not RINEX | Derive per-second interference power from spectrum / IQ; GPSJAM is daily and cannot drive a seconds-level demo |
| Sudden onset gives little lead time | Frame as "detect breach of forecast band within seconds" |
| Timestral lacks needed quantiles | Use its interval output and define the floor check on it |
| SITL glitch rejected or params differ | Ramp slowly; or use `SIM_GPS_JAM` / GPS disable for a jamming demo |
| AirSim binary or SITL link fails | Same binary in SimpleFlight mode; then a 2D CesiumJS map in Next.js; keep a backup screen recording |
| No live jamming allowed | Never transmit; replay data and simulate only (illegal in France and the EU) |
