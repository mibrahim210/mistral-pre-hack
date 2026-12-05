from __future__ import annotations

import pytest
from jammer_sim import JammerSim
from sim_core import (
    DroneState,
    GnssConfig,
    InProcessBus,
    Interference,
    JammerConfig,
    Topics,
    physics,
)


def _setup(jammers, gnss=None):
    bus = InProcessBus()
    sim = JammerSim(jammers, bus, gnss=gnss)
    received: list[Interference] = []
    bus.subscribe(Topics.interference("*"), lambda _t, m: received.append(m))
    return bus, sim, received


def _at(bus, ts, x, y, drone_id="d1"):
    bus.publish(Topics.state(drone_id), DroneState(ts=ts, drone_id=drone_id, x=x, y=y))


def test_js_falls_with_distance_and_matches_physics():
    jam = JammerConfig(id="j", x=0, y=0, power_w=10.0, path_loss_exponent=2.5)
    bus, sim, received = _setup([jam])
    values = []
    for i, d in enumerate([10.0, 100.0, 1000.0, 5000.0]):
        _at(bus, float(i), d, 0.0)
        out = sim.step(float(i))
        assert len(out) == 1 and out[0] == received[-1]
        (b,) = out[0].bands
        assert b.band == "L1" and b.jammer_id == "j"
        assert b.j_s_db == pytest.approx(physics.j_s_db(10.0, d, 2.5))
        values.append(b.j_s_db)
    assert values == sorted(values, reverse=True)


def test_one_entry_per_band_and_published_topic():
    jam = JammerConfig(id="j", x=0, y=0, power_w=1.0, bands=["L1", "L5"])
    bus, sim, _ = _setup([jam])
    topics = []
    bus.subscribe("drone/*/interference", lambda t, _m: topics.append(t))
    _at(bus, 0.0, 50, 0, drone_id="alpha")
    (msg,) = sim.step(0.0)
    assert [b.band for b in msg.bands] == ["L1", "L5"]
    assert topics == [Topics.interference("alpha")]


def test_only_drones_with_current_state():
    jam = JammerConfig(id="j", x=0, y=0, power_w=1.0)
    bus, sim, _ = _setup([jam])
    _at(bus, 0.0, 10, 0, "a")
    _at(bus, 1.0, 10, 0, "b")
    out = sim.step(1.0)
    assert [m.drone_id for m in out] == ["b"]


def test_schedule_on_off():
    jam = JammerConfig(id="j", x=0, y=0, power_w=1.0, start_s=10, end_s=20)
    bus, sim, _ = _setup([jam])
    for ts, expect in [(9.0, False), (10.0, True), (19.0, True), (20.0, False), (30.0, False)]:
        _at(bus, ts, 100, 0)
        (msg,) = sim.step(ts)
        assert bool(msg.bands) is expect, ts
        assert sim.info(ts)[0].active is expect


def test_deny_radius_round_trip():
    gnss = GnssConfig(cn0_mean_dbhz=41.0, tracking_threshold_dbhz=22.0)
    jam = JammerConfig(id="j", x=100, y=200, deny_radius_m=750, path_loss_exponent=3)
    bus, sim, _ = _setup([jam], gnss)
    _at(bus, 0.0, 100 + 750, 200)
    (msg,) = sim.step(0.0)
    cn0 = physics.effective_cn0(41.0, msg.bands[0].j_s_db)
    assert cn0 == pytest.approx(22.0, abs=0.01)
    (info,) = sim.info(0.0)
    assert info.deny_radius_m == pytest.approx(750, rel=1e-6)


def test_deny_radius_defaults_without_gnss():
    jam = JammerConfig(id="j", x=0, y=0, deny_radius_m=600)
    bus, sim, _ = _setup([jam])
    _at(bus, 0.0, 600, 0)
    (msg,) = sim.step(0.0)
    cn0 = physics.effective_cn0(physics.NOMINAL_CN0_DBHZ, msg.bands[0].j_s_db)
    assert cn0 == pytest.approx(physics.TRACKING_THRESHOLD_DBHZ, abs=0.01)


def test_info_radii():
    jam = JammerConfig(id="j", x=1, y=2, power_w=5.0, path_loss_exponent=3, bands=["L1"])
    _, sim, _ = _setup([jam])
    (info,) = sim.info(0.0)
    clean, thr = physics.NOMINAL_CN0_DBHZ, physics.TRACKING_THRESHOLD_DBHZ
    assert info.power_w == 5.0 and (info.x, info.y) == (1, 2) and info.bands == ["L1"]
    assert info.deny_radius_m == pytest.approx(physics.radius_for_cn0(5.0, thr, clean, 3))
    assert info.degrade_radius_m == pytest.approx(
        physics.radius_for_cn0(5.0, clean - physics.DEGRADE_DROP_DB, clean, 3)
    )
    assert info.degrade_radius_m > info.deny_radius_m


def test_add_remove():
    bus, sim, _ = _setup([])
    _at(bus, 0.0, 10, 0)
    assert sim.step(0.0)[0].bands == []
    sim.add_jammer(JammerConfig(id="j", x=0, y=0, power_w=1.0))
    with pytest.raises(ValueError):
        sim.add_jammer(JammerConfig(id="j", x=5, y=5, power_w=1.0))
    _at(bus, 1.0, 10, 0)
    assert len(sim.step(1.0)[0].bands) == 1
    assert [i.jammer_id for i in sim.info(1.0)] == ["j"]
    sim.remove_jammer("j")
    with pytest.raises(KeyError):
        sim.remove_jammer("j")
    _at(bus, 2.0, 10, 0)
    assert sim.step(2.0)[0].bands == []
    assert sim.info(2.0) == []


def test_two_jammers_power_sum():
    j1 = JammerConfig(id="a", x=-100, y=0, power_w=2.0)
    j2 = JammerConfig(id="b", x=100, y=0, power_w=2.0)
    bus, sim, _ = _setup([j1, j2])
    _at(bus, 0.0, 0, 0)
    (msg,) = sim.step(0.0)
    assert {b.jammer_id for b in msg.bands} == {"a", "b"}
    single = physics.j_s_db(2.0, 100.0)
    combined = physics.combine_db(b.j_s_db for b in msg.bands)
    assert combined == pytest.approx(single + 3.0103, abs=1e-3)
