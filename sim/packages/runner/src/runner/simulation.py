"""The tick loop. One call to :meth:`Simulation.step` is one simulated second."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from drone import Drone
from gnss_sim import GnssSim, make_source
from jammer_sim import JammerSim
from operator_station import OperatorStation, make_run_info
from sim_core import (
    DroneConfig,
    DroneState,
    DroneView,
    InProcessBus,
    Interference,
    JammerConfig,
    NavMode,
    OperatorMode,
    Scenario,
    SimClock,
    SpooferConfig,
    SwarmConfig,
    SwarmDecision,
    Topics,
    WorldSnapshot,
    expand_swarm,
    expand_swarms,
    load_scenario,
)
from telemetry_store import TelemetryStore, make_store

if TYPE_CHECKING:
    from detector import Detector


class Simulation:
    def __init__(
        self,
        scenario: Scenario,
        store: TelemetryStore | None = None,
        detector: Detector | None = None,
    ) -> None:
        """``store`` and ``detector`` default to what ``scenario.operator`` asks for."""
        self.scenario = scenario
        self.bus = InProcessBus()
        self.clock = SimClock(scenario.dt)
        self._states: dict[str, DroneState] = {}
        self._interference: dict[str, Interference] = {}
        self.bus.subscribe(Topics.state("*"), self._on_state)
        self.bus.subscribe(Topics.interference("*"), self._on_interference)

        op = scenario.operator
        if store is None:
            store = make_store(op.store)
        if detector is None and op.detect:
            from detector import Detector  # imported late: it pulls in torch

            detector = Detector(op.detector)
        expanded = expand_swarms(scenario)
        self.operator = OperatorStation(
            self.bus,
            store,
            make_run_info(scenario),
            config=op,
            detector=detector,
            routes={cfg.id: list(cfg.waypoints) for cfg in expanded},
            world_width_m=scenario.world.width_m,
            world_height_m=scenario.world.height_m,
        )
        self.jammer = JammerSim(
            list(scenario.jammers),
            self.bus,
            gnss=scenario.gnss,
            spoofers=list(scenario.spoofers),
        )
        source = make_source(scenario.gnss, seed=scenario.seed)
        self.gnss = GnssSim(scenario.gnss, self.bus, source, seed=scenario.seed)
        self.drones: dict[str, Drone] = {}
        self._drone_configs: dict[str, DroneConfig] = {}
        self._next_seed = scenario.seed
        for cfg in expanded:
            self.add_drone(cfg, seed=self._next_seed)
            self._next_seed += 1

    @classmethod
    def from_file(cls, path: str | Path) -> Simulation:
        return cls(load_scenario(path))

    # ---- bus capture -------------------------------------------------
    def _on_state(self, _topic: str, message) -> None:
        self._states[message.drone_id] = message

    def _on_interference(self, _topic: str, message) -> None:
        self._interference[message.drone_id] = message

    # ---- world edits -------------------------------------------------
    def add_drone(self, config: DroneConfig, seed: int | None = None) -> None:
        if config.id in self.drones:
            raise ValueError(f"drone id already used: {config.id}")
        self.drones[config.id] = Drone(
            config, self.bus, seed=self.scenario.seed if seed is None else seed
        )
        self._drone_configs[config.id] = config
        self._states[config.id] = self.drones[config.id].state  # on the map before its first tick
        self.operator.assign_route(config.id, list(config.waypoints))

    def remove_drone(self, drone_id: str) -> None:
        """Take a drone out of the run. KeyError for an unknown drone."""
        del self.drones[drone_id]
        self._drone_configs.pop(drone_id, None)
        self._states.pop(drone_id, None)
        self._interference.pop(drone_id, None)
        self.operator.forget(drone_id, self.clock.now)

    def add_jammer(self, config: JammerConfig) -> None:
        self.jammer.add_jammer(config)

    def remove_jammer(self, jammer_id: str) -> None:
        self.jammer.remove_jammer(jammer_id)

    def add_spoofer(self, config: SpooferConfig) -> None:
        self.jammer.add_spoofer(config)

    def remove_spoofer(self, spoofer_id: str) -> None:
        self.jammer.remove_spoofer(spoofer_id)

    def send_command(self, drone_id: str, action: str) -> None:
        self.operator.send(drone_id, action, self.clock.now)

    def set_nav_mode(self, drone_id: str, nav_mode: NavMode) -> None:
        """Switch a single drone between GNSS and ML_NAV. KeyError for unknown drone."""
        if drone_id not in self.drones:
            raise KeyError(drone_id)
        self.operator.set_nav_mode(drone_id, nav_mode, self.clock.now)

    def add_swarm(self, config: SwarmConfig) -> list[str]:
        """Spawn a formation swarm into the running simulation. Returns added drone IDs."""
        default_edge = (
            self.operator.mode == "triangulate_map" or self.operator.config.immediate_edge_stop
        )
        members = expand_swarm(config, self.scenario.world, default_edge_stop=default_edge)
        for cfg in members:
            if cfg.id in self.drones:
                raise ValueError(f"drone id already used: {cfg.id}")
        added: list[str] = []
        for cfg in members:
            self.add_drone(cfg, seed=self._next_seed)
            self._next_seed += 1
            added.append(cfg.id)
        return added

    def send_swarm_command(
        self, swarm_id: str, action: str, nav_mode: NavMode | None = None
    ) -> list[str]:
        """Send a command to every drone belonging to ``swarm_id``."""
        members = [did for did, d in self.drones.items() if d.swarm_id == swarm_id]
        if not members:
            raise KeyError(swarm_id)
        if action == "SET_NAV_MODE":
            if nav_mode is None:
                raise ValueError("SET_NAV_MODE requires nav_mode")
            for did in members:
                self.operator.set_nav_mode(did, nav_mode, self.clock.now)
        else:
            for did in members:
                self.operator.send(did, action, self.clock.now)
        return members

    def set_mode(self, mode: OperatorMode) -> None:
        """Switch between ``standard`` and ``triangulate_map`` mode live."""
        self.operator.set_mode(mode, self.clock.now)
        edge_on = mode == "triangulate_map"
        for d in self.drones.values():
            d.set_edge_stop(edge_on)

    def execute_decision(self, decision_id: str, option_id: str) -> SwarmDecision:
        return self.operator.execute_swarm_option(decision_id, option_id, self.clock.now)

    def reanalyze_decision(self, decision_id: str) -> SwarmDecision:
        return self.operator.reanalyze_swarm_decision(decision_id, self.clock.now)

    def dismiss_decision(self, decision_id: str, resume: bool = True) -> SwarmDecision:
        return self.operator.dismiss_swarm_decision(decision_id, self.clock.now, resume=resume)

    def set_route(self, drone_id: str, waypoints: list[tuple[float, float]]) -> None:
        """Give a drone a new itinerary through the operator. KeyError for an unknown drone,
        ValueError for an empty route or a drone that is landing or landed."""
        drone = self.drones[drone_id]
        if not waypoints:
            raise ValueError("a route needs at least one waypoint")
        if drone.mode in ("LANDING", "LANDED"):
            raise ValueError(f"{drone_id} is {drone.mode.lower()}: it cannot take a route")
        self.operator.set_route(drone_id, waypoints, self.clock.now)

    def dismiss_incident(self, incident_id: str, resume: bool = True) -> None:
        """Close an incident as a false alarm. KeyError if unknown, ValueError if not open."""
        self.operator.dismiss_incident(incident_id, self.clock.now, resume=resume)

    def poll(self) -> bool:
        """Apply agent answers that landed since the last tick. True if anything changed."""
        return self.operator.poll_agents()

    # ---- time ----------------------------------------------------------
    @property
    def finished(self) -> bool:
        """A scenario with a duration runs for exactly that long, even once every drone has
        arrived (a parked drone still reports). Without one it ends when all drones are done."""
        duration = self.scenario.duration_s
        if duration is not None:
            return self.clock.now > duration
        return bool(self.drones) and all(d.finished for d in self.drones.values())

    def step(self) -> WorldSnapshot:
        ts = self.clock.now
        dt = 0.0 if self.clock.ticks == 0 else self.clock.dt
        for drone in self.drones.values():
            drone.step(ts, dt)
        self.jammer.step(ts)
        self.gnss.step(ts)
        for drone in self.drones.values():
            drone.report(ts)
        self.operator.tick(ts)
        snapshot = self.snapshot()
        self.clock.advance()
        return snapshot

    def close(self) -> None:
        """Write any telemetry still buffered and release the store."""
        self.operator.close()

    def snapshot(self) -> WorldSnapshot:
        ts = self.clock.now
        views = [
            DroneView(
                # the mode/nav_mode as they are now: a command taken while paused shows at once
                state=self._states[drone_id].model_copy(
                    update={
                        "mode": self.drones[drone_id].mode,
                        "nav_mode": self.drones[drone_id].nav_mode,
                        "swarm_id": self.drones[drone_id].swarm_id,
                    }
                ),
                telemetry=self.operator.latest.get(drone_id),
                interference=self._interference.get(drone_id),
                waypoints=self.drones[drone_id].waypoints,
                target_index=self.drones[drone_id].target_index,
                anomalies=self.operator.anomalies(drone_id),
                forecasts=self.operator.forecasts(drone_id),
            )
            for drone_id in self.drones
            if drone_id in self._states
        ]
        tri_mode = self.operator.mode == "triangulate_map"
        return WorldSnapshot(
            ts=ts,
            width_m=self.scenario.world.width_m,
            height_m=self.scenario.world.height_m,
            drones=views,
            jammers=self.jammer.info(ts),
            spoofers=self.jammer.spoofer_info(ts),
            alerts=list(self.operator.alerts),
            incidents=self.operator.incident_list(),
            store=self.operator.store.kind,
            mode=self.operator.mode,
            emitter_estimates=list(self.operator.emitter_estimates) if tri_mode else [],
            rf_map=list(self.operator.rf_map) if tri_mode else [],
            rf_cell_size_m=self.operator.config.rf_cell_size_m,
            swarm_decisions=self.operator.swarm_decision_list() if tri_mode else [],
        )
