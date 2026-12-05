"""The operator: stores telemetry, runs the detector on what was stored, raises alerts, stops
drones on anomalies and asks an agent to explain them."""

from .agent import (
    AgentAnswer,
    AgentError,
    IncidentAgent,
    IncidentContext,
    MistralAgent,
    StubAgent,
    make_agent,
    summarize_telemetry,
)
from .station import OperatorStation, make_run_info

__all__ = [
    "AgentAnswer",
    "AgentError",
    "IncidentAgent",
    "IncidentContext",
    "MistralAgent",
    "OperatorStation",
    "StubAgent",
    "make_agent",
    "make_run_info",
    "summarize_telemetry",
]
