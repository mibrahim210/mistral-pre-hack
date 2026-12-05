from __future__ import annotations

import itertools

import numpy as np
import pytest
from gnss_sim import DatasetSource, SyntheticSource, make_source
from jt_dataset import CleanBaseline
from sim_core import GnssConfig


def _matrix(src, drone_id, times):
    return np.array([[s.cn0_dbhz for s in src.clean_sats(drone_id, t)] for t in times])


def test_synthetic_ids_and_band():
    sats = SyntheticSource(GnssConfig(n_sats=22), seed=1).clean_sats("a", 0.0)
    ids = [s.sat_id for s in sats]
    assert len(ids) == len(set(ids)) == 22
    assert {s.system for s in sats} == {"G", "E"}
    assert ids[0] == "G01" and "E01" in ids
    assert all(s.band == "L1" and s.tracked and s.sat_id[0] == s.system for s in sats)


def test_synthetic_mean_and_noise_over_600s():
    cfg = GnssConfig()
    src = SyntheticSource(cfg, seed=3)
    m = _matrix(src, "alpha", range(600))
    per_second_mean = m.mean(axis=1)
    assert np.all(np.abs(per_second_mean - 39.5) < 0.5)
    assert abs(m.mean() - 39.5) < 0.2
    # satellite-to-satellite spread close to cn0_spread_db
    assert 1.5 < m.mean(axis=0).std() < 4.5
    # second-to-second jitter close to cn0_noise_db (drift barely moves in one second)
    step_noise = np.diff(m, axis=0).std() / np.sqrt(2)
    assert step_noise == pytest.approx(cfg.cn0_noise_db, rel=0.2)
    # slow drift: per-satellite std over 10 min stays light
    detrended = m - m.mean(axis=0)
    assert detrended.std() < 1.0


def test_synthetic_order_independent():
    src = SyntheticSource(GnssConfig(), seed=5)
    times = list(range(50))
    forward = _matrix(src, "a", times)
    other = SyntheticSource(GnssConfig(), seed=5)
    backward = _matrix(other, "a", times[::-1])[::-1]
    np.testing.assert_array_equal(forward, backward)


def test_synthetic_drones_differ_seed_repeats():
    cfg = GnssConfig()
    a = _matrix(SyntheticSource(cfg, seed=9), "a", range(30))
    a2 = _matrix(SyntheticSource(cfg, seed=9), "a", range(30))
    b = _matrix(SyntheticSource(cfg, seed=9), "b", range(30))
    c = _matrix(SyntheticSource(cfg, seed=10), "a", range(30))
    np.testing.assert_array_equal(a, a2)
    assert not np.array_equal(a, b)
    assert not np.array_equal(a, c)
    # same sky: per-satellite means agree across drones, jitter does not
    np.testing.assert_allclose(a.mean(axis=0), b.mean(axis=0), atol=0.3)


def _baseline(n=10):
    sats = {
        "G05": [30.0 + i for i in range(n)],
        "E11": [None if i % 3 == 0 else 40.0 - i for i in range(n)],
    }
    return CleanBaseline(test_id="t", n=n, sats=sats)


def test_dataset_loops_without_seam_jump():
    base = _baseline(10)
    src = DatasetSource(base, seed=0)
    idx = [src.index("a", t) for t in range(100)]
    assert set(idx) == set(range(10))
    assert all(abs(b - a) == 1 for a, b in itertools.pairwise(idx))
    g = [next(s for s in src.clean_sats("a", t) if s.sat_id == "G05").cn0_dbhz for t in range(100)]
    assert max(abs(b - a) for a, b in itertools.pairwise(g)) == pytest.approx(1.0)


def test_dataset_none_and_system():
    src = DatasetSource(_baseline(10), seed=0)
    for t in range(30):
        i = src.index("a", t)
        e = next(s for s in src.clean_sats("a", t) if s.sat_id == "E11")
        assert e.system == "E" and e.band == "L1"
        if i % 3 == 0:
            assert e.tracked is False and e.cn0_dbhz is None
        else:
            assert e.tracked is True and e.cn0_dbhz == 40.0 - i


def test_dataset_drone_offsets_and_determinism():
    base = CleanBaseline(test_id="t", n=200, sats={"G01": [float(i) for i in range(200)]})
    s1, s2 = DatasetSource(base, seed=4), DatasetSource(base, seed=4)
    ids = [f"d{i}" for i in range(6)]
    starts = [s1.index(d, 0) for d in ids]
    assert starts == [s2.index(d, 0) for d in ids]
    assert len(set(starts)) > 1


def test_dataset_single_row():
    src = DatasetSource(CleanBaseline(test_id="t", n=1, sats={"G01": [35.0]}), seed=0)
    assert all(src.clean_sats("x", t)[0].cn0_dbhz == 35.0 for t in range(5))


def test_make_source():
    assert isinstance(make_source(GnssConfig(source="synthetic"), seed=1), SyntheticSource)
