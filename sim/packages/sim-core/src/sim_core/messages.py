"""Messages exchanged between components. This file is the contract: change it with care.

Conventions
- ``ts`` is simulated time in seconds since the start of the scenario.
- Positions are ``(x, y)`` in metres on a flat 2D plane.
- Every per-drone message carries ``drone_id``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

FlightMode = Literal["MISSION", "HOLD", "LANDING", "LANDED", "ARRIVED"]
CommandAction = Literal["HOLD", "RESUME", "LAND", "REROUTE"]
AnomalyKind = Literal["jamming_suspected", "spoofing_suspected", "signal_loss", "anomaly"]
IncidentStatus = Literal["analyzing", "awaiting_route", "resolved", "dismissed"]
# What the drone is caught in, as far as the operator can tell from the anomalies.
Threat = Literal["jamming", "spoofing", "interference"]
# What the incident agent recommends for a held drone:
# - "reroute": fly ``proposed_route``, a new trajectory to the mission's destination that stays
#   clear of the estimated zone;
# - "return_to_safe_zone": fly ``proposed_route`` back to the closest safe zone;
# - "hold": stay stopped where it is (no route is proposed).
AgentAction = Literal["reroute", "hold", "return_to_safe_zone"]


class DroneState(BaseModel):
    """Ground truth about a drone. Only the simulation may read this, never the operator."""

    ts: float
    drone_id: str
    x: float
    y: float
    heading_rad: float = 0.0
    speed_mps: float = 0.0
    mode: FlightMode = "MISSION"


class BandInterference(BaseModel):
    band: str
    j_s_db: float  # jammer-to-signal power ratio at the drone's antenna
    jammer_id: str


class SpoofEffect(BaseModel):
    """A spoofer's hold on one drone's receiver for one tick."""

    spoofer_id: str
    capture: float  # 0..1, share of the receiver's solution taken over by the fake signals
    offset_x: float  # metres the reported position is displaced by, at this tick
    offset_y: float
    cn0_dbhz: float  # level at which the fake signals arrive (same for every satellite)


class Interference(BaseModel):
    """What the Jammer Sim tells the GNSS Sim about one drone for one tick.

    ``bands`` may hold several entries for the same band (one per active jammer).
    An empty list means no jamming. ``spoof`` is None when no spoofer holds the drone.
    """

    ts: float
    drone_id: str
    bands: list[BandInterference] = Field(default_factory=list)
    spoof: SpoofEffect | None = None


class SatObs(BaseModel):
    sat_id: str  # e.g. "G04", "E11"
    system: str  # "G" GPS, "E" Galileo, ...
    band: str = "L1"
    cn0_dbhz: float | None = None  # None when not tracked
    tracked: bool = True


class GnssEpoch(BaseModel):
    """What the drone's receiver measures in one second."""

    ts: float
    drone_id: str
    sats: list[SatObs] = Field(default_factory=list)
    fix_valid: bool = False
    x: float | None = None  # reported position, None without a fix
    y: float | None = None


class Telemetry(BaseModel):
    """What the drone believes and sends to the operator.

    The aggregate columns match the existing ``gnss_telemetry`` ClickHouse table.
    """

    ts: float
    drone_id: str
    x: float  # estimated position, not the truth
    y: float
    fix_valid: bool
    mode: FlightMode = "MISSION"
    avg_cn0: float | None = None
    min_cn0: float | None = None
    cn0_std: float | None = None
    sat_count: int = 0
    # the per-satellite detail behind the aggregates
    sats: list[SatObs] = Field(default_factory=list)
    # index of the route waypoint the drone is heading to; None once it has nowhere to go.
    # Not stored: the operator reads it from the latest message only.
    target_index: int | None = None


class Command(BaseModel):
    """An order from the operator. ``REROUTE`` replaces the drone's route with ``waypoints``."""

    ts: float
    drone_id: str
    action: CommandAction
    waypoints: list[tuple[float, float]] | None = None  # REROUTE only


class JammerInfo(BaseModel):
    """A jammer as shown on the map, with its danger zone."""

    jammer_id: str
    x: float
    y: float
    active: bool
    bands: list[str]
    power_w: float
    deny_radius_m: float  # inside: satellites drop below the tracking threshold
    degrade_radius_m: float  # inside: signal strength is visibly reduced


class SpooferInfo(BaseModel):
    """A spoofer as shown on the map."""

    spoofer_id: str
    x: float
    y: float
    active: bool
    radius_m: float  # inside: receivers are captured


class SafeZoneInfo(BaseModel):
    """A place known to be safe for a drone to fly back to and wait at (base, rally point)."""

    zone_id: str
    x: float
    y: float
    radius_m: float = 150.0


class RunInfo(BaseModel):
    """Identifies one simulation run in the store and maps simulated time to real time."""

    run_id: str
    scenario: str
    start_time: datetime  # UTC; a row's timestamp is start_time + ts seconds
    origin_lat: float  # latitude/longitude of world (0, 0)
    origin_lon: float


class Anomaly(BaseModel):
    """The operator's detector found the observed signal far from what was forecast."""

    ts: float
    drone_id: str
    signal: str  # which series, e.g. "avg_cn0"
    kind: AnomalyKind
    score: float  # how far outside the forecast band, in band widths; >= 1 means clearly outside
    observed: float | None = None
    predicted: float | None = None  # forecast median
    lo: float | None = None  # forecast band
    hi: float | None = None
    message: str = ""


class ForecastBand(BaseModel):
    """A forecast for one signal of one drone, for drawing against the observed values."""

    drone_id: str
    signal: str
    issued_ts: float  # last observation the forecast was allowed to see
    start_ts: float  # time of the first forecast value
    step_s: float
    median: list[float]
    lo: list[float]
    hi: list[float]


class Incident(BaseModel):
    """The operator stopped a drone on an anomaly and needs a new itinerary for it.

    ``analyzing`` while the agent works on an explanation, then ``awaiting_route``. The agent
    also recommends an ``action`` (see :data:`AgentAction`), with a ``proposed_route`` unless it
    is "hold". Sending the drone a route resolves the incident, whether the operator accepts
    the proposal (``applied_action`` is then set) or draws another one; the operator may also
    dismiss it as a false alarm. Positions are what the drone reported, never the truth.
    """

    incident_id: str
    drone_id: str
    opened_ts: float
    status: IncidentStatus
    anomalies: list[Anomaly] = Field(default_factory=list)
    hold_x: float  # reported position when the hold was sent
    hold_y: float
    route: list[tuple[float, float]] = Field(default_factory=list)  # itinerary at the time
    target_index: int | None = None  # waypoint it was heading to, if known
    threat: Threat | None = None  # what the drone is caught in
    agent: str = ""  # "mistral:<model>", "stub", "off", or "stub (mistral failed: ...)"
    summary: str = ""  # one-line headline
    explanation: str = ""  # what the problem is and where on the itinerary
    request: str = ""  # the agent's ask to the operator for a new itinerary
    avoid_x: float | None = None  # estimated zone to avoid, None if unknown
    avoid_y: float | None = None
    avoid_radius_m: float | None = None
    action: AgentAction | None = None  # the agent's recommendation; None until it answered
    # the trajectory proposed with "reroute" / "return_to_safe_zone", from the hold position
    # (which is not repeated in it); None with "hold"
    proposed_route: list[tuple[float, float]] | None = None
    safe_zone_id: str | None = None  # where "return_to_safe_zone" leads
    # set when the proposal was applied: by the operator, or at once with agent_autonomy="execute"
    applied_action: AgentAction | None = None
    resolved_ts: float | None = None
    new_route: list[tuple[float, float]] | None = None


class DroneView(BaseModel):
    state: DroneState
    telemetry: Telemetry | None = None
    interference: Interference | None = None
    waypoints: list[tuple[float, float]] = Field(default_factory=list)  # current route
    target_index: int | None = None  # index into waypoints the drone is heading to
    anomalies: list[Anomaly] = Field(default_factory=list)  # currently raised for this drone
    forecasts: list[ForecastBand] = Field(default_factory=list)  # latest per signal


class WorldSnapshot(BaseModel):
    """Everything a viewer needs for one tick."""

    ts: float
    width_m: float
    height_m: float
    drones: list[DroneView] = Field(default_factory=list)
    jammers: list[JammerInfo] = Field(default_factory=list)
    spoofers: list[SpooferInfo] = Field(default_factory=list)
    safe_zones: list[SafeZoneInfo] = Field(default_factory=list)
    alerts: list[Anomaly] = Field(default_factory=list)  # recent anomaly log, newest last
    # open incidents and the most recent closed ones, oldest first
    incidents: list[Incident] = Field(default_factory=list)
    store: str = "none"  # where the operator keeps telemetry: "memory", "clickhouse" or "none"
