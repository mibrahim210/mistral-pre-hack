"""The operator: stores telemetry, runs the detector on what was stored, raises alerts, stops
drones on anomalies, triangulates RF emitters and asks an agent for tactical options."""

from .agent import (
    AgentAnswer,
    AgentError,
    IncidentAgent,
    IncidentContext,
    MistralAgent,
    StubAgent,
    SwarmAgentAnswer,
    SwarmDecisionContext,
    make_agent,
    summarize_telemetry,
)
from .station import OperatorStation, make_run_info
from .triangulator import (
    RFMapper,
    compute_bypass_waypoints,
    compute_fallback_waypoints,
    compute_ml_transit_info,
    compute_probe_waypoints,
    compute_retarget_waypoints,
    render_operator_map_png,
    sort_emitters_for_swarm,
    summarize_rf_map,
)

__all__ = [
    "AgentAnswer",
    "AgentError",
    "IncidentAgent",
    "IncidentContext",
    "MistralAgent",
    "OperatorStation",
    "RFMapper",
    "StubAgent",
    "SwarmAgentAnswer",
    "SwarmDecisionContext",
    "compute_bypass_waypoints",
    "compute_fallback_waypoints",
    "compute_ml_transit_info",
    "compute_probe_waypoints",
    "compute_retarget_waypoints",
    "make_agent",
    "make_run_info",
    "render_operator_map_png",
    "sort_emitters_for_swarm",
    "summarize_rf_map",
    "summarize_telemetry",
]
