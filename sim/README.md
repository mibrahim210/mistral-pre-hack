# 2D GNSS, jammer and drone simulation

A closed-loop simulation: drones fly routes on a flat 2D map, a GNSS simulator feeds each one
its satellite signal, and a jammer simulator degrades that signal according to how close the
drone is. The clean signal is either generated (light, seeded noise) or replayed from the
Jammertest 2025 recordings. Design and milestones: [SIMULATION_PLAN.md](SIMULATION_PLAN.md).

Everything is Python 3.12 managed with [uv](https://docs.astral.sh/uv/).

## Run

```bash
cd sim
uv sync

uv run sim-web --scenario scenarios/swarm_triangulate.toml  # 6-drone swarm in Triangulation & Mapping mode
uv run sim-web --scenario scenarios/fleet.toml        # web UI; prints its URL (port 8765, or the next free one)
uv run sim-web --scenario scenarios/planning.toml     # drones wait at their start; draw their routes
uv run sim-web --scenario scenarios/blank.toml        # empty map: click to place drones, then draw routes
uv run sim --scenario scenarios/single_jammer.toml    # headless, prints telemetry
uv run sim --scenario scenarios/spoofing.toml         # a spoofer drags a drone off course
uv run sim --scenario scenarios/fleet.toml --csv out.csv
uv run drone --route packages/drone/examples/route.toml   # one drone, nothing else
uv run pytest
```

If using a local HTTP ClickHouse container (e.g. `localhost:8123` from the repo's Docker Compose stack) instead of ClickHouse Cloud, set `CLICKHOUSE_SECURE=false`; if Hugging Face Xet CAS downloads fail inside your network, set `HF_HUB_DISABLE_XET=1`:

```powershell
$env:CLICKHOUSE_SECURE = "false"; $env:HF_HUB_DISABLE_XET = "1"
uv run sim-web --scenario scenarios/swarm_triangulate.toml
```

To use the real recordings, point at the dataset's `Static` folder and set `source = "dataset"`
in the scenario's `[gnss]` table:

```bash
export JT_DATASET_ROOT=/path/to/data/Static
uv run sim --scenario scenarios/static_1_4_6.toml
```

## Storing telemetry in ClickHouse

The operator writes every telemetry message (estimated position as x/y and latitude/longitude,
fix, signal strength, per-satellite detail) to a store, then reads it back to run detection.
Without configuration the store is in memory. To use ClickHouse Cloud:

```bash
cp .env.example .env        # then fill in CLICKHOUSE_HOST and CLICKHOUSE_PASSWORD
uv run sim-db check         # connects and prints the server version
uv run sim-db init          # creates drone_telemetry, drone_sat_obs, drone_anomalies
uv run sim-db tail          # latest rows and anomalies of the latest run
```

`.env` is git-ignored. If the service cannot be reached the run stops with an explanation; set
`SIM_FORCE_MEMORY_STORE=1` to run in memory anyway. Schema and example queries:
[packages/telemetry-store/README.md](packages/telemetry-store/README.md).

## Detecting jamming and spoofing

Every 5 simulated seconds the operator reads each drone's recent telemetry back from the store
and asks the Timestral forecasting model what the last 32 seconds should have looked like, given
the 256 seconds before. An observation that stays outside the forecast band raises an alert:

| What is seen | Alert |
|---|---|
| Signal strength well below the forecast, satellites dropping | `jamming_suspected` |
| No satellites where 22 were forecast | `signal_loss` |
| Signal stronger than forecast, or all satellites suspiciously alike | `spoofing_suspected` |

The model is loaded from `$TIMESTRAL_MODEL`, else a `models/Timestral-5M` folder above the working
directory, else Hugging Face. Method, evaluation on the real recordings and known weaknesses:
[packages/detector/README.md](packages/detector/README.md). Settings go in the scenario file:

```toml
[operator]
store = "auto"            # auto | memory | clickhouse
detect = true
detect_every_s = 5
[operator.detector]
forecaster = "timestral"  # or "naive" (no model)
```

## Stopping a drone and asking for a new route

When the operator raises a fresh alert on a drone flying its mission, it sends it `HOLD` and opens
an incident. An agent then explains, from the drone's itinerary, its reported hold position, the
alerts and a summary of its recent telemetry, what the problem is, where on the route it happened
and which zone to avoid, and asks the operator for a new itinerary. The incident is `analyzing`
until the answer arrives, then `awaiting_route`. Sending the drone a route (`REROUTE`) resolves it;
dismissing it as a false alarm can resume the drone on its route.

The agent is Mistral (chat completions, JSON mode) when `MISTRAL_API_KEY` is set in `.env` or the
environment, otherwise a local stub, labelled as such. The call runs beside the tick loop; if it
fails or times out the stub answers instead. Settings:

```toml
[operator]
auto_hold = true          # stop a drone on a fresh alert and open an incident
agent = "auto"            # auto | mistral | stub | off
agent_model = "mistral-large-latest"   # default: $MISTRAL_MODEL, else this
agent_timeout_s = 60
```

A drone configured with a single waypoint is parked there (`ARRIVED`) until it is sent a route;
`scenarios/planning.toml` starts that way.

Drones can also be created from the page: "Add drone", click the map where it starts, click its
itinerary, Enter. `scenarios/blank.toml` starts with none. `sim-web` starts paused when the
scenario has no drones or drones without an itinerary (or with `--paused`); press Play once the
fleet is planned. Reset reloads the scenario file, so drones placed by hand are lost.

## Small drone swarms, triangulation & mapping mode, and ML-Nav

Branch feature (`scenarios/swarm_triangulate.toml`) extends the 2D simulation for coordinated small
drone swarms (4–12 drones) with a **Triangulation & Mapping Mode** and a human-gated **Mistral
tactical decision advisor**.

### Swarm formations (`[[swarms]]`)

Define a formation swarm in TOML (or spawn one interactively via **Spawn swarm** in the web UI):

```toml
[[swarms]]
id = "swarm-1"
prefix = "s1"
count = 6
formation = "wedge"          # wedge | line_abreast | diamond | ring
spacing_m = 280
speed_mps = 15
ml_drift_mps = 0.12          # simulated visual-inertial drift rate in ML_NAV
ml_speed_factor = 0.75       # speed multiplier when operating in ML_NAV
waypoints = [[650, 2000], [5500, 2000]]
```

### Triangulation & mapping mode (`mode = "triangulate_map"`)

```toml
[operator]
mode = "triangulate_map"     # standard | triangulate_map (toggleable live in the UI)
immediate_edge_stop = true   # halt each drone immediately on zone rim contact
edge_cn0_drop_db = 3.5       # fast 1 Hz C/N0 drop trigger below clean baseline
edge_persist_s = 2
triangulate_every_s = 2.0
decision_collect_s = 10.0    # collection window before first Mistral tactical query
rf_cell_size_m = 150.0       # sparse RF heatmap cell resolution
include_map_image = false    # optional: also attach an operator-only PNG to Mistral vision models
```

1. **Immediate rim-stop:** Each drone halts (`HOLD`) as soon as it detects entering a jamming or
   spoofing zone rim (1 Hz fast edge check + Timestral confirmation), preserving valid GNSS fixes
   and continuous, non-saturated C/N0 readings along the zone boundary.
2. **Multi-drone RF triangulation & mapping:** `operator_station.triangulator.RFMapper` combines
   degraded C/N0 readings (inverted to J/S via `sim_core.physics`), denied-zone constraints, and
   clean negative evidence from unaffected wingmen — strictly from reported `Telemetry`, never
   ground truth — to build a 2D RF heatmap and solve emitter position(s), estimated deny/degrade
   radii, 95% confidence ellipses, and calibrated confidence scores (`0–100%`). Multi-emitter
   clusters are separated automatically.
3. **Mistral tactical decision options (human-gated):** The operator station sends the operator-known
   tactical map (drones, triangulated emitters with confidence/uncertainty, RF grid summary, and
   in-bounds candidate templates) to Mistral (or `StubAgent` when `MISTRAL_API_KEY` is unset /
   unavailable). Mistral proposes ranked options for human approval in the UI:
   - `FALLBACK` — withdraw to a safe rally point outside the estimated zone + uncertainty
   - `REROUTE_BYPASS` — flank around the estimated zone via the clearest mapped corridor
   - `RETARGET_EMITTER` — switch to `ML_NAV` and redirect to a triangulated emitter to inspect and
     confirm it (`status = "confirmed"`)
   - `PROCEED_ML_NAV` — switch to `ML_NAV` (non-GPS ML/visual-inertial control, immune to GNSS
     jamming and spoofing with realistic slow odometry drift) and continue toward the mission target
   - `PROBE_TRIANGULATE` — send unaffected wingmen to flanking stand-off points to widen angular
     aperture and tighten confidence
4. **Web UI overlays & controls:** Toggle **Mode** (`Standard` / `Triangulate & Map`), enable
   **Operator View (Hide Truth)** to hide ground-truth jammer/spoofer zones and truth-derived table
   columns, hover tactical option cards to preview trajectories on the canvas, click **Approve &
   Execute** / **Re-analyze** / **Dismiss**, or issue swarm-wide commands (`Hold all`, `Resume all`,
   `ML-Nav all`, `GNSS all`). Architecture & solver details:
   [packages/operator-station/README.md](packages/operator-station/README.md).

## Packages

| Package | Role |
|---|---|
| `sim-core` | The contract: messages, bus, clock, jamming physics, scenario & swarm models |
| `drone` | Standalone 2D drone (`GNSS` + `ML_NAV` non-GPS control, optional rim-stop). Depends on `sim-core` only |
| `gnss-sim` | Clean signal from a synthetic or dataset source, corrupted by interference |
| `jammer-sim` | Jammers and spoofers; interference per drone from its distance |
| `jt-dataset` | Read-only loader for the Jammertest 2025 recordings |
| `telemetry-store` | ClickHouse (or in-memory) store for telemetry and anomalies; `sim-db` command |
| `detector` | Timestral forecast compared with what was observed |
| `operator-station` | The operator: stores telemetry, detects anomalies, triangulates/maps emitters, queries Mistral for incident/swarm decisions, sends routes & nav-mode commands |
| `runner` | Builds a simulation from a scenario/swarm file and runs the tick loop |
| `webui` | Map of the fleet, RF heatmap, triangulated emitters, tactical decision cards, and run controls |

## One tick

1. Each drone moves and publishes its true position.
2. The jammer simulator computes the jammer-to-signal ratio at each drone.
3. The GNSS simulator corrupts each drone's clean signal and publishes what its receiver sees.
4. Each drone updates its position estimate and sends telemetry to the operator.
5. The operator stores the telemetry and, every few seconds, checks it against a forecast.

The drone steers from its *estimated* position. With a good fix it stays on route; inside a
danger zone it dead-reckons and drifts.

## Scenario files

See `scenarios/`. A jammer is defined by `power_w`, or by `deny_radius_m` (the distance inside
which satellites are lost), from which the power is derived.
