"""Integration tests against the real Jammertest 2025 static dataset (skipped if absent)."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest
from jt_dataset import attack_profile, dataset_root, load_baseline, load_cn0, load_meta, noise_stats


def _root():
    try:
        return dataset_root()
    except FileNotFoundError:
        return None


ROOT = _root()
pytestmark = pytest.mark.skipif(ROOT is None, reason="Jammertest dataset not found")


def _at(series, t: datetime) -> list[float]:
    i = int((t - series.start_gps).total_seconds())
    return [v[i] for v in series.sats.values() if v[i] is not None]


def test_meta_146():
    m = load_meta("1.4.6", ROOT)
    assert m.attack_types == ["jamming"]
    assert m.window_start_gps == datetime(2025, 9, 15, 14, 5, 18)
    assert m.window_end_gps == datetime(2025, 9, 15, 14, 15, 18)
    assert "L1" in m.bands


def test_cn0_146_facts():
    s = load_cn0("1.4.6", ROOT)
    assert s.start_gps == datetime(2025, 9, 15, 14, 2, 20)
    assert all(sat[0] in "GE" for sat in s.sats)
    clean = _at(s, datetime(2025, 9, 15, 14, 3, 0))
    assert 20 <= len(clean) <= 24
    assert np.mean(clean) == pytest.approx(39.5, abs=1.0)
    hit = _at(s, datetime(2025, 9, 15, 14, 5, 19))
    assert 12 <= len(hit) <= 18
    assert np.mean(hit) == pytest.approx(20, abs=2)
    assert _at(s, datetime(2025, 9, 15, 14, 5, 30)) == []
    back = _at(s, datetime(2025, 9, 15, 14, 15, 30))
    assert np.mean(back) == pytest.approx(39.8, abs=1.0)


def test_baseline_and_profile_146():
    b = load_baseline("1.4.6", ROOT)
    assert 150 <= b.n <= 180
    ns = noise_stats(b)
    assert ns.n_sats == pytest.approx(22, abs=1.5)
    assert ns.cn0_mean_dbhz == pytest.approx(39.5, abs=1.0)
    assert 0 < ns.cn0_noise_db < 1.0
    p = attack_profile("1.4.6", ROOT)
    assert p.baseline_cn0_dbhz == pytest.approx(39.5, abs=1.0)
    assert p.trough_cn0_dbhz is not None and p.trough_cn0_dbhz < 25
    assert p.onset_s is not None and p.onset_s <= 5
    assert p.min_sats_during == 0
    assert p.seconds_without_obs > 400
    assert p.recovery_s is not None and p.recovery_s < 60


def test_file_without_cn0_raises():
    # 1.4.6 has S1C; find a test whose .25O lacks S observables, e.g. one not in the S list.
    with_s = {
        "1.4.6",
        "1.8.1",
        "1.3.10",
        "1.4.5",
        "3.1.3",
        "3.3.1",
        "2.2.2",
        "2.1.1",
        "2.2.5",
        "2.1.2",
    }
    candidates = sorted(
        p.parent.name for p in ROOT.rglob("JT25_*.25O") if p.parent.name not in with_s
    )
    if not candidates:
        pytest.skip("no file without C/N0 present")
    with pytest.raises(ValueError, match="no C/N0"):
        load_cn0(candidates[0], ROOT)
