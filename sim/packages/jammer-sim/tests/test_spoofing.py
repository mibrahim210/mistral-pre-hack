from __future__ import annotations

import itertools
import math

import pytest
from jammer_sim import JammerSim
from jammer_sim.sim import CAPTURE_RAMP_S, EDGE_TAPER_FRACTION
from sim_core import (
    DroneState,
    GnssConfig,
    InProcessBus,
    Interference,
    JammerConfig,
    SpooferConfig,
    Topics,
    physics,
)


def _setup(jammers=(), spoofers=None, gnss=None):
    bus = InProcessBus()
    sim = JammerSim(list(jammers), bus, gnss=gnss, spoofers=spoofers)
    received: list[Interference] = []
    bus.subscribe(Topics.interference("*"), lambda _t, m: received.append(m))
    return bus, sim, received


def _at(bus, ts, x, y, drone_id="d1"):
    bus.publish(Topics.state(drone_id), DroneState(ts=ts, drone_id=drone_id, x=x, y=y))


def _step(bus, sim, ts, x, y, drone_id="d1"):
    _at(bus, ts, x, y, drone_id)
    (msg,) = [m for m in sim.step(ts) if m.drone_id == drone_id]
    return msg


SPF = SpooferConfig(id="s", x=0, y=0, radius_m=1000, offset_x_m=0, offset_y_m=300, drift_mps=3)


def test_no_spoof_outside_radius_and_by_default():
    bus, sim, _ = _setup()
    assert _step(bus, sim, 0.0, 0, 0).spoof is None
    bus, sim, received = _setup(spoofers=[SPF])
    msg = _step(bus, sim, 0.0, 1500, 0)
    assert msg.spoof is None and received == [msg]


def test_capture_ramps_from_zero():
    bus, sim, _ = _setup(spoofers=[SPF])
    caps = [_step(bus, sim, float(t), 0, 0).spoof.capture for t in range(10)]
    assert caps[0] == 0.0
    for t, c in enumerate(caps):
        assert c == pytest.approx(min(1.0, t / CAPTURE_RAMP_S))
    assert caps[-1] == 1.0


def test_no_jump_at_capture_and_offset_walks_at_drift_then_saturates():
    bus, sim, _ = _setup(spoofers=[SPF])
    # 10 s outside, then inside from t=10
    for t in range(10):
        assert _step(bus, sim, float(t), 3000, 0).spoof is None
    offs = []
    for t in range(10, 250):
        sp = _step(bus, sim, float(t), 0, 0).spoof
        offs.append((sp.offset_x, sp.offset_y))
    assert offs[0] == (0.0, 0.0)
    for k, (ox, oy) in enumerate(offs):
        assert ox == 0.0
        assert oy == pytest.approx(min(300.0, 3.0 * k))
    steps = [b[1] - a[1] for a, b in itertools.pairwise(offs)]
    assert max(steps) == pytest.approx(3.0)
    assert offs[-1] == (0.0, 300.0)


def test_diagonal_offset_walks_along_its_direction():
    spf = SpooferConfig(id="s", x=0, y=0, radius_m=1000, offset_x_m=300, offset_y_m=-400)
    bus, sim, _ = _setup(spoofers=[spf])
    for t in range(11):
        sp = _step(bus, sim, float(t), 0, 0).spoof
    assert math.hypot(sp.offset_x, sp.offset_y) == pytest.approx(spf.drift_mps * 10)
    assert sp.offset_x / sp.offset_y == pytest.approx(300 / -400)


def test_cn0_level_uses_gnss_config_or_nominal():
    bus, sim, _ = _setup(spoofers=[SPF])
    assert _step(bus, sim, 0.0, 0, 0).spoof.cn0_dbhz == pytest.approx(
        physics.NOMINAL_CN0_DBHZ + SPF.cn0_boost_db
    )
    bus, sim, _ = _setup(spoofers=[SPF], gnss=GnssConfig(cn0_mean_dbhz=42.0))
    assert _step(bus, sim, 0.0, 0, 0).spoof.cn0_dbhz == pytest.approx(42.0 + SPF.cn0_boost_db)


def test_edge_taper():
    bus, sim, _ = _setup(spoofers=[SPF])
    inner = SPF.radius_m * (1 - EDGE_TAPER_FRACTION)
    for t in range(10):  # full ramp, deep inside
        _step(bus, sim, float(t), 0, 0)
    assert _step(bus, sim, 10.0, inner - 1, 0).spoof.capture == 1.0
    mid = (inner + SPF.radius_m) / 2
    assert _step(bus, sim, 11.0, mid, 0).spoof.capture == pytest.approx(0.5)
    near_edge = _step(bus, sim, 12.0, SPF.radius_m - 1, 0).spoof
    assert 0.0 < near_edge.capture < 0.02
    assert _step(bus, sim, 13.0, SPF.radius_m, 0).spoof is None


def test_release_on_exit_and_reentry_restarts():
    bus, sim, _ = _setup(spoofers=[SPF])
    for t in range(60):
        sp = _step(bus, sim, float(t), 0, 0).spoof
    assert sp.offset_y == pytest.approx(177.0) and sp.capture == 1.0
    assert _step(bus, sim, 60.0, 2000, 0).spoof is None
    again = _step(bus, sim, 61.0, 0, 0).spoof
    assert again.capture == 0.0 and (again.offset_x, again.offset_y) == (0.0, 0.0)
    assert _step(bus, sim, 63.0, 0, 0).spoof.offset_y == pytest.approx(6.0)


def test_release_on_schedule_end_and_start():
    spf = SPF.model_copy(update={"start_s": 10.0, "end_s": 50.0})
    bus, sim, _ = _setup(spoofers=[spf])
    for ts, expect in [(5.0, False), (10.0, True), (49.0, True), (50.0, False), (70.0, False)]:
        assert (_step(bus, sim, ts, 0, 0).spoof is not None) is expect, ts
        assert sim.spoofer_info(ts)[0].active is expect
    # captured from t=10, so at 49 the offset had walked 39 s * 3 m/s
    bus, sim, _ = _setup(spoofers=[spf])
    for t in range(10, 50):
        sp = _step(bus, sim, float(t), 0, 0).spoof
    assert sp.offset_y == pytest.approx(117.0)


def test_schedule_end_resets_capture_for_a_restarted_spoofer():
    bus, sim, _ = _setup(spoofers=[SPF.model_copy(update={"end_s": 30.0})])
    for t in range(30):
        _step(bus, sim, float(t), 0, 0)
    assert _step(bus, sim, 30.0, 0, 0).spoof is None
    sim.remove_spoofer("s")
    sim.add_spoofer(SPF.model_copy(update={"start_s": 40.0}))
    sp = _step(bus, sim, 40.0, 0, 0).spoof
    assert sp.capture == 0.0 and sp.offset_y == 0.0


def test_nearest_spoofer_wins():
    a = SpooferConfig(id="a", x=-300, y=0, radius_m=1000, offset_y_m=100)
    b = SpooferConfig(id="b", x=500, y=0, radius_m=1000, offset_y_m=-100)
    bus, sim, _ = _setup(spoofers=[a, b])
    assert _step(bus, sim, 0.0, 0, 0).spoof.spoofer_id == "a"
    assert _step(bus, sim, 1.0, 200, 0).spoof.spoofer_id == "b"
    # b's capture clock started when the drone entered b's radius (t=0), not when it won
    sp = _step(bus, sim, 5.0, 200, 0).spoof
    assert sp.spoofer_id == "b" and sp.offset_y == pytest.approx(-5 * b.drift_mps)


def test_per_drone_state():
    bus, sim, _ = _setup(spoofers=[SPF])
    for t in range(20):
        _at(bus, float(t), 0, 0, "a")
        _at(bus, float(t), 0 if t >= 10 else 5000, 0, "b")
        out = {m.drone_id: m for m in sim.step(float(t))}
    assert out["a"].spoof.offset_y == pytest.approx(57.0)
    assert out["b"].spoof.offset_y == pytest.approx(27.0)


def test_jamming_unchanged_with_spoofer_present():
    jam = JammerConfig(id="j", x=100, y=0, power_w=2.0, bands=["L1", "L5"])

    def run(spoofers):
        bus, sim, _ = _setup([jam], spoofers=spoofers)
        return [_step(bus, sim, float(t), 50.0 * t - 500, 30).bands for t in range(30)]

    assert run([SPF]) == run(None)
    bus, sim, _ = _setup([jam], spoofers=[SPF])
    msg = _step(bus, sim, 0.0, 0, 0)
    assert msg.spoof is not None and len(msg.bands) == 2


def test_add_remove_and_info():
    bus, sim, _ = _setup()
    assert sim.spoofer_info(0.0) == []
    sim.add_spoofer(SPF)
    with pytest.raises(ValueError):
        sim.add_spoofer(SPF.model_copy(update={"x": 5.0}))
    (info,) = sim.spoofer_info(0.0)
    assert (info.spoofer_id, info.x, info.y, info.radius_m, info.active) == (
        "s",
        0.0,
        0.0,
        1000.0,
        True,
    )
    assert _step(bus, sim, 0.0, 0, 0).spoof is not None
    sim.remove_spoofer("s")
    with pytest.raises(KeyError):
        sim.remove_spoofer("s")
    assert _step(bus, sim, 1.0, 0, 0).spoof is None
    assert sim.spoofer_info(1.0) == []
    # re-adding starts the capture again from zero
    sim.add_spoofer(SPF)
    sp = _step(bus, sim, 2.0, 0, 0).spoof
    assert sp.capture == 0.0 and sp.offset_y == 0.0


def test_info_lists_inactive_spoofers():
    spf = SPF.model_copy(update={"start_s": 100.0})
    _, sim, _ = _setup(spoofers=[spf])
    (info,) = sim.spoofer_info(0.0)
    assert info.active is False
    assert sim.spoofer_info(100.0)[0].active is True
