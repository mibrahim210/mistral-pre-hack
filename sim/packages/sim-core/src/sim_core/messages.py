"""Messages exchanged between components. This file is the contract: change it with care.

Conventions
- ``ts`` is simulated time in seconds since the start of the scenario.
- Positions are ``(x, y)`` in metres on a flat 2D plane.
- Every per-drone message carries ``drone_id``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FlightMode = Literal["MISSION", "HOLD", "LANDING", "LANDED", "ARRIVED"]
CommandAction = Literal["HOLD", "RESUME", "LAND"]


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


class Interference(BaseModel):
    """What the Jammer Sim tells the GNSS Sim about one drone for one tick.

    ``bands`` may hold several entries for the same band (one per active jammer).
    An empty list means no interference.
    """

    ts: float
    drone_id: str
    bands: list[BandInterference] = Field(default_factory=list)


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


class DroneView(BaseModel):
    state: DroneState
    telemetry: Telemetry | None = None
    interference: Interference | None = None
    waypoints: list[tuple[float, float]] = Field(default_factory=list)


class WorldSnapshot(BaseModel):
    """Everything a viewer needs for one tick."""

    ts: float
    width_m: float
    height_m: float
    drones: list[DroneView] = Field(default_factory=list)
    jammers: list[JammerInfo] = Field(default_factory=list)
