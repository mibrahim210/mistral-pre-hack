"""End-to-end headless tests for swarm triangulation, mapping mode, and tactical options."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from runner import Simulation
from sim_core import SwarmConfig, load_scenario

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def _make_swarm_sim() -> Simulation:
    sc = load_scenario(SCENARIOS / "swarm_triangulate.toml")
    sc.operator.store = "memory"
    sc.operator.detect = False
    sc.operator.agent = "stub"
    return Simulation(sc)


def _run_until_decision(sim: Simulation, max_ticks: int = 160):
    snap = None
    for _ in range(max_ticks):
        snap = sim.step()
        if snap.swarm_decisions and snap.swarm_decisions[0].status == "awaiting_decision":
            return snap
    pytest.fail("Swarm decision did not reach awaiting_decision in time")


def test_swarm_halts_at_rim_triangulates_and_opens_decision():
    sim = _make_swarm_sim()
    snap = _run_until_decision(sim)
    assert snap.mode == "triangulate_map"
    assert len(snap.drones) == 6
    assert len(snap.rf_map) > 15

    # Lead drones stopped immediately on rim while STILL holding valid GNSS fix
    halted = [d for d in snap.drones if d.state.mode == "HOLD"]
    assert len(halted) >= 2
    assert all(d.telemetry is not None and d.telemetry.fix_valid for d in halted)

    # Emitter localized accurately near true jam-central (3000, 2080)
    assert len(snap.emitter_estimates) >= 1
    est = snap.emitter_estimates[0]
    err = math.hypot(est.x - 3000.0, est.y - 2080.0)
    assert err < 200.0
    assert 0.0 < est.confidence <= 1.0

    dec = snap.swarm_decisions[0]
    assert dec.status == "awaiting_decision"
    kinds = {o.kind for o in dec.options}
    assert {"FALLBACK", "REROUTE_BYPASS", "RETARGET_EMITTER", "PROCEED_ML_NAV"} <= kinds


def test_probe_tightens_triangulation_confidence_and_aperture():
    sim = _make_swarm_sim()
    snap0 = _run_until_decision(sim)
    dec0 = snap0.swarm_decisions[0]
    conf_before = snap0.emitter_estimates[0].confidence
    span_before = snap0.emitter_estimates[0].azimuth_span_deg
    probe_opt = next((o for o in dec0.options if o.kind == "PROBE_TRIANGULATE"), None)
    assert probe_opt is not None

    sim.execute_decision(dec0.decision_id, probe_opt.option_id)
    assert sim.snapshot().swarm_decisions[0].status == "mapping"

    snap1 = _run_until_decision(sim, max_ticks=220)
    est1 = snap1.emitter_estimates[0]
    assert est1.azimuth_span_deg > span_before + 30.0
    assert est1.confidence > conf_before + 0.25
    assert est1.confidence >= 0.70
    assert math.hypot(est1.x - 3000.0, est1.y - 2080.0) < 100.0


def test_execute_fallback_option_withdraws_safely():
    sim = _make_swarm_sim()
    snap0 = _run_until_decision(sim)
    dec = snap0.swarm_decisions[0]
    fb = next(o for o in dec.options if o.kind == "FALLBACK")
    sim.execute_decision(dec.decision_id, fb.option_id)
    assert sim.snapshot().swarm_decisions[0].status == "executed"

    for _ in range(80):
        snap = sim.step()
    # All drones moved west/outward in GNSS mode with valid fixes
    assert all(d.state.nav_mode == "GNSS" for d in snap.drones)
    assert all(d.telemetry is not None and d.telemetry.fix_valid for d in snap.drones)
    assert all(d.state.x < 1500.0 for d in snap.drones)


def test_execute_bypass_option_routes_around_zone_in_gnss():
    sim = _make_swarm_sim()
    snap0 = _run_until_decision(sim)
    dec = snap0.swarm_decisions[0]
    bp = next(o for o in dec.options if o.kind == "REROUTE_BYPASS")
    sim.execute_decision(dec.decision_id, bp.option_id)

    for _ in range(100):
        snap = sim.step()
    assert all(d.state.nav_mode == "GNSS" for d in snap.drones)
    # Drones moved off the central y=2000 corridor toward the bypass flank
    mean_y = sum(d.state.y for d in snap.drones) / len(snap.drones)
    assert abs(mean_y - 2000.0) > 400.0


def test_execute_retarget_emitter_confirms_jammer_under_ml_nav():
    sim = _make_swarm_sim()
    snap0 = _run_until_decision(sim)
    dec = snap0.swarm_decisions[0]
    rt = next(o for o in dec.options if o.kind == "RETARGET_EMITTER")
    sim.execute_decision(dec.decision_id, rt.option_id)

    confirmed = False
    snap = snap0
    for _ in range(260):
        snap = sim.step()
        if any(e.status == "confirmed" for e in snap.emitter_estimates):
            confirmed = True
            break

    assert confirmed
    assert all(d.state.nav_mode == "ML_NAV" for d in snap.drones)
    # Confirming drone stopped/held cleanly near the emitter with bounded ML drift
    confirming = [d for d in snap.drones if d.state.mode in ("HOLD", "ARRIVED")]
    assert confirming
    assert all(d.telemetry.ml_drift_est_m < 10.0 for d in confirming)


def test_execute_proceed_ml_nav_traverses_jammed_zone_to_objective():
    sim = _make_swarm_sim()
    snap0 = _run_until_decision(sim)
    dec = snap0.swarm_decisions[0]
    ml = next(o for o in dec.options if o.kind == "PROCEED_ML_NAV")
    sim.execute_decision(dec.decision_id, ml.option_id)

    saw_denied_in_ml = False
    snap = snap0
    for _ in range(420):
        snap = sim.step()
        if any(
            d.state.nav_mode == "ML_NAV" and d.telemetry is not None and not d.telemetry.fix_valid
            for d in snap.drones
        ):
            saw_denied_in_ml = True
        if all(d.state.mode == "ARRIVED" for d in snap.drones):
            break

    assert saw_denied_in_ml
    assert all(d.state.nav_mode == "ML_NAV" for d in snap.drones)
    assert all(d.state.mode == "ARRIVED" for d in snap.drones)
    # Reached the eastern objective cleanly despite crossing the denied zone!
    assert all(d.state.x > 4900.0 for d in snap.drones)


def test_live_mode_toggle_add_swarm_and_swarm_commands():
    sim = _make_swarm_sim()
    sim.step()
    added = sim.add_swarm(
        SwarmConfig(
            id="swarm-2",
            prefix="s2",
            count=4,
            formation="diamond",
            spacing_m=200.0,
            waypoints=[(500.0, 3500.0), (5000.0, 3500.0)],
        )
    )
    assert len(added) == 4
    sim.send_swarm_command("swarm-2", "SET_NAV_MODE", nav_mode="ML_NAV")
    snap = sim.snapshot()
    s2 = [d for d in snap.drones if d.state.swarm_id == "swarm-2"]
    assert len(s2) == 4 and all(d.state.nav_mode == "ML_NAV" for d in s2)

    sim.set_mode("standard")
    snap_std = sim.snapshot()
    assert snap_std.mode == "standard" and snap_std.emitter_estimates == []
    sim.set_mode("triangulate_map")
    assert sim.snapshot().mode == "triangulate_map"


def test_probe_then_proceed_ml_nav_sends_all_drones_including_probes_to_objective():
    sim = _make_swarm_sim()
    snap0 = _run_until_decision(sim)
    dec0 = snap0.swarm_decisions[0]
    probe = next(o for o in dec0.options if o.kind == "PROBE_TRIANGULATE")
    sim.execute_decision(dec0.decision_id, probe.option_id)

    snap1 = _run_until_decision(sim, max_ticks=220)
    dec1 = snap1.swarm_decisions[0]
    ml = next(o for o in dec1.options if o.kind == "PROCEED_ML_NAV")
    sim.execute_decision(dec1.decision_id, ml.option_id)

    snap = snap1
    for _ in range(480):
        snap = sim.step()
        if all(d.state.mode == "ARRIVED" for d in snap.drones):
            break

    assert all(d.state.mode == "ARRIVED" for d in snap.drones)
    assert all(d.state.nav_mode == "ML_NAV" for d in snap.drones)
    # Every drone — including the 2 flanking probes — reached the eastern objective!
    assert all(d.state.x > 4900.0 for d in snap.drones)


def test_detector_enabled_bypass_no_spurious_rehalt_and_discovers_second_jammer():
    sc = load_scenario(SCENARIOS / "swarm_triangulate.toml")
    sc.operator.store = "memory"
    sc.operator.agent = "stub"
    sc.operator.detector = {"forecaster": "naive"}
    sim = Simulation(sc)
    snap0 = _run_until_decision(sim)
    dec0 = snap0.swarm_decisions[0]
    bp = next(o for o in dec0.options if o.kind == "REROUTE_BYPASS")
    sim.execute_decision(dec0.decision_id, bp.option_id)

    # First 80 ticks after bypass: no spurious re-halt from detector clearing _cleared!
    snap = snap0
    for _ in range(80):
        snap = sim.step()
    assert len(snap.swarm_decisions) == 1
    assert all(d.state.mode == "MISSION" for d in snap.drones)

    # Continuing south encounters jam-south and separates both emitters cleanly.
    for _ in range(150):
        snap = sim.step()
    assert len(snap.emitter_estimates) == 2


def test_switching_to_standard_mode_opens_incidents_instead_of_deadlocking():
    sc = load_scenario(SCENARIOS / "swarm_triangulate.toml")
    sc.operator.store = "memory"
    sc.operator.agent = "stub"
    sc.operator.detector = {"forecaster": "naive"}
    sim = Simulation(sc)
    sim.step()
    sim.set_mode("standard")
    snap = sim.snapshot()
    for _ in range(200):
        snap = sim.step()
    assert snap.mode == "standard"
    assert len(snap.incidents) >= 1
    assert len(snap.swarm_decisions) == 0


def test_spoofer_rim_stop_confirmation_and_clean_ml_nav_no_phantom_spoofer():
    from sim_core import OperatorConfig, Scenario, SpooferConfig, WorldConfig

    # 1. Spoofer triggers immediate rim-stop & confirmation even with detect=False
    sc_sp = Scenario(
        name="spoof_tri",
        seed=5,
        world=WorldConfig(width_m=6000.0, height_m=4000.0),
        operator=OperatorConfig(
            store="memory",
            detect=False,
            agent="stub",
            mode="triangulate_map",
            immediate_edge_stop=True,
            decision_collect_s=6.0,
        ),
        swarms=[
            SwarmConfig(
                id="swarm-1",
                prefix="s1",
                count=4,
                formation="wedge",
                spacing_m=220.0,
                waypoints=[(500.0, 2000.0), (5000.0, 2000.0)],
            )
        ],
        spoofers=[
            SpooferConfig(
                id="sp-1", x=2500.0, y=2000.0, radius_m=500.0, offset_x_m=0.0, offset_y_m=300.0
            )
        ],
    )
    sim_sp = Simulation(sc_sp)
    snap_sp = _run_until_decision(sim_sp, max_ticks=200)
    dec_sp = snap_sp.swarm_decisions[0]
    rt_sp = next(o for o in dec_sp.options if o.kind == "RETARGET_EMITTER")
    sim_sp.execute_decision(dec_sp.decision_id, rt_sp.option_id)
    for _ in range(120):
        snap_sp = sim_sp.step()
        if any(e.kind == "spoofer" and e.status == "confirmed" for e in snap_sp.emitter_estimates):
            break
    assert any(e.kind == "spoofer" and e.status == "confirmed" for e in snap_sp.emitter_estimates)

    # 2. Clean-air ML_NAV speed drop with detect=True must NOT create a phantom spoofer
    sc_clean = Scenario(
        name="ml_clean",
        seed=1,
        world=WorldConfig(width_m=6000.0, height_m=4000.0),
        operator=OperatorConfig(
            store="memory",
            detect=True,
            detector={"forecaster": "naive"},
            agent="stub",
            mode="triangulate_map",
            immediate_edge_stop=True,
        ),
        swarms=[
            SwarmConfig(
                id="swarm-1",
                prefix="s1",
                count=4,
                formation="wedge",
                spacing_m=220.0,
                waypoints=[(500.0, 2000.0), (5500.0, 2000.0)],
            )
        ],
    )
    sim_clean = Simulation(sc_clean)
    snap_clean = sim_clean.snapshot()
    for t in range(135):
        snap_clean = sim_clean.step()
        if t == 100:
            sim_clean.send_swarm_command("swarm-1", "SET_NAV_MODE", nav_mode="ML_NAV")
    assert snap_clean.emitter_estimates == []


def test_two_swarms_two_jammers_target_their_own_emitter():
    sc = load_scenario(SCENARIOS / "swarm_triangulate.toml")
    sc.operator.store = "memory"
    sc.operator.detect = False
    sc.operator.agent = "stub"
    sim = Simulation(sc)
    sim.add_swarm(
        SwarmConfig(
            id="swarm-2",
            prefix="s2",
            count=4,
            formation="wedge",
            spacing_m=220.0,
            waypoints=[(5800.0, 900.0), (3200.0, 900.0)],
        )
    )
    snap = sim.snapshot()
    for _ in range(140):
        snap = sim.step()
    assert len(snap.emitter_estimates) == 2
    by_swarm = {d.swarm_id: d for d in snap.swarm_decisions}
    assert {"swarm-1", "swarm-2"} <= set(by_swarm)
    em_s1 = by_swarm["swarm-1"].emitters[0]
    em_s2 = by_swarm["swarm-2"].emitters[0]
    assert em_s1.emitter_id != em_s2.emitter_id
    assert math.hypot(em_s1.x - 3000.0, em_s1.y - 2080.0) < 250.0
    assert math.hypot(em_s2.x - 4300.0, em_s2.y - 900.0) < 250.0
