"""Scenario file models. A scenario is a TOML file; see ``sim/scenarios/``."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from . import physics


class WorldConfig(BaseModel):
    width_m: float = 6000.0
    height_m: float = 4000.0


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


class Scenario(BaseModel):
    name: str = "scenario"
    seed: int = 0
    dt: float = 1.0
    duration_s: float | None = 900.0
    world: WorldConfig = Field(default_factory=WorldConfig)
    gnss: GnssConfig = Field(default_factory=GnssConfig)
    drones: list[DroneConfig] = Field(default_factory=list)
    jammers: list[JammerConfig] = Field(default_factory=list)


def load_scenario(path: str | Path) -> Scenario:
    with open(path, "rb") as fh:
        return Scenario.model_validate(tomllib.load(fh))
