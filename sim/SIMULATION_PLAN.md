# Simulation plan: GNSS, jammer and drone

## Goal

Build a closed-loop simulation in which a drone flies a route, receives simulated GNSS data, and
forwards it to the operator system, while a simulated jammer watches where the drone is and
corrupts the GNSS data accordingly. The Jammertest 2025 dataset (`data/Static/`) supplies the
realistic signal behaviour for both the clean and the corrupted state.

Unlike the current replay (a fixed recording played back on a timeline), interference here depends
on **where the drone is**: fly towards the jammer and the signal degrades, fly away and it recovers.

Three fixed constraints:

- Everything is Python, managed with `uv`.
- The world is **2D**: a flat map, no altitude.
- The **drone is a standalone component**. It runs on its own with nothing else started, and the
  design allows several drones later without rework.

## Status

Implemented on branch `sim-2d` under `sim/`: milestones 1 to 5 and 7, a web UI, and three things
added after the first version of this plan:

- **Telemetry in ClickHouse.** The operator writes every telemetry message to ClickHouse (or to
  memory when no service is configured) and reads it back for detection.
- **Detection with Timestral.** The operator forecasts each drone's signals and raises an alert
  when what was observed stays far from the forecast, labelled as suspected jamming, signal loss
  or spoofing.
- **Spoofing** (part of milestone 8). A spoofer captures receivers in its radius: the fix stays
  valid, signal strength rises and becomes the same on every satellite, and the reported position
  walks away from the truth.

Not done: milestone 6 (link to the existing backend) and meaconing. See `sim/README.md` for how
to run it.

Differences from the plan as first written:

- The bus is synchronous and in-process rather than asyncio. A run is deterministic and the
  drone-to-operator link does not cross a process boundary yet.
- The dataset package is `jt-dataset` (module `jt_dataset`).
- A jammer can be given a `deny_radius_m` instead of a power; the power is derived. Jammers can be
  added and removed while a run is in progress.
- Scenarios use a path-loss exponent of 4 rather than free space (2), so a danger zone stays local
  on a map a few kilometres wide. In free space the degraded zone is about five times the deny
  radius.
- The model reacts to distance gradually. The real receiver, facing a jammer that is switched on
  at full power, drops in one second. The static validation run reproduces the clean level, the
  total loss during the attack and the return afterwards, but not the one or two seconds at about
  20 dB-Hz that precede the loss, and it recovers in 2 to 5 s where the recordings take 2 to 40 s.

## Architecture

```mermaid
flowchart TD
    SYN[Synthetic generator<br/>light noise, seeded] -- clean signal --> GNSS[GNSS Sim]
    DS[Dataset<br/>data/Static] -- clean baseline<br/>and noise statistics --> GNSS
    DS -- attack profiles --> JAM[Jammer Sim]
    subgraph Simulation
        JAM -- corrupt: interference per band --> GNSS
        GNSS -- GNSS epoch, 1 Hz --> DRONE[Drone]
        JAM -. read true position .-> DRONE
    end
    DRONE -- telemetry --> OP[Operator system]
    OP -- approved command --> DRONE
```

| Component | Owns | Reads | Produces |
|---|---|---|---|
| **Dataset loader** | Parsing of `.25O` and `.json` files | `data/Static/` (read-only) | Clean baseline series and attack profiles |
| **GNSS Sim** | What the receiver would measure with no attack, from a synthetic or dataset source | Signal source, drone true position, interference from Jammer Sim | One `GnssEpoch` per second |
| **Jammer Sim** | Jammer position, power, bands, on/off schedule | Drone true position, attack profiles | One `Interference` per second |
| **Drone** | Its id, true position, route, estimated position. Standalone. | `GnssEpoch`, operator commands (both optional) | `DroneState`, and `Telemetry` to the operator |
| **Operator system** | Out of scope here: a stub first, the existing backend later | `Telemetry` | Commands |

## The world is 2D

- Positions are `(x, y)` in metres on a flat plane with an arbitrary origin. No altitude, no
  latitude/longitude, no Earth curvature.
- Drones and jammers are points on that plane. A drone also has a heading (one angle) and a speed.
- Distance between a drone and a jammer is plain Euclidean distance, and it is the only geometry
  the jamming model needs.
- Satellites are **not** placed in the world. They are a list of signals with a strength each, so
  the reported position is the true `(x, y)` plus noise, not a position solved from satellites.
- If a map view is added later, a single reference point converts `(x, y)` to latitude/longitude
  for display only.

## The drone component

The `drone` package depends only on `sim-core` (messages, clock, bus). It does not import the GNSS
or jammer simulators and does not know whether they exist.

- **Runs alone:** `uv run drone --route route.toml` flies the route and publishes its state. With
  no GNSS input it simply reports that it has no fix and navigates by dead reckoning.
- **Inputs, all optional:** `GnssEpoch` addressed to it, and operator commands.
- **Outputs:** `DroneState` (true position, for the simulators) and `Telemetry` (what it believes,
  for the operator).
- **Two positions, kept apart:** the *true* position, which only the simulation may read, and the
  *estimated* position, which is all the drone itself and the operator ever see.

Ready for several drones from day one, even though v1 runs one:

- Every drone has a `drone_id`, and every message carries it.
- The simulators hold no single "the drone": the Jammer Sim computes interference per drone from
  each one's position, and the GNSS Sim produces one epoch stream per drone, each with its own
  noise seed.
- A scenario file lists drones as an array, so adding a second one is a configuration change.

## One simulation tick (1 Hz, matching the dataset)

Steps 2 to 4 repeat for each drone.

1. **Each drone** advances along its route and publishes its *true* `(x, y)`.
2. **Jammer Sim** reads the true position, computes distance to each active jammer, and outputs
   the interference level per frequency band.
3. **GNSS Sim** builds the clean epoch for this second, applies the interference, and outputs the
   corrupted `GnssEpoch`.
4. **Drone** consumes the epoch, updates its *estimated* position, and sends `Telemetry` to the
   operator.

The clock is simulated, not wall-clock, so a run is deterministic for a given seed and can run
faster than real time.

## Two data sources: synthetic and real

The GNSS Sim gets its clean signal from a `SignalSource`, chosen per scenario. Both sources produce
the same per-satellite output, so the jammer, drone and operator never know which one is in use.

| Source | What it produces | Use it for |
|---|---|---|
| `synthetic` | Generated data: a fixed set of satellites, each with a steady C/N0 plus a small amount of random noise | Runs of any length, tests, demos that must be repeatable, working without the dataset on disk |
| `dataset` | The real clean stretches from the Jammertest recordings | Realism, and checking that the synthetic source looks like the real thing |

**Synthetic source.** Defaults are taken from the real clean data so the fake signal is plausible:

- Satellite count and mean C/N0 per satellite match a clean stretch (about 22 GPS + Galileo
  satellites averaging about 39.5 dB-Hz in test 1.4.6).
- Noise is deliberately light: a slow per-satellite drift plus small per-second jitter, both set
  in the scenario file (`cn0_noise_db`, default well under 1 dB) and measured from the dataset
  rather than guessed.
- Position noise is metre-level and also configurable (`pos_noise_m`).
- A seed makes every run reproducible.

The corruption model below applies identically to both sources. A third option, replaying a real
*attack* recording unchanged (no Jammer Sim), stays available as a reference mode for validation.

## How the dataset feeds each simulator

**GNSS Sim: clean baseline (the `dataset` source).** Each recording has about 3 to 4 minutes of
clean signal before its attack window. From those stretches we extract, per satellite, the signal
strength (C/N0) series and the number of satellites tracked. The simulator loops and stitches
these stretches to produce a clean stream of any length. Position is the drone's true `(x, y)` plus
metre-level noise. The same stretches supply the noise statistics for the synthetic source.

**Jammer Sim: attack profiles.** From inside the attack windows we extract how the receiver
actually degraded: size of the C/N0 drop, how fast it happens, the level at which a satellite is
lost, and how recovery looks. These calibrate the corruption model below.

Constraints from the data:

- Only 10 of the 20 `.25O` files contain C/N0. Usable jamming runs: 1.3.10, 1.4.5, 1.4.6, 1.8.1.
- Label times are Norwegian local time; observation files are GPS time (`GPS = local - 2 h + 18 s`).
- The recording is from a static antenna in Norway, so satellite geometry is that site's, not the
  drone's. Accepted for v1: we reuse signal behaviour, not geometry.
- The dataset does not give the distance between the jammer and the antenna, so the jammer's
  effective range in the simulation is a configuration choice, not something we can derive.

## Corruption model

Jamming only in v1. For each jammer and each band it covers:

1. **Received jammer power** from transmit power and distance, using free-space path loss.
2. **Effective C/N0** per satellite from the clean C/N0 and the jammer-to-signal ratio `J/S`
   (standard textbook approximation, to be checked against the dataset):

   `C/N0_eff = -10 * log10( 10^(-C/N0 / 10) + 10^(J/S / 10) / (Q * Rc) )`

   with `Rc` the code chipping rate and `Q` a factor depending on the jammer waveform.
3. **Loss of tracking** when `C/N0_eff` falls below a threshold taken from the dataset. In test
   1.4.6 satellites disappear at about 19 to 20 dB-Hz.
4. **Loss of fix** when fewer than 4 satellites remain. The drone then dead-reckons and its
   estimated position drifts from its true position.

Validation: place the simulated drone at a fixed point with a jammer switched on at a set time and
compare against the real recording. For 1.4.6 the real drop is 39.5 to about 20 dB-Hz within 2 s,
then total L1 loss until the jammer stops.

## Messages

Defined once in a shared package, as Pydantic models.

| Message | Fields |
|---|---|
| `DroneState` | `ts`, `drone_id`, true `x`/`y`, heading, speed, flight mode |
| `Interference` | `ts`, `drone_id`, per band: `j_s_db`, source jammer id |
| `GnssEpoch` | `ts`, `drone_id`, per satellite: `sat_id`, `system`, `band`, `cn0_dbhz`, `tracked`; plus `fix_valid`, reported `x`/`y` |
| `Telemetry` | `ts`, `drone_id`, estimated `x`/`y`, `fix_valid`, and the aggregates the existing pipeline already uses: `avg_cn0`, `min_cn0`, `cn0_std`, `sat_count` |

`Telemetry` deliberately matches the columns of the existing `gnss_telemetry` ClickHouse table so
the forecast and agent can consume simulated data unchanged.

Transport: components talk through a small `Bus` interface. v1 uses an in-process asyncio
implementation, so the whole simulation runs as one command. The drone-to-operator link is the
only one that crosses a process boundary (WebSocket or HTTP).

## Project layout (uv workspace)

```
pyproject.toml            # workspace root, shared dev tools (ruff, pytest)
uv.lock
packages/
  sim-core/               # messages, simulated clock, Bus interface, geometry helpers
  jt-dataset/             # RINEX + JSON loader, baseline and attack-profile extraction
  gnss-sim/
  jammer-sim/
  drone/                  # standalone: route following, position estimate, telemetry;
                          # depends on sim-core only, has its own `drone` command
  operator-station/       # stores telemetry, runs the detector, raises alerts
  telemetry-store/        # ClickHouse or in-memory store, `sim-db` command
  detector/               # Timestral forecast compared with what was observed
  runner/                 # wires everything from a scenario file, CLI entry point
  webui/                  # map of the fleet and the danger zones, run controls
scenarios/
  single_jammer.toml      # source (synthetic | dataset), noise levels, seed,
                          # [[drones]] id + route, [[jammers]] x/y/power/bands/schedule
```

uv usage:

- `uv init` at the root, then `uv init --package packages/<name>` per component, listed under
  `[tool.uv.workspace] members = ["packages/*"]`.
- `uv python pin 3.12` (the system Python is 3.9).
- `uv add <dep> --package <name>` for dependencies; `uv add --dev ruff pytest` at the root.
- `uv run sim --scenario scenarios/single_jammer.toml` to run everything; `uv run drone ...` to run
  a drone alone; `uv run pytest` to test.
- No `pip`, no `requirements.txt`, no manually managed virtualenvs.

## Milestones

| # | Deliverable | Done when |
|---|---|---|
| 1 | Workspace skeleton, `sim-core` messages, clock and bus | `uv run pytest` passes; an empty tick loop runs |
| 2 | `dataset` loader | Baseline and attack profile extracted for 1.4.6; numbers match `DATASET_NOTES.md` |
| 2b | `drone` standalone, 2D | `uv run drone` flies a waypoint route alone and publishes `DroneState`; the package imports nothing but `sim-core` |
| 3 | `gnss-sim` with the `synthetic` source + the drone + `operator-stub` | Operator stub prints stable telemetry at about 39 dB-Hz with a valid fix; same seed gives the same run |
| 3b | `gnss-sim` `dataset` source | Switching `source` in the scenario file changes nothing downstream; synthetic mean and noise sit within tolerance of the real clean data |
| 4 | `jammer-sim` and corruption model | C/N0 falls as the drone approaches the jammer and recovers as it leaves, with either source |
| 5 | Validation against the dataset | Static-drone run reproduces the 1.4.6 drop and loss within agreed tolerance |
| 6 | Operator link to the existing backend | Simulated telemetry appears in ClickHouse and drives a forecast |
| 7 | Later: several drones | Two drones in one scenario get different interference according to their own distance to the jammer |
| 8 | Later: spoofing and meaconing | Reported position is pulled away from true position while C/N0 stays healthy |

## Web UI

`uv run sim-web --scenario scenarios/fleet.toml` serves a single page: a 2D map with each jammer's
deny zone and degraded zone, each drone's true and estimated position, its route, and a fleet table
(mode, fix, satellites, C/N0, position error, J/S) with Hold, Resume and Land buttons. Play, pause,
step, reset and speed are in the header.

The backend already accepts `POST /api/jammers` and `DELETE /api/jammers/{id}`. Drawing a danger
zone on the map is the next step and only needs the front-end part.

## Open questions

1. **Operator interface.** Should telemetry go straight into the existing FastAPI backend in
   `mistral-pre-hack/`, into ClickHouse, or to a new service? Milestone 6 depends on this.
2. **Drone model.** A 2D point following waypoints at constant speed (assumed here). The existing
   project drives a 3D ArduPilot simulator; connecting the two would need a mapping from 2D, and
   is not planned.
3. **Jammer range.** What radius should a 50 W jammer deny in the scenario? The dataset cannot
   answer this.
4. **Constellations.** GPS and Galileo L1 only, as in the existing pipeline (assumed here), or all
   seven systems in the recordings?
5. **Clean-data volume.** A few minutes of baseline per file means looping. Acceptable, or should
   we decode the `.sbf` files to recover C/N0 for the other 10 recordings?
