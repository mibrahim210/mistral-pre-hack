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
CommandAction = Literal["HOLD", "RESUME", "LAND"]
AnomalyKind = Literal["jamming_suspected", "spoofing_suspected", "signal_loss", "anomaly"]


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


class Command(BaseModel):
    ts: float
    drone_id: str
    action: CommandAction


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


class DroneView(BaseModel):
    state: DroneState
    telemetry: Telemetry | None = None
    interference: Interference | None = None
    waypoints: list[tuple[float, float]] = Field(default_factory=list)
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
    alerts: list[Anomaly] = Field(default_factory=list)  # recent anomaly log, newest last
    store: str = "none"  # where the operator keeps telemetry: "memory", "clickhouse" or "none"
