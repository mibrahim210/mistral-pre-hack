"""Shared contract for the 2D GNSS simulation: messages, bus, clock, physics, scenario."""

from typing import Protocol

from . import physics
from .bus import Bus, Handler, InProcessBus, Topics
from .messages import (
    BandInterference,
    Command,
    DroneState,
    DroneView,
    GnssEpoch,
    Interference,
    JammerInfo,
    SatObs,
    Telemetry,
    WorldSnapshot,
)
from .scenario import (
    DroneConfig,
    GnssConfig,
    JammerConfig,
    Scenario,
    WorldConfig,
    load_scenario,
)


class SimClock:
    """Simulated time. Never reads the wall clock."""

    def __init__(self, dt: float = 1.0) -> None:
        self.dt = dt
        self.ticks = 0

    @property
    def now(self) -> float:
        return self.ticks * self.dt

    def advance(self) -> float:
        self.ticks += 1
        return self.now


class SignalSource(Protocol):
    """Where the GNSS Sim gets its clean (un-jammed) per-satellite signal."""

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        """Clean observations for one drone at one second. Deterministic for a given seed."""
        ...


__all__ = [
    "BandInterference",
    "Bus",
    "Command",
    "DroneConfig",
    "DroneState",
    "DroneView",
    "GnssConfig",
    "GnssEpoch",
    "Handler",
    "InProcessBus",
    "Interference",
    "JammerConfig",
    "JammerInfo",
    "SatObs",
    "Scenario",
    "SignalSource",
    "SimClock",
    "Telemetry",
    "Topics",
    "WorldConfig",
    "WorldSnapshot",
    "load_scenario",
    "physics",
]
