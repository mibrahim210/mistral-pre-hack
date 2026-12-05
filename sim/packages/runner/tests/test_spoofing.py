"""End-to-end spoofing with a closed-loop drone.

Built from the pieces directly (bus + Drone + JammerSim + GnssSim) rather than ``Simulation``,
so it does not depend on the operator packages. Call order matches ``Simulation.step``.
"""

from __future__ import annotations

import itertools
import statistics
from pathlib import Path

import pytest
from drone import Drone
from gnss_sim import GnssSim, make_source
from jammer_sim import JammerSim
from sim_core import InProcessBus, Interference, Scenario, Topics, load_scenario

SCENARIO = Path(__file__).resolve().parents[3] / "scenarios" / "spoofing.toml"


def _run(scenario: Scenario, drone_id: str = "alpha"):
    bus = InProcessBus()
    drones = [Drone(c, bus, seed=scenario.seed + i) for i, c in enumerate(scenario.drones)]
    jammer = JammerSim(
        list(scenario.jammers), bus, gnss=scenario.gnss, spoofers=list(scenario.spoofers)
    )
    gnss = GnssSim(scenario.gnss, bus, make_source(scenario.gnss, scenario.seed), scenario.seed)
    inter: dict[str, Interference] = {}
    bus.subscribe(Topics.interference("*"), lambda _t, m: inter.__setitem__(m.drone_id, m))
    rows = []
    assert scenario.duration_s is not None
    for t in range(int(scenario.duration_s) + 1):
        ts = t * scenario.dt
        for d in drones:
            d.step(ts, 0.0 if t == 0 else scenario.dt)
        jammer.step(ts)
        gnss.step(ts)
        for d in drones:
            tel = d.report(ts)
            if d.drone_id == drone_id:
                spoof = inter[drone_id].spoof
                rows.append((d.state, tel, spoof.capture if spoof else 0.0))
    return rows


@pytest.fixture(scope="module")
def scenario() -> Scenario:
    return load_scenario(SCENARIO)


def test_spoofed_drone_true_track_bends_while_reported_stays_on_route(scenario):
    (spf,) = scenario.spoofers
    route_y = scenario.drones[0].waypoints[0][1]
    rows = _run(scenario)
    full = [r for r in rows if r[2] >= 0.999]
    assert len(full) > 60
    # the true track is pushed the opposite way from the false offset, by about its size
    true_dev = [st.y - route_y for st, _, _ in rows]
    assert min(true_dev) < -0.8 * spf.offset_y_m
    assert max(true_dev) < 50
    # while fully captured, what the drone reports stays near the route
    assert max(abs(tel.y - route_y) for _, tel, _ in full) < 0.25 * spf.offset_y_m
    # it never loses the fix, nor satellites
    assert all(tel.fix_valid and tel.sat_count == scenario.gnss.n_sats for _, tel, _ in rows)
    # C/N0 rises and the spread collapses at full capture
    before = [tel for _, tel, cap in rows[:100] if cap == 0.0]
    during = [tel for _, tel, _ in full]
    assert statistics.fmean(t.avg_cn0 for t in during) - statistics.fmean(
        t.avg_cn0 for t in before
    ) == pytest.approx(spf.cn0_boost_db, abs=0.5)
    assert statistics.fmean(t.cn0_std for t in before) > 2.0
    assert statistics.fmean(t.cn0_std for t in during) < 0.2
    # back on the route once released
    assert abs(rows[-1][0].y - route_y) < 20
    # the estimate never jumps: smooth drag, smooth release
    steps = [abs(b[1].y - a[1].y) for a, b in itertools.pairwise(rows)]
    assert max(steps) < 40


def test_drone_far_from_spoofer_is_untouched(scenario):
    rows = _run(scenario, drone_id="bravo")
    assert all(cap == 0.0 for *_, cap in rows)
    route_y = scenario.drones[1].waypoints[0][1]
    assert max(abs(st.y - route_y) for st, _, _ in rows) < 30


def test_run_is_deterministic(scenario):
    a = [(s.x, s.y, t.x, t.y, t.avg_cn0) for s, t, _ in _run(scenario)]
    b = [(s.x, s.y, t.x, t.y, t.avg_cn0) for s, t, _ in _run(scenario)]
    assert a == b
