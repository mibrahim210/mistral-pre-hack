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

uv run sim-web --scenario scenarios/fleet.toml        # web UI; prints its URL (port 8765, or the next free one)
uv run sim-web --scenario scenarios/planning.toml     # drones wait at their start; draw their routes
uv run sim-web --scenario scenarios/blank.toml        # empty map: click to place drones, then draw routes
uv run sim --scenario scenarios/single_jammer.toml    # headless, prints telemetry
uv run sim --scenario scenarios/spoofing.toml         # a spoofer drags a drone off course
uv run sim --scenario scenarios/fleet.toml --csv out.csv
uv run drone --route packages/drone/examples/route.toml   # one drone, nothing else
uv run pytest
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

## Stopping a drone and deciding what it does next

When the operator raises a fresh alert on a drone flying its mission, it sends it `HOLD` and opens
an incident. An agent is then briefed in plain language: "Drone alpha is caught in jamming, holding
at reported position (x, y)", followed by its old trajectory, the safe zones, the map bounds, the
alerts and a summary of its recent telemetry. The briefing also states the station's own estimate
of the interference zone, a circle worked out from where degradation began and where the drone
was stopped: "The station estimates the interference zone as a circle of radius R m centred on
(x, y)", and the clear routes the station's planner finds around it for each option. The agent
explains what the problem is and where on the route it happened, and decides one of three
actions:

| Action | What it proposes |
|---|---|
| `reroute` | A new trajectory to the mission's destination that stays clear of the estimated interference zone |
| `return_to_safe_zone` | A trajectory back to the closest safe zone |
| `hold` | Nothing: the drone stays stopped where it is |

Under spoofing the reported positions cannot be trusted, so the agent sends the drone back to a
safe zone. Under jamming it detours to the destination when a clear path exists, otherwise it
returns. It holds when neither is viable. Every position the agent sees is what the drone
reported, never the truth.

The model's route is not taken on trust: a local geometric planner checks it (inside the map,
clear of the station's zone, ending where the action says) and repairs or replaces it when needed.
The model does not estimate the zone itself: the zone drawn on the map is always the station's,
the one the route was checked against. A reroute proposed under spoofing becomes a return to the
closest safe zone (or a hold), as the stub would decide.

The incident is `analyzing` until the answer arrives, then `awaiting_route`, with the proposed
route drawn on the map. The operator then has three choices:

- accept the proposal with one click ("Accept" on the incident, or
  `POST /api/incidents/{id}/accept`): the route is sent to the drone and the incident is resolved;
- draw a different route for the drone (`REROUTE`), which also resolves it;
- dismiss the incident as a false alarm, which can resume the drone on its old route.

With `agent_autonomy = "execute"` the station does not wait: it applies a proposed route itself
as soon as the agent answers. A `hold` proposes no route, so the drone stays stopped and the
incident stays open for the operator either way.

The agent is Mistral (chat completions, JSON mode) when `MISTRAL_API_KEY` is set in `.env` or the
environment, otherwise a local stub, labelled as such, which makes the same decision from the
same rules. The call runs beside the tick loop; if it fails or times out the stub answers
instead. Settings:

```toml
[operator]
auto_hold = true          # stop a drone on a fresh alert and open an incident
agent = "auto"            # auto | mistral | stub | off
agent_model = "mistral-medium-latest"  # default: $MISTRAL_MODEL, else this (answers in
                                       # seconds; reasoning models take over a minute)
agent_timeout_s = 60
agent_reasoning_effort = "low"  # default: $MISTRAL_REASONING_EFFORT, else not sent (the model's
                                # own default). Large 4 takes low | medium | high
agent_autonomy = "propose"   # propose: the operator accepts | execute: applied at once
```

### Safe zones

A safe zone is a place a drone in trouble can be sent back to: a base, a rally point. A scenario
declares them as `[[safe_zones]]` tables, and they are drawn on the map:

```toml
[[safe_zones]]
id = "rally-south"
x = 1800
y = 1100
radius_m = 150            # default
```

Every drone's launch position is also a safe zone (`launch-<drone_id>`), so a scenario that
declares none still has somewhere to return to. Put zones outside every jammer's and spoofer's
reach; the scenarios in `scenarios/` have a base near the start positions and rally points off
the threatened routes, so the closest zone is not always the launch point.

A drone configured with a single waypoint is parked there (`ARRIVED`) until it is sent a route;
`scenarios/planning.toml` starts that way.

Drones can also be created from the page: "Add drone", click the map where it starts, click its
itinerary, Enter. `scenarios/blank.toml` starts with none. `sim-web` starts paused when the
scenario has no drones or drones without an itinerary (or with `--paused`); press Play once the
fleet is planned. Reset reloads the scenario file, so drones placed by hand are lost.

Jammers and spoofers can be placed the same way. "Add jammer": set the deny radius, click the map.
"Add spoofer": set the radius and how far north the reported position is pulled, click the map.
Either is active from that moment and is also lost on Reset.

## Packages

| Package | Role |
|---|---|
| `sim-core` | The contract: messages, bus, clock, jamming physics, scenario file models |
| `drone` | Standalone 2D drone. Depends on `sim-core` only |
| `gnss-sim` | Clean signal from a synthetic or dataset source, corrupted by interference |
| `jammer-sim` | Jammers and spoofers; interference per drone from its distance |
| `jt-dataset` | Read-only loader for the Jammertest 2025 recordings |
| `telemetry-store` | ClickHouse (or in-memory) store for telemetry and anomalies; `sim-db` command |
| `detector` | Timestral forecast compared with what was observed |
| `operator-station` | The operator: stores telemetry, runs the detector, raises alerts, stops drones, asks the incident agent what to do, checks its route, sends routes |
| `runner` | Builds a simulation from a scenario file and runs the tick loop |
| `webui` | Map of the fleet, the danger zones and the safe zones, with run controls and incident handling |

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
which satellites are lost), from which the power is derived. Safe zones (`[[safe_zones]]`) and
the agent's settings (`[operator]`) are described under
[Stopping a drone and deciding what it does next](#stopping-a-drone-and-deciding-what-it-does-next).
