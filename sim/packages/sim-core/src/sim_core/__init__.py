"""Shared contract for the 2D GNSS simulation: messages, bus, clock, physics, scenario."""

from typing import Protocol

from . import physics
from .bus import Bus, Handler, InProcessBus, Topics
from .messages import (
    AgentAction,
    Anomaly,
    AnomalyKind,
    BandInterference,
    Command,
    DroneState,
    DroneView,
    ForecastBand,
    GnssEpoch,
    Incident,
    Interference,
    JammerInfo,
    RunInfo,
    SafeZoneInfo,
    SatObs,
    SpoofEffect,
    SpooferInfo,
    Telemetry,
    Threat,
    WorldSnapshot,
)
from .scenario import (
    DroneConfig,
    GnssConfig,
    JammerConfig,
    OperatorConfig,
    SafeZoneConfig,
    Scenario,
    SpooferConfig,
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
    "AgentAction",
    "Anomaly",
    "AnomalyKind",
    "BandInterference",
    "Bus",
    "Command",
    "DroneConfig",
    "DroneState",
    "DroneView",
    "ForecastBand",
    "GnssConfig",
    "GnssEpoch",
    "Handler",
    "InProcessBus",
    "Incident",
    "Interference",
    "JammerConfig",
    "JammerInfo",
    "OperatorConfig",
    "RunInfo",
    "SafeZoneConfig",
    "SafeZoneInfo",
    "SatObs",
    "Scenario",
    "SignalSource",
    "SimClock",
    "SpoofEffect",
    "SpooferConfig",
    "SpooferInfo",
    "Telemetry",
    "Threat",
    "Topics",
    "WorldConfig",
    "WorldSnapshot",
    "load_scenario",
    "physics",
]
