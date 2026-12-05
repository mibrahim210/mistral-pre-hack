"""Tests for onboard immediate zone-edge stopping and ML_NAV non-GPS control."""

from __future__ import annotations

import math

import pytest
from drone import Drone
from sim_core import Command, DroneConfig, GnssEpoch, InProcessBus, SatObs, Topics


def _sats(cn0: float, n: int = 16) -> list[SatObs]:
    return [SatObs(sat_id=f"G{i:02d}", system="G", cn0_dbhz=cn0, tracked=True) for i in range(n)]


def test_onboard_edge_stop_halts_within_two_degraded_ticks_keeping_fix():
    bus = InProcessBus()
    cfg = DroneConfig(
        id="d1",
        waypoints=[(0.0, 0.0), (2000.0, 0.0)],
        speed_mps=15.0,
        wind_mps=0.0,
        stop_on_zone_edge=True,
        edge_drop_db=3.5,
    )
    d = Drone(cfg, bus, seed=1)

    # 8 clean ticks establish clean baseline ~39.5 dB-Hz
    for t in range(8):
        s = d.step(float(t), 0.0 if t == 0 else 1.0)
        bus.publish(
            Topics.gnss("d1"),
            GnssEpoch(ts=float(t), drone_id="d1", sats=_sats(39.5), fix_valid=True, x=s.x, y=s.y),
        )
        d.report(float(t))
    assert d.mode == "MISSION"

    # Single transient glitch must NOT halt the drone
    s = d.step(8.0, 1.0)
    bus.publish(
        Topics.gnss("d1"),
        GnssEpoch(ts=8.0, drone_id="d1", sats=_sats(35.0), fix_valid=True, x=s.x, y=s.y),
    )
    assert d.mode == "MISSION"
    s = d.step(9.0, 1.0)
    bus.publish(
        Topics.gnss("d1"),
        GnssEpoch(ts=9.0, drone_id="d1", sats=_sats(39.5), fix_valid=True, x=s.x, y=s.y),
    )
    assert d.mode == "MISSION"

    # Two consecutive degraded rim ticks (still fix_valid=True!) immediately halt the drone
    s = d.step(10.0, 1.0)
    bus.publish(
        Topics.gnss("d1"),
        GnssEpoch(ts=10.0, drone_id="d1", sats=_sats(35.5), fix_valid=True, x=s.x, y=s.y),
    )
    assert d.mode == "MISSION"
    s = d.step(11.0, 1.0)
    bus.publish(
        Topics.gnss("d1"),
        GnssEpoch(ts=11.0, drone_id="d1", sats=_sats(35.2), fix_valid=True, x=s.x, y=s.y),
    )
    assert d.mode == "HOLD"
    tel = d.report(11.0)
    assert tel.fix_valid is True and tel.avg_cn0 == pytest.approx(35.2)

    # Next step produces zero displacement
    pos_before = (d.state.x, d.state.y)
    s_hold = d.step(12.0, 1.0)
    assert s_hold.mode == "HOLD" and s_hold.speed_mps == 0.0
    assert (s_hold.x, s_hold.y) == pos_before


def test_onboard_edge_stop_clears_on_resume_and_rearms_when_clean():
    bus = InProcessBus()
    cfg = DroneConfig(
        id="d1",
        waypoints=[(0.0, 0.0), (2000.0, 0.0)],
        speed_mps=15.0,
        wind_mps=0.0,
        stop_on_zone_edge=True,
        edge_drop_db=3.5,
    )
    d = Drone(cfg, bus, seed=2)
    for t in range(5):
        s = d.step(float(t), 0.0 if t == 0 else 1.0)
        bus.publish(
            Topics.gnss("d1"),
            GnssEpoch(ts=float(t), drone_id="d1", sats=_sats(39.5), fix_valid=True, x=s.x, y=s.y),
        )
    # Trigger halt
    for t in (5, 6):
        s = d.step(float(t), 1.0)
        bus.publish(
            Topics.gnss("d1"),
            GnssEpoch(ts=float(t), drone_id="d1", sats=_sats(35.0), fix_valid=True, x=s.x, y=s.y),
        )
    assert d.mode == "HOLD"

    # Operator resumes: drone stays in MISSION while leaving degraded zone
    bus.publish(Topics.command("d1"), Command(ts=6.0, drone_id="d1", action="RESUME"))
    for t in (7, 8, 9):
        s = d.step(float(t), 1.0)
        bus.publish(
            Topics.gnss("d1"),
            GnssEpoch(ts=float(t), drone_id="d1", sats=_sats(35.0), fix_valid=True, x=s.x, y=s.y),
        )
        assert d.mode == "MISSION"

    # 3 clean ticks re-arm edge guard
    for t in (10, 11, 12):
        s = d.step(float(t), 1.0)
        bus.publish(
            Topics.gnss("d1"),
            GnssEpoch(ts=float(t), drone_id="d1", sats=_sats(39.5), fix_valid=True, x=s.x, y=s.y),
        )
    # Re-entering degraded zone halts again
    for t in (13, 14):
        s = d.step(float(t), 1.0)
        bus.publish(
            Topics.gnss("d1"),
            GnssEpoch(ts=float(t), drone_id="d1", sats=_sats(34.5), fix_valid=True, x=s.x, y=s.y),
        )
    assert d.mode == "HOLD"


def test_ml_nav_ignores_gnss_loss_and_spoofing_with_bounded_drift():
    # Compare GNSS dead-reckoning (in strong wind) vs ML_NAV over 1000 m transit
    bus_dr = InProcessBus()
    cfg_dr = DroneConfig(
        id="dr", waypoints=[(0.0, 0.0), (1000.0, 0.0)], speed_mps=15.0, wind_mps=2.5
    )
    d_dr = Drone(cfg_dr, bus_dr, seed=7)

    bus_ml = InProcessBus()
    cfg_ml = DroneConfig(
        id="ml",
        waypoints=[(0.0, 0.0), (1000.0, 0.0)],
        speed_mps=15.0,
        wind_mps=2.5,
        ml_drift_mps=0.12,
        ml_speed_factor=0.75,
        stop_on_zone_edge=True,
    )
    d_ml = Drone(cfg_ml, bus_ml, seed=7)
    bus_ml.publish(
        Topics.command("ml"), Command(ts=0.0, drone_id="ml", action="SET_NAV_MODE", nav_mode="ML_NAV")
    )
    assert d_ml.nav_mode == "ML_NAV"

    ml_speeds = []
    for t in range(150):
        ts = float(t)
        dt = 0.0 if t == 0 else 1.0
        d_dr.step(ts, dt)
        s_ml = d_ml.step(ts, dt)
        if t > 0 and s_ml.mode == "MISSION":
            ml_speeds.append(s_ml.speed_mps)
        # Feed aggressive spoofed coordinates AND lost-fix epochs to ML_NAV drone
        if t % 2 == 0:
            bus_ml.publish(
                Topics.gnss("ml"),
                GnssEpoch(
                    ts=ts,
                    drone_id="ml",
                    sats=_sats(43.0),
                    fix_valid=True,
                    x=s_ml.x + 900.0,
                    y=s_ml.y - 900.0,
                ),
            )
        else:
            bus_ml.publish(Topics.gnss("ml"), GnssEpoch(ts=ts, drone_id="ml", fix_valid=False))
        d_dr.report(ts)
        tel_ml = d_ml.report(ts)
        if d_ml.finished and d_dr.finished:
            break

    assert d_ml.finished and d_ml.state.mode == "ARRIVED"
    assert d_ml.state.nav_mode == "ML_NAV"
    assert tel_ml.nav_mode == "ML_NAV" and tel_ml.ml_drift_est_m > 0.5
    # Effective speed matches ml_speed_factor (15 * 0.75 = 11.25 m/s)
    assert ml_speeds[0] == pytest.approx(15.0 * 0.75, abs=0.5)

    err_dr = math.hypot(d_dr.state.x - 1000.0, d_dr.state.y)
    err_ml = math.hypot(d_ml.state.x - 1000.0, d_ml.state.y)
    assert err_dr > 100.0  # wind pushed dead reckoning far off target
    assert err_ml < 15.0  # ML_NAV ignored spoofing/loss & rejected wind with tiny drift


def test_atomic_reroute_with_nav_mode_and_switch_back_to_gnss():
    bus = InProcessBus()
    cfg = DroneConfig(id="d", waypoints=[(0.0, 0.0), (500.0, 0.0)], speed_mps=15.0, wind_mps=0.0)
    d = Drone(cfg, bus, seed=3)
    d.step(0.0, 0.0)
    bus.publish(
        Topics.command("d"),
        Command(ts=1.0, drone_id="d", action="REROUTE", waypoints=[(300.0, 300.0)], nav_mode="ML_NAV"),
    )
    assert d.nav_mode == "ML_NAV" and d.waypoints == [(300.0, 300.0)]
    for t in range(1, 5):
        d.step(float(t), 1.0)
    assert d.ml_drift_est_m > 0.0

    bus.publish(
        Topics.command("d"), Command(ts=5.0, drone_id="d", action="SET_NAV_MODE", nav_mode="GNSS")
    )
    assert d.nav_mode == "GNSS"
    bus.publish(
        Topics.gnss("d"),
        GnssEpoch(ts=5.0, drone_id="d", sats=_sats(39.5), fix_valid=True, x=d.state.x, y=d.state.y),
    )
    assert d.ml_drift_est_m == 0.0
