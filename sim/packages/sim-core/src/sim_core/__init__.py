"""Shared contract for the 2D GNSS simulation: messages, bus, clock, physics, scenario."""

from typing import Protocol

from . import physics
from .bus import Bus, Handler, InProcessBus, Topics
from .messages import (
    Anomaly,
    AnomalyKind,
    BandInterference,
    Command,
    CommandAction,
    DecisionOption,
    DecisionOptionKind,
    DecisionStatus,
    DroneState,
    DroneView,
    EmitterEstimate,
    FlightMode,
    ForecastBand,
    GnssEpoch,
    Incident,
    Interference,
    JammerInfo,
    MapCell,
    NavMode,
    OperatorMode,
    RunInfo,
    SatObs,
    SpoofEffect,
    SpooferInfo,
    SwarmDecision,
    Telemetry,
    WorldSnapshot,
)
from .scenario import (
    DroneConfig,
    GnssConfig,
    JammerConfig,
    OperatorConfig,
    Scenario,
    SpooferConfig,
    SwarmConfig,
    SwarmFormation,
    WorldConfig,
    expand_swarm,
    expand_swarms,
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
    "Anomaly",
    "AnomalyKind",
    "BandInterference",
    "Bus",
    "Command",
    "CommandAction",
    "DecisionOption",
    "DecisionOptionKind",
    "DecisionStatus",
    "DroneConfig",
    "DroneState",
    "DroneView",
    "EmitterEstimate",
    "FlightMode",
    "ForecastBand",
    "GnssConfig",
    "GnssEpoch",
    "Handler",
    "InProcessBus",
    "Incident",
    "Interference",
    "JammerConfig",
    "JammerInfo",
    "MapCell",
    "NavMode",
    "OperatorConfig",
    "OperatorMode",
    "RunInfo",
    "SatObs",
    "Scenario",
    "SignalSource",
    "SimClock",
    "SpoofEffect",
    "SpooferConfig",
    "SpooferInfo",
    "SwarmConfig",
    "SwarmDecision",
    "SwarmFormation",
    "Telemetry",
    "Topics",
    "WorldConfig",
    "WorldSnapshot",
    "expand_swarm",
    "expand_swarms",
    "load_scenario",
    "physics",
]
