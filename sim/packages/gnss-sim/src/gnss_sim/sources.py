"""Clean-signal sources for the GNSS Sim: synthetic (seeded) and dataset replay."""

from __future__ import annotations

import math

import numpy as np
from jt_dataset import CleanBaseline
from sim_core import GnssConfig, SatObs, SignalSource

from ._seeding import key, rng, second

BAND = "L1"

# Stream salts, so different random draws never share a seed.
_SALT_MEANS = 1
_SALT_DRIFT = 2
_SALT_JITTER = 3
_SALT_OFFSET = 4

# Slow drift: sum of two sinusoids per satellite with seeded periods and phases.
DRIFT_PERIOD_MIN_S = 180.0
DRIFT_PERIOD_MAX_S = 900.0
_DRIFT_TERMS = 2


def _sat_ids(n: int) -> list[str]:
    """Half GPS (rounded up), half Galileo: G01.., E01.."""
    n_gps = (n + 1) // 2
    return [f"G{i:02d}" for i in range(1, n_gps + 1)] + [
        f"E{i:02d}" for i in range(1, n - n_gps + 1)
    ]


class SyntheticSource:
    """Generated satellites: steady level per satellite, slow drift, light jitter. Seeded.

    C/N0(sat, drone, ts) = mean[sat] + drift[sat](ts) + jitter[sat, drone, int(ts)]

    - ``mean``: ``cn0_mean_dbhz`` + N(0, ``cn0_spread_db``), re-centred so the fleet mean is exact.
    - ``drift``: two sinusoids of amplitude ``cn0_drift_db`` each (std of their sum is
      ``cn0_drift_db``), periods 3 to 15 min, seeded phases. Stateless in ``ts``.
    - ``jitter``: N(0, ``cn0_noise_db``), seeded per (seed, drone, sat, second).

    Mean and drift depend only on the seed (one sky shared by all drones); jitter is per drone.
    """

    def __init__(self, config: GnssConfig, seed: int = 0) -> None:
        self._config = config
        self._seed = seed
        self._ids = _sat_ids(config.n_sats)
        self._keys = [key(s) for s in self._ids]
        n = len(self._ids)
        offsets = rng(seed, _SALT_MEANS).normal(0.0, config.cn0_spread_db, n)
        if n:
            offsets -= offsets.mean()
        self._means = config.cn0_mean_dbhz + offsets
        drift_rng = rng(seed, _SALT_DRIFT)
        self._periods = drift_rng.uniform(DRIFT_PERIOD_MIN_S, DRIFT_PERIOD_MAX_S, (n, _DRIFT_TERMS))
        self._phases = drift_rng.uniform(0.0, 2.0 * math.pi, (n, _DRIFT_TERMS))

    def _drift(self, ts: float) -> np.ndarray:
        waves = np.sin(2.0 * math.pi * ts / self._periods + self._phases)
        return self._config.cn0_drift_db * waves.sum(axis=1)

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        drift = self._drift(ts)
        s = second(ts)
        dk = key(drone_id)
        sigma = self._config.cn0_noise_db
        out: list[SatObs] = []
        for i, sat_id in enumerate(self._ids):
            jitter = rng(self._seed, _SALT_JITTER, dk, self._keys[i], s).normal(0.0, sigma)
            cn0 = float(self._means[i] + drift[i] + jitter)
            out.append(SatObs(sat_id=sat_id, system=sat_id[0], band=BAND, cn0_dbhz=cn0))
        return out


class DatasetSource:
    """Replays a real clean stretch, looping so it can run for any length.

    The loop is ping-pong (0, 1, ..., n-1, n-2, ..., 1, 0, 1, ...) so there is no jump at the
    seam. Each drone starts at its own seeded offset into the loop.
    """

    def __init__(self, baseline: CleanBaseline, seed: int = 0) -> None:
        if baseline.n <= 0:
            raise ValueError("baseline is empty")
        self._baseline = baseline
        self._seed = seed
        self._n = baseline.n
        self._period = 1 if self._n == 1 else 2 * (self._n - 1)
        self._ids = sorted(baseline.sats)
        self._offsets: dict[str, int] = {}

    def _offset(self, drone_id: str) -> int:
        off = self._offsets.get(drone_id)
        if off is None:
            off = int(rng(self._seed, _SALT_OFFSET, key(drone_id)).integers(0, self._period))
            self._offsets[drone_id] = off
        return off

    def index(self, drone_id: str, ts: float) -> int:
        """Row of the baseline used for this drone and second."""
        k = (second(ts) + self._offset(drone_id)) % self._period
        return k if k < self._n else self._period - k

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        i = self.index(drone_id, ts)
        out: list[SatObs] = []
        for sat_id in self._ids:
            series = self._baseline.sats[sat_id]
            value = series[i] if i < len(series) else None
            out.append(
                SatObs(
                    sat_id=sat_id,
                    system=sat_id[:1],
                    band=BAND,
                    cn0_dbhz=None if value is None else float(value),
                    tracked=value is not None,
                )
            )
        return out


def make_source(config: GnssConfig, seed: int = 0) -> SignalSource:
    """Build the source named by ``config.source``."""
    if config.source == "synthetic":
        return SyntheticSource(config, seed)
    if config.source == "dataset":
        import jt_dataset

        baseline = jt_dataset.load_baseline(config.dataset_test_id, config.dataset_root)
        return DatasetSource(baseline, seed)
    raise ValueError(f"unknown GNSS source: {config.source!r}")
