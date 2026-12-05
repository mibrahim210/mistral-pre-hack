"""INTERFACE STUB - to be implemented. Keep the public names and signatures unchanged."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel


class ScenarioMeta(BaseModel):
    test_id: str
    description: str
    attack_types: list[str]  # keys of "interference_types" in the JSON
    bands: list[str]
    window_start_gps: datetime  # naive datetime on the GPS time scale
    window_end_gps: datetime
    obs_path: str  # the .25O file
    raw: dict  # the JSON as found


class Cn0Series(BaseModel):
    """1 Hz signal strength for one recording, on a gap-free grid."""

    test_id: str
    start_gps: datetime  # time of index 0
    n: int  # number of seconds
    sats: dict[str, list[float | None]]  # sat_id -> C/N0 per second, None when absent
    epoch_present: list[bool]  # False where the receiver wrote no epoch


class CleanBaseline(BaseModel):
    """The clean stretch before the attack window."""

    test_id: str
    n: int
    sats: dict[str, list[float | None]]


class NoiseStats(BaseModel):
    n_sats: float  # mean number of satellites with a value
    cn0_mean_dbhz: float  # mean over satellites and time
    cn0_spread_db: float  # std of per-satellite means
    cn0_noise_db: float  # std of second-to-second change / sqrt(2)
    cn0_drift_db: float  # std of per-satellite 30 s means around the satellite mean


class AttackProfile(BaseModel):
    test_id: str
    baseline_cn0_dbhz: float  # mean before the window
    trough_cn0_dbhz: float | None  # lowest per-second mean inside the window
    onset_s: float | None  # seconds from 10% to 90% of the drop
    last_cn0_before_loss_dbhz: float | None  # median last value of satellites that drop out
    sats_before: float
    min_sats_during: int
    seconds_without_obs: int  # seconds in the window with no satellite value
    recovery_s: float | None  # seconds after window end until mean is back within 3 dB


def dataset_root(root: str | Path | None = None) -> Path:
    """Resolve the ``Static`` folder: argument, else ``$JT_DATASET_ROOT``. Raises if missing."""
    raise NotImplementedError


def load_meta(test_id: str, root: str | Path | None = None) -> ScenarioMeta:
    raise NotImplementedError


def load_cn0(
    test_id: str,
    root: str | Path | None = None,
    systems: tuple[str, ...] = ("G", "E"),
    obs: str = "S1C",
) -> Cn0Series:
    raise NotImplementedError


def load_baseline(test_id: str, root: str | Path | None = None, margin_s: int = 10) -> CleanBaseline:
    """Clean stretch: from file start to ``margin_s`` before the attack window."""
    raise NotImplementedError


def noise_stats(baseline: CleanBaseline) -> NoiseStats:
    raise NotImplementedError


def attack_profile(test_id: str, root: str | Path | None = None) -> AttackProfile:
    raise NotImplementedError
