import math
import re
import subprocess
import sys
from pathlib import Path

import pytest
from drone import Drone
from drone.cli import main
from sim_core import (
    Command,
    DroneConfig,
    GnssEpoch,
    InProcessBus,
    SatObs,
    Telemetry,
    Topics,
)

PKG = Path(__file__).resolve().parents[1]


def make(wp=((0, 0), (100, 0)), seed=0, **kw):
    kw.setdefault("speed_mps", 10.0)
    kw.setdefault("wind_mps", 0.0)
    bus = InProcessBus()
    cfg = DroneConfig(id="d", waypoints=list(wp), **kw)
    return Drone(cfg, bus, seed=seed), bus


def fly(d, n, start=0):
    for i in range(start, start + n):
        d.step(float(i), 0.0 if i == 0 else 1.0)
        d.report(float(i))
        if d.finished:
            return i
    return start + n


def test_flies_route_and_arrives():
    d, _ = make()
    last = fly(d, 100)
    assert d.finished and d.state.mode == "ARRIVED"
    assert last == 10
    assert d.state.x == pytest.approx(100.0) and d.state.y == pytest.approx(0.0)
    assert d.estimate == pytest.approx((100.0, 0.0))


def test_no_overshoot_with_large_step():
    d, _ = make(speed_mps=30.0)
    fly(d, 100)
    assert d.state.x == pytest.approx(100.0)


def test_loop_never_finishes():
    d, _ = make(wp=((0, 0), (50, 0), (50, 50)), loop=True)
    fly(d, 200)
    assert not d.finished and d.state.mode == "MISSION"
    assert -1 <= d.state.x <= 51 and -1 <= d.state.y <= 51


def test_single_waypoint_and_zero_speed():
    d, _ = make(wp=((5, 5),))
    s = d.step(0.0, 0.0)
    assert s.mode == "ARRIVED" and d.finished and (s.x, s.y) == (5, 5)
    d2, _ = make(speed_mps=0.0)
    d2.step(0.0, 0.0)
    assert d2.state.mode == "ARRIVED"
    d3, _ = make(wp=((5, 5),), loop=True)
    fly(d3, 5)
    assert d3.state.mode == "MISSION"


def test_steers_from_estimate_wind_no_gnss():
    d, _ = make(wp=((0, 0), (1000, 0)), wind_mps=2.0)
    fly(d, 200)
    assert d.finished
    assert d.estimate == pytest.approx((1000.0, 0.0))
    err = math.hypot(d.state.x - 1000.0, d.state.y)
    assert err == pytest.approx(2.0 * 100, rel=0.05)  # ~100 s of flight


def test_with_perfect_gnss_stays_on_route():
    d, bus = make(wp=((0, 0), (1000, 0)), wind_mps=2.0)
    for i in range(300):
        ts = float(i)
        d.step(ts, 0.0 if i == 0 else 1.0)
        bus.publish(
            Topics.gnss("d"),
            GnssEpoch(ts=ts, drone_id="d", fix_valid=True, x=d.state.x, y=d.state.y),
        )
        d.report(ts)
        if d.finished:
            break
    assert d.finished
    assert math.hypot(d.state.x - 1000.0, d.state.y) < 10.0  # about wind * one tick of lag


def test_wind_magnitude_and_seed():
    a, _ = make(wind_mps=3.0, seed=1)
    assert math.hypot(*a._wind) == pytest.approx(3.0)
    b, _ = make(wind_mps=3.0, seed=2)
    assert a._wind != b._wind


def test_telemetry_aggregates():
    d, bus = make()
    got = []
    bus.subscribe(Topics.telemetry("d"), lambda _t, m: got.append(m))
    d.step(0.0, 0.0)
    sats = [
        SatObs(sat_id="G01", system="G", cn0_dbhz=40.0),
        SatObs(sat_id="G02", system="G", cn0_dbhz=30.0),
        SatObs(sat_id="G03", system="G", cn0_dbhz=None, tracked=False),
        SatObs(sat_id="G04", system="G", cn0_dbhz=20.0, tracked=False),
    ]
    bus.publish(
        Topics.gnss("d"), GnssEpoch(ts=0.0, drone_id="d", sats=sats, fix_valid=True, x=1.0, y=2.0)
    )
    t = d.report(0.0)
    assert got == [t] and isinstance(t, Telemetry)
    assert t.sat_count == 2 and t.avg_cn0 == 35.0 and t.min_cn0 == 30.0
    assert t.cn0_std == pytest.approx(5.0)
    assert t.fix_valid and (t.x, t.y) == (1.0, 2.0)


def test_epoch_without_tracked_sats():
    d, bus = make()
    d.step(0.0, 0.0)
    bus.publish(Topics.gnss("d"), GnssEpoch(ts=0.0, drone_id="d"))
    t = d.report(0.0)
    assert t.sat_count == 0 and t.avg_cn0 is None and t.cn0_std is None and not t.fix_valid


def test_standalone_telemetry_has_no_fix():
    d, _ = make()
    d.step(0.0, 0.0)
    t = d.report(0.0)
    assert not t.fix_valid and t.sat_count == 0
    assert t.avg_cn0 is None and t.min_cn0 is None and t.cn0_std is None


def test_stale_epoch_ignored_in_report():
    d, bus = make()
    d.step(0.0, 0.0)
    bus.publish(Topics.gnss("d"), GnssEpoch(ts=0.0, drone_id="d", fix_valid=True, x=0.0, y=0.0))
    d.report(0.0)
    d.step(1.0, 1.0)
    assert not d.report(1.0).fix_valid


def test_no_fix_epoch_keeps_estimate():
    d, bus = make()
    d.step(0.0, 0.0)
    d.step(1.0, 1.0)
    bus.publish(Topics.gnss("d"), GnssEpoch(ts=1.0, drone_id="d", fix_valid=False, x=999.0, y=9.0))
    assert d.estimate == pytest.approx((10.0, 0.0))


def cmd(bus, action):
    bus.publish(Topics.command("d"), Command(ts=0.0, drone_id="d", action=action))


def test_hold_and_resume():
    d, bus = make(wind_mps=1.0)
    fly(d, 3)
    cmd(bus, "HOLD")
    est = d.estimate
    p = (d.state.x, d.state.y)
    s = d.step(3.0, 1.0)
    assert s.mode == "HOLD" and s.speed_mps == 0.0 and d.estimate == est
    assert (s.x, s.y) != p  # wind still pushes
    cmd(bus, "RESUME")
    assert d.step(4.0, 1.0).mode == "MISSION"
    assert d.estimate[0] > est[0]


def test_resume_only_from_hold():
    d, bus = make()
    cmd(bus, "RESUME")
    assert d.step(0.0, 0.0).mode == "MISSION"
    cmd(bus, "LAND")
    cmd(bus, "RESUME")
    assert d.step(1.0, 1.0).mode == "LANDING"


def test_land_sequence():
    d, bus = make(wind_mps=1.0)
    fly(d, 2)
    cmd(bus, "LAND")
    modes = []
    for i in range(2, 15):
        modes.append(d.step(float(i), 1.0).mode)
    assert modes[:9] == ["LANDING"] * 9
    assert modes[9] == "LANDED" and d.finished
    p = (d.state.x, d.state.y)
    d.step(20.0, 1.0)
    assert (d.state.x, d.state.y) == p


def reroute(bus, waypoints):
    bus.publish(
        Topics.command("d"),
        Command(ts=0.0, drone_id="d", action="REROUTE", waypoints=list(waypoints)),
    )


def test_reroute_from_mission_heads_to_first_new_waypoint():
    d, bus = make(wp=((0, 0), (100, 0)), loop=True)
    fly(d, 4)  # estimate at (30, 0), heading to index 1
    assert d.target_index == 1
    reroute(bus, [(30, 50), (80, 50)])
    assert d.mode == "MISSION" and d.waypoints == [(30.0, 50.0), (80.0, 50.0)]
    assert d.target_index == 0
    s = d.step(4.0, 1.0)
    assert d.estimate == pytest.approx((30.0, 10.0))  # straight up from where it believed it was
    assert s.heading_rad == pytest.approx(math.pi / 2)
    assert d.report(4.0).target_index == 0
    last = fly(d, 100, start=5)
    assert d.state.mode == "ARRIVED" and d.estimate == pytest.approx((80.0, 50.0))
    assert last < 20  # the rerouted route does not loop even though the config did
    assert d.target_index is None


def test_reroute_steers_from_the_estimate_not_the_truth():
    d, bus = make(wp=((0, 0), (100, 0)), wind_mps=2.0)
    fly(d, 5)
    est, true = d.estimate, (d.state.x, d.state.y)
    assert est != pytest.approx(true)
    reroute(bus, [(est[0], est[1] + 100)])
    d.step(5.0, 1.0)
    # the commanded move was straight "up" from the estimate
    assert d.estimate == pytest.approx((est[0], est[1] + 10))


def test_reroute_from_hold_and_arrived():
    d, bus = make()
    fly(d, 3)
    cmd(bus, "HOLD")
    reroute(bus, [(0, 100)])
    assert d.step(3.0, 1.0).mode == "MISSION"
    fly(d, 200, start=4)
    assert d.state.mode == "ARRIVED" and d.estimate == pytest.approx((0.0, 100.0))
    # an arrived drone takes a new route too
    reroute(bus, [(50, 100), (50, 150)])
    assert d.step(300.0, 1.0).mode == "MISSION" and not d.finished
    fly(d, 100, start=301)
    assert d.estimate == pytest.approx((50.0, 150.0))


def test_planning_start_then_single_waypoint_route_is_flown():
    d, bus = make(wp=((5, 5),))
    assert d.step(0.0, 0.0).mode == "ARRIVED" and d.target_index is None
    reroute(bus, [(5, 55)])
    fly(d, 20, start=1)
    assert d.state.mode == "ARRIVED" and d.estimate == pytest.approx((5.0, 55.0))


def test_reroute_ignored_when_landing_or_landed_or_empty():
    d, bus = make()
    fly(d, 2)
    reroute(bus, [])
    assert d.waypoints == [(0.0, 0.0), (100.0, 0.0)]
    cmd(bus, "LAND")
    reroute(bus, [(0, 100)])
    assert d.mode == "LANDING" and d.waypoints == [(0.0, 0.0), (100.0, 0.0)]
    fly(d, 20, start=2)
    assert d.state.mode == "LANDED"
    reroute(bus, [(0, 100)])
    assert d.step(30.0, 1.0).mode == "LANDED"


def test_determinism():
    def run():
        d, _ = make(wp=((0, 0), (200, 100), (0, 100)), wind_mps=1.5, seed=7)
        out = []
        for i in range(60):
            s = d.step(float(i), 0.0 if i == 0 else 1.0)
            out.append((s.x, s.y, s.mode, d.estimate))
        return out

    assert run() == run()


def test_forbidden_imports():
    allowed = {"sim_core", "pydantic", "drone", "__future__"}
    stdlib = sys.stdlib_module_names
    pat = re.compile(r"^\s*(?:from\s+(\S+)\s+import|import\s+(\S+))", re.MULTILINE)
    for path in (PKG / "src" / "drone").rglob("*.py"):
        for m in pat.finditer(path.read_text()):
            name = m.group(1) or m.group(2)
            if name.startswith("."):
                continue
            root = name.split(".")[0].rstrip(",")
            assert root in allowed or root in stdlib, f"{path.name} imports {root}"
            assert root not in {
                "gnss_sim",
                "jammer_sim",
                "runner",
                "operator_station",
                "detector",
                "telemetry_store",
            }


def test_cli_main(monkeypatch, capsys):
    route = PKG / "examples" / "route.toml"
    monkeypatch.setattr(sys, "argv", ["drone", "--route", str(route), "--max-ticks", "5"])
    main()
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 5 and "mode=MISSION" in lines[0] and "fix=no" in lines[0]


def test_cli_runs_to_arrival(monkeypatch, capsys):
    route = PKG / "examples" / "route.toml"
    monkeypatch.setattr(sys, "argv", ["drone", "--route", str(route), "--max-ticks", "1000"])
    main()
    lines = capsys.readouterr().out.strip().splitlines()
    assert "mode=ARRIVED" in lines[-1] and len(lines) < 1000


def test_cli_subprocess():
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "drone.cli",
            "--route",
            str(PKG / "examples" / "route.toml"),
            "--max-ticks",
            "3",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert len(r.stdout.strip().splitlines()) == 3
