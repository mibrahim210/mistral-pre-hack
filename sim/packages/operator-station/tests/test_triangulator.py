"""Tests for multi-drone RF triangulation, uncertainty calibration, clustering, and map PNG."""

from __future__ import annotations

import base64
import math
import random

import pytest
from operator_station import RFMapper, render_operator_map_png
from sim_core import Telemetry, physics


def _synth_telemetry(
    drone_id: str,
    x: float,
    y: float,
    ts: float,
    jammers: list[tuple[float, float, float, float]],  # (jx, jy, deny_r, n)
    rng: random.Random,
    baseline: float = 39.5,
) -> Telemetry:
    js_list = []
    for jx, jy, deny_r, n_exp in jammers:
        pwr = physics.power_for_radius(deny_r, exponent=n_exp, clean_cn0_dbhz=baseline)
        d = physics.distance(x, y, jx, jy)
        js_list.append(physics.j_s_db(pwr, d, n_exp))
    js = physics.combine_db(js_list)
    cn0 = physics.effective_cn0(baseline, js) + rng.gauss(0.0, 0.25)
    if cn0 < physics.TRACKING_THRESHOLD_DBHZ:
        return Telemetry(
            ts=ts, drone_id=drone_id, x=x, y=y, fix_valid=False, avg_cn0=None, sat_count=0
        )
    return Telemetry(
        ts=ts,
        drone_id=drone_id,
        x=x + rng.gauss(0.0, 1.5),
        y=y + rng.gauss(0.0, 1.5),
        fix_valid=True,
        avg_cn0=cn0,
        cn0_std=2.5,
        sat_count=22,
    )


def _in_ellipse(tx: float, ty: float, est) -> bool:
    dx, dy = tx - est.x, ty - est.y
    c, s = math.cos(est.ellipse_angle_rad), math.sin(est.ellipse_angle_rad)
    u = dx * c + dy * s
    v = -dx * s + dy * c
    return (u / max(est.ellipse_major_m, 1.0)) ** 2 + (v / max(est.ellipse_minor_m, 1.0)) ** 2 <= 1.25


def test_single_drone_has_low_confidence_and_wide_uncertainty():
    rng = random.Random(10)
    mapper = RFMapper(6000.0, 4000.0)
    jam = [(3000.0, 2000.0, 500.0, 4.0)]
    # Single drone flies straight east along y=2000 from x=500 to x=1600
    for step in range(40):
        x = 500.0 + step * 28.0
        mapper.ingest_one(_synth_telemetry("d1", x, 2000.0, float(step), jam, rng))
    estimates = mapper.triangulate(40.0)
    assert len(estimates) == 1
    est = estimates[0]
    assert est.confidence <= 0.35
    assert est.geometry_quality == "poor"
    assert est.uncertainty_radius_m >= 350.0
    assert est.contributing_drones == ["d1"]


@pytest.mark.parametrize("n_exp", [2.0, 4.0])
def test_three_drones_wide_aperture_localize_accurately_with_calibrated_ellipse(n_exp):
    rng = random.Random(21)
    mapper = RFMapper(6000.0, 4000.0)
    tx, ty, deny_r = 3000.0, 2000.0, 450.0
    jam = [(tx, ty, deny_r, n_exp)]
    pwr = physics.power_for_radius(deny_r, exponent=n_exp)
    r_deg = physics.radius_for_cn0(pwr, 39.5 - 6.0, exponent=n_exp)
    r_outer = physics.radius_for_cn0(pwr, 39.5 - 2.0, exponent=n_exp)

    # 4 drones approaching from 4 bearings spanning 270 deg
    bearings_deg = [180.0, 120.0, 240.0, 40.0]
    ts = 0.0
    for idx, bdeg in enumerate(bearings_deg):
        did = f"d{idx + 1}"
        rad = math.radians(bdeg)
        # Clean ticks first to calibrate baseline
        for k in range(5):
            r = r_outer * 2.2
            mapper.ingest_one(
                _synth_telemetry(did, tx + r * math.cos(rad), ty + r * math.sin(rad), ts, [], rng)
            )
            ts += 1.0
        # Approach into degraded rim (keeping fix_valid=True)
        for frac in (1.0, 0.9, 0.8, 0.72, 0.65):
            r = max(deny_r * 1.25, r_deg * (0.85 + 0.55 * frac))
            mapper.ingest_one(
                _synth_telemetry(did, tx + r * math.cos(rad), ty + r * math.sin(rad), ts, jam, rng)
            )
            ts += 1.0

    estimates = mapper.triangulate(ts)
    assert len(estimates) == 1
    est = estimates[0]
    err = math.hypot(est.x - tx, est.y - ty)
    assert err < 150.0
    assert est.confidence >= 0.70
    assert est.geometry_quality == "good"
    assert est.azimuth_span_deg >= 120.0
    assert _in_ellipse(tx, ty, est)


def test_clean_negative_evidence_eliminates_two_drone_mirror_ambiguity():
    rng = random.Random(33)
    mapper = RFMapper(6000.0, 4000.0)
    # True jammer at (3000, 2000). Two drones sit symmetrically on the west side at x=1900, y=2000±550.
    # Without clean evidence, (800, 2000) is an exact mirror image of (3000, 2000)!
    tx, ty = 3000.0, 2000.0
    jam = [(tx, ty, 500.0, 4.0)]
    for t in range(8):
        # Clean approach on the west side (x in 600..1100) rules out the western mirror image!
        mapper.ingest_one(_synth_telemetry("d1", 700.0 + t * 40.0, 2550.0, float(t), [], rng))
        mapper.ingest_one(_synth_telemetry("d2", 700.0 + t * 40.0, 1450.0, float(t), [], rng))
        mapper.ingest_one(_synth_telemetry("d3", 800.0, 2000.0, float(t), [], rng))
    # Two degraded rim observations at x=1900
    for t in range(10, 15):
        mapper.ingest_one(_synth_telemetry("d1", 1900.0, 2550.0, float(t), jam, rng))
        mapper.ingest_one(_synth_telemetry("d2", 1900.0, 1450.0, float(t), jam, rng))

    estimates = mapper.triangulate(20.0)
    assert len(estimates) == 1
    est = estimates[0]
    # Must resolve to the eastern side (x > 2200), NOT the western mirror (x ~ 800)
    assert est.x > 2200.0
    assert math.hypot(est.x - tx, est.y - ty) < 500.0


def test_two_separated_jammers_cluster_independently():
    rng = random.Random(44)
    mapper = RFMapper(6000.0, 4000.0)
    j1 = (1500.0, 2800.0, 380.0, 4.0)
    j2 = (4500.0, 1200.0, 380.0, 4.0)
    jammers = [j1, j2]

    ts = 0.0
    # Clean corridor down the middle
    for k in range(6):
        mapper.ingest_one(_synth_telemetry("clean", 3000.0, 1200.0 + k * 300.0, ts, [], rng))
        ts += 1.0

    # 3 drones around j1 and 3 drones around j2
    for j_idx, (jx, jy, _, _) in enumerate((j1, j2)):
        for bdeg in (180.0, 60.0, -60.0):
            did = f"j{j_idx}-{int(bdeg)}"
            rad = math.radians(bdeg)
            for k in range(4):
                mapper.ingest_one(_synth_telemetry(did, 50.0, 50.0, ts, [], rng))
                ts += 1.0
            for r in (950.0, 820.0, 700.0):
                mapper.ingest_one(
                    _synth_telemetry(did, jx + r * math.cos(rad), jy + r * math.sin(rad), ts, jammers, rng)
                )
                ts += 1.0

    estimates = mapper.triangulate(ts)
    assert len(estimates) == 2
    # Each true jammer has a close distinct estimate
    for jx, jy, _, _ in (j1, j2):
        nearest = min(estimates, key=lambda e: math.hypot(e.x - jx, e.y - jy))
        assert math.hypot(nearest.x - jx, nearest.y - jy) < 200.0


def test_denied_only_fallback_and_spoofer_isolation_and_confirmation():
    mapper = RFMapper(6000.0, 4000.0)
    # Denied-only telemetry (no continuous C/N0) must still yield a safe low-confidence estimate
    mapper.ingest_one(
        Telemetry(ts=1.0, drone_id="d1", x=2000.0, y=2000.0, fix_valid=False, avg_cn0=None, sat_count=0)
    )
    est_list = mapper.triangulate(1.0)
    assert len(est_list) == 1
    eid = est_list[0].emitter_id
    assert est_list[0].confidence <= 0.35
    mapper.confirm_emitter(eid)
    est_list2 = mapper.triangulate(2.0)
    assert est_list2[0].emitter_id == eid and est_list2[0].status == "confirmed"

    # Spoofed drone: clean entry at (500, 500), then fake strong uniform C/N0 at walked pos (500, 900)
    mapper.ingest_one(
        Telemetry(ts=2.0, drone_id="sp1", x=500.0, y=500.0, fix_valid=True, avg_cn0=39.5, cn0_std=2.5, sat_count=22)
    )
    mapper.ingest_one(
        Telemetry(ts=3.0, drone_id="sp1", x=500.0, y=900.0, fix_valid=True, avg_cn0=43.5, cn0_std=0.2, sat_count=22)
    )
    est_list3 = mapper.triangulate(3.0)
    spoof_ests = [e for e in est_list3 if e.kind == "spoofer"]
    assert len(spoof_ests) == 1
    assert (spoof_ests[0].x, spoof_ests[0].y) == (500.0, 500.0)  # entry rim, NOT walked pos


def test_render_operator_map_png_produces_valid_png():
    mapper = RFMapper(6000.0, 4000.0)
    mapper.ingest_one(
        Telemetry(ts=1.0, drone_id="d1", x=1000.0, y=2000.0, fix_valid=True, avg_cn0=39.5, sat_count=22)
    )
    mapper.ingest_one(
        Telemetry(ts=2.0, drone_id="d1", x=1500.0, y=2000.0, fix_valid=True, avg_cn0=34.0, sat_count=22)
    )
    ests = mapper.triangulate(2.0)
    b64 = render_operator_map_png(
        6000.0,
        4000.0,
        [{"drone_id": "d1", "x": 1500.0, "y": 2000.0, "fix_valid": True, "nav_mode": "GNSS"}],
        ests,
        mapper.rf_map(),
        150.0,
        mission_target=(5500.0, 2000.0),
    )
    raw = base64.b64decode(b64)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(raw) > 100


def test_two_jammers_without_clean_divider_do_not_merge_into_phantom():
    rng = random.Random(99)
    mapper = RFMapper(6000.0, 4000.0)
    j1 = (3000.0, 2080.0, 520.0, 4.0)
    j2 = (4300.0, 900.0, 400.0, 4.0)
    jammers = [j1, j2]

    ts = 0.0
    # West rim of j1 (no clean cells planted between j1 and j2!)
    for idx, y in enumerate((1550.0, 1800.0, 2080.0, 2350.0, 2600.0)):
        did = f"s1-{idx}"
        for k in range(4):
            mapper.ingest_one(_synth_telemetry(did, 400.0 + k * 40.0, y, ts, [], rng))
            ts += 1.0
        for x in (1450.0, 1550.0, 1650.0):
            mapper.ingest_one(_synth_telemetry(did, x, y, ts, jammers, rng))
            ts += 1.0

    # East rim of j2
    for idx, y in enumerate((500.0, 750.0, 1000.0, 1250.0)):
        did = f"s2-{idx}"
        for k in range(4):
            mapper.ingest_one(_synth_telemetry(did, 5800.0 - k * 40.0, y, ts, [], rng))
            ts += 1.0
        for x in (5450.0, 5350.0, 5250.0):
            mapper.ingest_one(_synth_telemetry(did, x, y, ts, jammers, rng))
            ts += 1.0

    estimates = mapper.triangulate(ts)
    assert len(estimates) == 2
    for jx, jy, _, _ in (j1, j2):
        nearest = min(estimates, key=lambda e: math.hypot(e.x - jx, e.y - jy))
        assert math.hypot(nearest.x - jx, nearest.y - jy) < 300.0


def test_two_separated_spoofers_and_extreme_cn0_and_westbound_bypass_label():
    from operator_station import compute_bypass_waypoints
    from sim_core import EmitterEstimate

    mapper = RFMapper(6000.0, 4000.0)
    # Two separated spoofers -> 2 distinct estimates
    mapper.ingest_one(
        Telemetry(ts=1.0, drone_id="sp1", x=1000.0, y=3000.0, fix_valid=True, avg_cn0=39.5, cn0_std=2.5, sat_count=22)
    )
    mapper.ingest_one(
        Telemetry(ts=2.0, drone_id="sp1", x=1000.0, y=3200.0, fix_valid=True, avg_cn0=43.5, cn0_std=0.2, sat_count=22)
    )
    mapper.ingest_one(
        Telemetry(ts=1.0, drone_id="sp2", x=4500.0, y=800.0, fix_valid=True, avg_cn0=39.5, cn0_std=2.5, sat_count=22)
    )
    mapper.ingest_one(
        Telemetry(ts=2.0, drone_id="sp2", x=4500.0, y=1000.0, fix_valid=True, avg_cn0=43.5, cn0_std=0.2, sat_count=22)
    )
    # Extreme low C/N0 must not overflow
    mapper.ingest_one(
        Telemetry(ts=1.0, drone_id="ex1", x=100.0, y=100.0, fix_valid=True, avg_cn0=39.5, cn0_std=2.5, sat_count=22)
    )
    mapper.ingest_one(
        Telemetry(ts=2.0, drone_id="ex1", x=2500.0, y=2000.0, fix_valid=True, avg_cn0=0.5, cn0_std=2.0, sat_count=4)
    )
    ests = mapper.triangulate(3.0)
    spoofers = [e for e in ests if e.kind == "spoofer"]
    assert len(spoofers) == 2

    # Westbound bypass corridor label matches actual compass side
    em = EmitterEstimate(
        emitter_id="EST-JAM-1",
        x=3000.0,
        y=2000.0,
        estimated_deny_radius_m=500.0,
        estimated_degrade_radius_m=1000.0,
        confidence=0.8,
        uncertainty_radius_m=150.0,
        ellipse_major_m=150.0,
        ellipse_minor_m=100.0,
    )
    bp = compute_bypass_waypoints(
        [{"drone_id": "d1", "x": 4500.0, "y": 2000.0}], [em], (500.0, 2000.0), [], 6000.0, 4000.0
    )
    if bp["waypoints"][0][1] < 2000.0:
        assert bp["corridor"] == "south"
    else:
        assert bp["corridor"] == "north"


def test_operator_station_ground_truth_isolation():
    from pathlib import Path

    pkg_src = Path(__file__).resolve().parents[1] / "src" / "operator_station"
    forbidden = ("DroneState", "JammerConfig", "SpooferConfig", "jammer_sim", "gnss_sim", "runner")
    for path in pkg_src.rglob("*.py"):
        code = path.read_text(encoding="utf-8")
        for line in code.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            for token in forbidden:
                if f"import {token}" in stripped or f"from {token}" in stripped:
                    pytest.fail(f"Ground-truth leak in {path.name}: {stripped}")
                if stripped.startswith(("from sim_core", "import ")) and token in stripped:
                    pytest.fail(f"Ground-truth import in {path.name}: {stripped}")
