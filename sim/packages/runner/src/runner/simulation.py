"""The tick loop. One call to :meth:`Simulation.step` is one simulated second."""

from __future__ import annotations

from pathlib import Path

from drone import Drone
from gnss_sim import GnssSim, make_source
from jammer_sim import JammerSim
from operator_stub import OperatorStub
from sim_core import (
    DroneConfig,
    DroneState,
    DroneView,
    InProcessBus,
    Interference,
    JammerConfig,
    Scenario,
    SimClock,
    Topics,
    WorldSnapshot,
    load_scenario,
)


class Simulation:
    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.bus = InProcessBus()
        self.clock = SimClock(scenario.dt)
        self._states: dict[str, DroneState] = {}
        self._interference: dict[str, Interference] = {}
        self.bus.subscribe(Topics.state("*"), self._on_state)
        self.bus.subscribe(Topics.interference("*"), self._on_interference)

        self.operator = OperatorStub(self.bus)
        self.jammer = JammerSim(list(scenario.jammers), self.bus, gnss=scenario.gnss)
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
        snapshot = self.snapshot()
        self.clock.advance()
        return snapshot

    def snapshot(self) -> WorldSnapshot:
        ts = self.clock.now
        views = [
            DroneView(
                state=self._states[drone_id],
                telemetry=self.operator.latest.get(drone_id),
                interference=self._interference.get(drone_id),
                waypoints=list(self._drone_configs[drone_id].waypoints),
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
        )
