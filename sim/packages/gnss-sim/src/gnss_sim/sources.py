"""INTERFACE STUB - to be implemented. Keep the public signatures unchanged."""

from __future__ import annotations

from jt_dataset import CleanBaseline
from sim_core import GnssConfig, SatObs, SignalSource


class SyntheticSource:
    """Generated satellites: steady level per satellite, slow drift, light jitter. Seeded."""

    def __init__(self, config: GnssConfig, seed: int = 0) -> None:
        raise NotImplementedError

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        raise NotImplementedError


class DatasetSource:
    """Replays a real clean stretch, looping so it can run for any length."""

    def __init__(self, baseline: CleanBaseline, seed: int = 0) -> None:
        raise NotImplementedError

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        raise NotImplementedError


def make_source(config: GnssConfig, seed: int = 0) -> SignalSource:
    """Build the source named by ``config.source``."""
    raise NotImplementedError
