"""Unit tests on a tiny hand-written RINEX + JSON fixture (no dataset needed)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from jt_dataset import (
    attack_profile,
    dataset_root,
    load_baseline,
    load_cn0,
    load_meta,
    noise_stats,
)
from jt_dataset import loader as L

TID = "9.9.9"


def _hdr(label: str, body: str) -> str:
    return f"{body:<60}{label}\n"


def _obs(values: list[str | None]) -> str:
    """Encode observables as 16-char fields (14 value + LLI + strength)."""
    out = ""
    for v in values:
        out += f"{v:>14}  " if v is not None else " " * 16
    return out.rstrip()


def _write_fixture(
    root: Path,
    epochs: list[tuple[int, dict[str, float | None]]],
    start_local: str,
    end_local: str,
    with_s: bool = True,
) -> Path:
    d = root / "Jamming" / "MF" / TID
    d.mkdir(parents=True)
    g_types = "C1C L1C D1C S1C C1W S1W C2W L2W D2W S2W C2L L2L D2L S2L" if with_s else "C1C L1C D1C"
    g_list = g_types.split()
    lines = [_hdr("RINEX VERSION / TYPE", "     3.04           OBSERVATION DATA    M")]
    first = g_list[:13]
    lines.append(_hdr("SYS / # / OBS TYPES", f"G {len(g_list):>4} " + " ".join(first)))
    if len(g_list) > 13:
        lines.append(_hdr("SYS / # / OBS TYPES", "       " + " ".join(g_list[13:])))
    e_list = ["C1C", "L1C", "S1C"] if with_s else ["C1C", "L1C"]
    lines.append(_hdr("SYS / # / OBS TYPES", f"E {len(e_list):>4} " + " ".join(e_list)))
    lines.append(_hdr("SYS / # / OBS TYPES", "C    2 C1P S1P"))
    lines.append(_hdr("END OF HEADER", ""))
    for sec, sats in epochs:
        mm, ss = divmod(sec, 60)
        lines.append(f"> 2025 09 15 10 {mm:02d} {ss:02d}.0000000  0 {len(sats):2d}\n")
        for sat, v in sats.items():
            sv = None if v is None else f"{v:.3f}"
            if sat[0] == "G":
                vals = (
                    ["20000000.000", "100000000.000", "-100.000", sv]
                    if with_s
                    else ["2e7", "1e8", "1"]
                )
            elif sat[0] == "E":
                vals = ["20000000.000", "100000000.000", sv] if with_s else ["2e7", "1e8"]
            else:
                vals = ["20000000.000", sv]
            lines.append(f"{sat}{_obs(vals)}\n")
    (d / f"JT25_{TID}_J_MF.25O").write_text("".join(lines))
    meta = {
        "test_id": TID,
        "Bands": ["L1", "E1"],
        "description": "unit fixture",
        "start_time": start_local,
        "End_Time": end_local,
        "interference_types": {"jamming": {"bands": ["L1"]}},
    }
    (d / f"JT25_{TID}_J_MF.json").write_text(json.dumps(meta))
    return d


@pytest.fixture(autouse=True)
def _clear_caches():
    L._parse_obs.cache_clear()
    L._scenario_dirs.cache_clear()
    yield


def _simple(tmp_path: Path, **kw) -> Path:
    # GPS time = local - 2 h + 18 s. File starts at GPS 10:00:00.
    # Window local 12:00:42..12:00:52 -> GPS 10:01:00..10:01:10 -> indices 60..70.
    epochs = []
    for s in range(90):
        if s == 5:
            continue  # missing epoch
        if s < 60:
            sats = {"G01": 40.0 + (s % 2), "E02": 36.0, "C05": 30.0, "G03": None}
        elif s < 63:
            sats = {"G01": 25.0, "E02": 20.0}
        elif s <= 70:
            sats = {}
        else:
            sats = {"G01": 40.0, "E02": 36.0}
        epochs.append((s, sats))
    _write_fixture(tmp_path, epochs, "2025-09-15T12:00:42", "2025-09-15T12:00:52", **kw)
    return tmp_path


def test_dataset_root_resolution(tmp_path, monkeypatch):
    assert dataset_root(tmp_path) == tmp_path.resolve()
    monkeypatch.setenv("JT_DATASET_ROOT", str(tmp_path))
    assert dataset_root() == tmp_path.resolve()
    monkeypatch.delenv("JT_DATASET_ROOT")
    static = tmp_path / "a" / "data" / "Static"
    static.mkdir(parents=True)
    deep = tmp_path / "a" / "b" / "c"
    deep.mkdir(parents=True)
    monkeypatch.chdir(deep)
    assert dataset_root() == static.resolve()
    with pytest.raises(FileNotFoundError):
        dataset_root(tmp_path / "nope")


def test_dataset_root_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("JT_DATASET_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)
    if any((p / "data" / "Static").is_dir() for p in (tmp_path, *tmp_path.parents)):
        pytest.skip("a data/Static exists above tmp_path")
    with pytest.raises(FileNotFoundError, match="JT_DATASET_ROOT"):
        dataset_root()


def test_load_meta(tmp_path):
    root = _simple(tmp_path)
    m = load_meta(TID, root)
    assert m.attack_types == ["jamming"]
    assert m.bands == ["L1", "E1"]
    assert m.window_start_gps == datetime(2025, 9, 15, 10, 1, 0)
    assert m.window_end_gps == datetime(2025, 9, 15, 10, 1, 10)
    assert m.obs_path.endswith(".25O")
    with pytest.raises(FileNotFoundError):
        load_meta("0.0.0", root)


def test_load_cn0_grid(tmp_path):
    s = load_cn0(TID, _simple(tmp_path))
    assert s.start_gps == datetime(2025, 9, 15, 10, 0, 0)
    assert s.n == 90
    assert len(s.epoch_present) == 90
    assert s.epoch_present[5] is False and s.epoch_present[4] and s.epoch_present[6]
    assert set(s.sats) == {"G01", "E02"}  # C not requested, G03 never has a value
    assert s.sats["G01"][0] == 40.0 and s.sats["G01"][1] == 41.0
    assert s.sats["G01"][5] is None
    assert s.sats["E02"][61] == 20.0
    assert s.sats["E02"][65] is None
    assert all(len(v) == 90 for v in s.sats.values())


def test_load_cn0_systems(tmp_path):
    s = load_cn0(TID, _simple(tmp_path), systems=("C",), obs="S1P")
    assert set(s.sats) == {"C05"}


def test_no_cn0_raises(tmp_path):
    root = _simple(tmp_path, with_s=False)
    with pytest.raises(ValueError, match="no C/N0"):
        load_cn0(TID, root)


def test_baseline_and_noise(tmp_path):
    root = _simple(tmp_path)
    b = load_baseline(TID, root)
    assert b.n == 50
    assert set(b.sats) == {"G01", "E02"}
    ns = noise_stats(b)
    assert ns.n_sats == pytest.approx(2 * 49 / 50)
    # G01 alternates 40/41 (mean 40.5), E02 is 36.
    assert ns.cn0_mean_dbhz == pytest.approx((40.5 * 49 + 36 * 49) / 98, abs=0.02)
    assert ns.cn0_spread_db == pytest.approx(2.25, abs=0.02)
    assert ns.cn0_noise_db > 0
    assert ns.cn0_drift_db < 0.1
    with pytest.raises(ValueError):
        load_baseline(TID, root, margin_s=61)


def test_attack_profile(tmp_path):
    p = attack_profile(TID, _simple(tmp_path))
    assert p.baseline_cn0_dbhz == pytest.approx(38.25, abs=0.05)
    assert p.trough_cn0_dbhz == pytest.approx(22.5)
    assert p.sats_before == pytest.approx(1.96)
    assert p.min_sats_during == 0
    assert p.seconds_without_obs == 8  # indices 63..70
    assert p.last_cn0_before_loss_dbhz == pytest.approx(22.5)  # median of 25 and 20
    assert p.onset_s is not None and p.onset_s <= 3
    assert p.recovery_s == 1.0
