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
    Scenario,
    SimClock,
    SpooferConfig,
    Topics,
    WorldSnapshot,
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
        self.operator = OperatorStation(
            self.bus, store, make_run_info(scenario), config=op, detector=detector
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
        for i, cfg in enumerate(scenario.drones):
            self.add_drone(cfg, seed=scenario.seed + i)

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
                state=self._states[drone_id],
                telemetry=self.operator.latest.get(drone_id),
                interference=self._interference.get(drone_id),
                waypoints=list(self._drone_configs[drone_id].waypoints),
                anomalies=self.operator.anomalies(drone_id),
                forecasts=self.operator.forecasts(drone_id),
            )
            for drone_id in self.drones
            if drone_id in self._states
        ]
        return WorldSnapshot(
            ts=ts,
            width_m=self.scenario.world.width_m,
            height_m=self.scenario.world.height_m,
            drones=views,
            jammers=self.jammer.info(ts),
            spoofers=self.jammer.spoofer_info(ts),
            alerts=list(self.operator.alerts),
            store=self.operator.store.kind,
        )
