"""Scenario file models. A scenario is a TOML file; see ``sim/scenarios/``."""

from __future__ import annotations

import math
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from . import physics
from .messages import OperatorMode


class WorldConfig(BaseModel):
    width_m: float = 6000.0
    height_m: float = 4000.0
    # Latitude/longitude of (0, 0), used only to store a GPS position. Default: Bleik, Norway.
    origin_lat: float = 69.2754
    origin_lon: float = 15.9687


class GnssConfig(BaseModel):
    source: Literal["synthetic", "dataset"] = "synthetic"
    # synthetic source
    n_sats: int = 22
    cn0_mean_dbhz: float = physics.NOMINAL_CN0_DBHZ
    cn0_spread_db: float = 3.0  # satellite-to-satellite difference in mean level
    cn0_noise_db: float = 0.3  # per-second jitter (std)
    cn0_drift_db: float = 0.5  # slow per-satellite wander (std)
    # dataset source
    dataset_root: str | None = None  # falls back to $JT_DATASET_ROOT
    dataset_test_id: str = "1.4.6"
    # both
    pos_noise_m: float = 1.5
    tracking_threshold_dbhz: float = physics.TRACKING_THRESHOLD_DBHZ
    min_sats_for_fix: int = 4


class DroneConfig(BaseModel):
    id: str
    waypoints: list[tuple[float, float]] = Field(min_length=1)
    speed_mps: float = 15.0
    loop: bool = False
    wind_mps: float = 0.5  # unknown disturbance; makes dead reckoning drift
    swarm_id: str | None = None
    ml_drift_mps: float = 0.12  # slow visual-inertial odometry drift in ML_NAV mode
    ml_speed_factor: float = 0.75  # speed multiplier in ML_NAV mode
    stop_on_zone_edge: bool = False  # optional onboard immediate rim-stop guard
    edge_drop_db: float = 3.5


SwarmFormation = Literal["wedge", "line_abreast", "diamond", "ring"]


class SwarmConfig(BaseModel):
    """A coordinated small drone swarm that expands into formation-offset ``DroneConfig``s."""

    id: str = "swarm-1"
    count: int = Field(default=6, ge=2, le=16)
    prefix: str = "s1"
    formation: SwarmFormation = "wedge"
    spacing_m: float = Field(default=250.0, gt=20.0)
    waypoints: list[tuple[float, float]] = Field(min_length=1)
    speed_mps: float = 15.0
    wind_mps: float = 0.5
    ml_drift_mps: float = 0.12
    ml_speed_factor: float = 0.75
    stop_on_zone_edge: bool | None = None
    edge_drop_db: float = 3.5


class JammerConfig(BaseModel):
    """Give either ``power_w`` or ``deny_radius_m`` (power is then derived)."""

    id: str
    x: float
    y: float
    power_w: float | None = None
    deny_radius_m: float | None = None
    bands: list[str] = Field(default_factory=lambda: ["L1"])
    start_s: float = 0.0
    end_s: float | None = None
    path_loss_exponent: float = 2.0

    @model_validator(mode="after")
    def _power_or_radius(self) -> JammerConfig:
        if (self.power_w is None) == (self.deny_radius_m is None):
            raise ValueError("give exactly one of power_w or deny_radius_m")
        return self


class SpooferConfig(BaseModel):
    """A transmitter of fake satellite signals. Receivers inside ``radius_m`` are captured:
    their reported position walks away from the truth towards the offset below, while signal
    strength rises slightly and becomes the same on every satellite."""

    id: str
    x: float
    y: float
    radius_m: float = 500.0
    offset_x_m: float = 0.0  # where the false position ends up, relative to the truth
    offset_y_m: float = 300.0
    drift_mps: float = 3.0  # how fast the false position walks away once captured
    cn0_boost_db: float = 4.0  # fake signals arrive this much above the clean mean
    start_s: float = 0.0
    end_s: float | None = None


class OperatorConfig(BaseModel):
    # "auto": ClickHouse when CLICKHOUSE_HOST is configured, otherwise in memory
    store: Literal["auto", "memory", "clickhouse"] = "auto"
    flush_every_s: float = 5.0  # telemetry is written to the store in batches
    detect: bool = True
    detect_every_s: float = 5.0
    detector: dict[str, Any] = Field(default_factory=dict)  # see detector.DetectorConfig
    # on a fresh anomaly on a drone flying its mission: send HOLD and open an incident
    auto_hold: bool = True
    # who explains an incident. "auto": Mistral when MISTRAL_API_KEY is set, else "stub"
    # (a local, deterministic explanation); "off": no explanation
    agent: Literal["auto", "mistral", "stub", "off"] = "auto"
    agent_model: str | None = None  # None: $MISTRAL_MODEL, else "mistral-large-latest"
    agent_timeout_s: float = 60.0  # per Mistral call; on timeout the stub answers instead
    # "standard": per-drone Timestral incidents; "triangulate_map": rim-stop + RF triangulation
    mode: OperatorMode = "standard"
    immediate_edge_stop: bool = False  # auto-enabled when mode == "triangulate_map"
    edge_cn0_drop_db: float = 3.5  # 1 Hz rim-stop trigger below drone's clean C/N0 baseline
    edge_persist_s: int = Field(default=2, ge=1)
    triangulate_every_s: float = Field(default=2.0, gt=0.0)
    decision_collect_s: float = Field(default=10.0, ge=0.0)
    rf_cell_size_m: float = Field(default=150.0, gt=10.0)
    include_map_image: bool = False


class Scenario(BaseModel):
    name: str = "scenario"
    seed: int = 0
    dt: float = 1.0
    duration_s: float | None = 900.0
    world: WorldConfig = Field(default_factory=WorldConfig)
    gnss: GnssConfig = Field(default_factory=GnssConfig)
    drones: list[DroneConfig] = Field(default_factory=list)
    swarms: list[SwarmConfig] = Field(default_factory=list)
    jammers: list[JammerConfig] = Field(default_factory=list)
    spoofers: list[SpooferConfig] = Field(default_factory=list)
    operator: OperatorConfig = Field(default_factory=OperatorConfig)
    # UTC time of ts=0 in the store; default: the moment the run starts
    start_time: datetime | None = None


def _formation_offsets(formation: SwarmFormation, count: int, spacing: float) -> list[tuple[float, float]]:
    """Local ``(along_track, across_track)`` offsets in metres for ``count`` drones."""
    if formation == "line_abreast":
        mid = (count - 1) / 2.0
        return [(0.0, (i - mid) * spacing) for i in range(count)]
    if formation == "ring":
        radius = spacing / (2.0 * math.sin(math.pi / count))
        return [
            (radius * math.cos(2.0 * math.pi * i / count), radius * math.sin(2.0 * math.pi * i / count))
            for i in range(count)
        ]
    if formation == "diamond":
        # Concentric diamond points so small swarms form a classic diamond and larger swarms wrap cleanly
        s = spacing
        template = [
            (s, 0.0),
            (0.0, s),
            (0.0, -s),
            (-s, 0.0),
            (0.5 * s, 1.5 * s),
            (0.5 * s, -1.5 * s),
            (-0.5 * s, 1.5 * s),
            (-0.5 * s, -1.5 * s),
            (2.0 * s, 0.0),
            (-2.0 * s, 0.0),
            (0.0, 2.0 * s),
            (0.0, -2.0 * s),
            (1.0 * s, 2.0 * s),
            (1.0 * s, -2.0 * s),
            (-1.0 * s, 2.0 * s),
            (-1.0 * s, -2.0 * s),
        ]
        return template[:count]
    # wedge: V-chevron pointing along +along_track with unique lateral lanes for every drone
    offsets: list[tuple[float, float]] = []
    if count % 2 == 1:
        offsets.append((0.0, 0.0))
        rank = 1
        while len(offsets) < count:
            offsets.append((-0.7 * rank * spacing, rank * spacing))
            offsets.append((-0.7 * rank * spacing, -rank * spacing))
            rank += 1
    else:
        rank = 0
        while len(offsets) < count:
            lat = (rank + 0.5) * spacing
            offsets.append((-0.7 * rank * spacing, lat))
            offsets.append((-0.7 * rank * spacing, -lat))
            rank += 1
    return offsets[:count]


def _clamp(val: float, lo: float, hi: float) -> float:
    return min(max(val, lo), hi)


def expand_swarm(
    swarm: SwarmConfig,
    world: WorldConfig,
    *,
    default_edge_stop: bool = False,
) -> list[DroneConfig]:
    """Expand one :class:`SwarmConfig` into deterministic formation-offset :class:`DroneConfig`s."""
    wps = [(float(x), float(y)) for x, y in swarm.waypoints]
    if len(wps) >= 2:
        dx = wps[1][0] - wps[0][0]
        dy = wps[1][1] - wps[0][1]
        theta = math.atan2(dy, dx) if math.hypot(dx, dy) > 1e-6 else 0.0
    else:
        theta = 0.0
    ct, st = math.cos(theta), math.sin(theta)
    edge_stop = default_edge_stop if swarm.stop_on_zone_edge is None else swarm.stop_on_zone_edge
    out: list[DroneConfig] = []
    for idx, (along, across) in enumerate(
        _formation_offsets(swarm.formation, swarm.count, swarm.spacing_m), start=1
    ):
        ox = along * ct - across * st
        oy = along * st + across * ct
        member_wps = [
            (
                round(_clamp(wx + ox, 0.0, world.width_m), 2),
                round(_clamp(wy + oy, 0.0, world.height_m), 2),
            )
            for wx, wy in wps
        ]
        out.append(
            DroneConfig(
                id=f"{swarm.prefix}-{idx}",
                waypoints=member_wps,
                speed_mps=swarm.speed_mps,
                wind_mps=swarm.wind_mps,
                swarm_id=swarm.id,
                ml_drift_mps=swarm.ml_drift_mps,
                ml_speed_factor=swarm.ml_speed_factor,
                stop_on_zone_edge=edge_stop,
                edge_drop_db=swarm.edge_drop_db,
            )
        )
    return out


def expand_swarms(scenario: Scenario) -> list[DroneConfig]:
    """All drones of ``scenario``: individual ``scenario.drones`` followed by expanded
    ``scenario.swarms`` members."""
    default_edge = (
        scenario.operator.immediate_edge_stop or scenario.operator.mode == "triangulate_map"
    )
    out = list(scenario.drones)
    for swarm in scenario.swarms:
        out.extend(expand_swarm(swarm, scenario.world, default_edge_stop=default_edge))
    return out


def load_scenario(path: str | Path) -> Scenario:
    with open(path, "rb") as fh:
        return Scenario.model_validate(tomllib.load(fh))
