"""Scenario file models. A scenario is a TOML file; see ``sim/scenarios/``."""

from __future__ import annotations

import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from . import physics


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


class SafeZoneConfig(BaseModel):
    """A place a drone in trouble can be sent back to (base, rally point). Every drone's launch
    position is also treated as a safe zone, so a scenario without any still has one."""

    id: str
    x: float
    y: float
    radius_m: float = 150.0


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
    agent_model: str | None = None  # None: $MISTRAL_MODEL, else "mistral-medium-latest"
    agent_timeout_s: float = 60.0  # per Mistral call; on timeout the stub answers instead
    # How hard the model thinks before answering ("low", "medium", "high" on Mistral Large 4;
    # "none" or "high" on Small and Medium). None: $MISTRAL_REASONING_EFFORT, else not sent.
    agent_reasoning_effort: str | None = None
    # "propose": the agent's action waits for the operator to accept it; "execute": a proposed
    # route (new trajectory or return to a safe zone) is sent to the drone as soon as it lands
    agent_autonomy: Literal["propose", "execute"] = "propose"


class Scenario(BaseModel):
    name: str = "scenario"
    seed: int = 0
    dt: float = 1.0
    duration_s: float | None = 900.0
    world: WorldConfig = Field(default_factory=WorldConfig)
    gnss: GnssConfig = Field(default_factory=GnssConfig)
    drones: list[DroneConfig] = Field(default_factory=list)
    jammers: list[JammerConfig] = Field(default_factory=list)
    spoofers: list[SpooferConfig] = Field(default_factory=list)
    safe_zones: list[SafeZoneConfig] = Field(default_factory=list)
    operator: OperatorConfig = Field(default_factory=OperatorConfig)
    # UTC time of ts=0 in the store; default: the moment the run starts
    start_time: datetime | None = None


def load_scenario(path: str | Path) -> Scenario:
    with open(path, "rb") as fh:
        return Scenario.model_validate(tomllib.load(fh))
