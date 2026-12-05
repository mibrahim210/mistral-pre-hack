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
uv run sim --scenario scenarios/single_jammer.toml    # headless, prints telemetry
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

## Packages

| Package | Role |
|---|---|
| `sim-core` | The contract: messages, bus, clock, jamming physics, scenario file models |
| `drone` | Standalone 2D drone. Depends on `sim-core` only |
| `gnss-sim` | Clean signal from a synthetic or dataset source, corrupted by interference |
| `jammer-sim` | Jammers and their danger zones; interference per drone from its distance |
| `jt-dataset` | Read-only loader for the Jammertest 2025 recordings |
| `operator-stub` | Receives telemetry, sends commands |
| `runner` | Builds a simulation from a scenario file and runs the tick loop |
| `webui` | Map of the fleet and the danger zones, with run controls |

## One tick

1. Each drone moves and publishes its true position.
2. The jammer simulator computes the jammer-to-signal ratio at each drone.
3. The GNSS simulator corrupts each drone's clean signal and publishes what its receiver sees.
4. Each drone updates its position estimate and sends telemetry to the operator.

The drone steers from its *estimated* position. With a good fix it stays on route; inside a
danger zone it dead-reckons and drifts.

## Scenario files

See `scenarios/`. A jammer is defined by `power_w`, or by `deny_radius_m` (the distance inside
which satellites are lost), from which the power is derived.
