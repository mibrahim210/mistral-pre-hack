"""End-to-end tests of the whole loop with the synthetic source."""

from pathlib import Path

import pytest
from runner import Simulation
from sim_core import JammerConfig, load_scenario, physics

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def run(sim, ticks=None):
    snapshots = []
    while not sim.finished and (ticks is None or len(snapshots) < ticks):
        snapshots.append(sim.step())
    return snapshots


def single():
    return load_scenario(SCENARIOS / "single_jammer.toml")


def test_clean_flight_without_jammer():
    scenario = single()
    scenario.jammers = []
    snapshots = run(Simulation(scenario))
    for snap in snapshots[1:]:
        view = snap.drones[0]
        assert view.telemetry.fix_valid
        assert view.telemetry.sat_count == scenario.gnss.n_sats
        assert view.telemetry.avg_cn0 == pytest.approx(39.5, abs=1.0)
        error = physics.distance(view.state.x, view.state.y, view.telemetry.x, view.telemetry.y)
        assert error < 15
    assert snapshots[-1].drones[0].state.mode == "ARRIVED"


def test_signal_falls_near_the_jammer_and_recovers():
    scenario = single()
    jammer = scenario.jammers[0]
    snapshots = run(Simulation(scenario))
    info = snapshots[0].jammers[0]
    assert info.deny_radius_m == pytest.approx(600, rel=1e-3)
    inside, far = [], []
    for snap in snapshots:
        view = snap.drones[0]
        d = physics.distance(view.state.x, view.state.y, jammer.x, jammer.y)
        if d < info.deny_radius_m * 0.9:
            inside.append(view)
        elif d > info.degrade_radius_m:
            far.append(view)
    assert inside and far
    assert all(not v.telemetry.fix_valid and v.telemetry.sat_count == 0 for v in inside)
    assert all(v.telemetry.fix_valid for v in far[1:])
    # it flew in clean, lost the signal, and got it back before the end
    assert snapshots[1].drones[0].telemetry.fix_valid
    assert snapshots[-1].drones[0].telemetry.fix_valid
    # dead reckoning drifted while the fix was gone
    worst = max(
        physics.distance(v.state.x, v.state.y, v.telemetry.x, v.telemetry.y) for v in inside
    )
    assert worst > 5


def test_same_seed_same_run_and_different_seed_differs():
    a = [s.model_dump() for s in run(Simulation(single()), 120)]
    b = [s.model_dump() for s in run(Simulation(single()), 120)]
    assert a == b
    other = single()
    other.seed += 1
    c = [s.model_dump() for s in run(Simulation(other), 120)]
    assert a != c


def test_fleet_drones_get_their_own_interference():
    sim = Simulation.from_file(SCENARIOS / "fleet.toml")
    snapshots = run(sim, 400)
    assert {v.state.drone_id for v in snapshots[-1].drones} == {"alpha", "bravo", "charlie"}
    # at some tick one drone has lost its fix while another still has one
    assert any(len({v.telemetry.fix_valid for v in snap.drones}) == 2 for snap in snapshots[1:])


def test_jammer_can_be_added_and_removed_while_running():
    scenario = single()
    scenario.jammers = []
    sim = Simulation(scenario)
    run(sim, 20)
    state = sim.snapshot().drones[0].state
    sim.add_jammer(JammerConfig(id="drawn", x=state.x + 50, y=state.y, deny_radius_m=400))
    after = run(sim, 5)[-1]
    assert not after.drones[0].telemetry.fix_valid
    assert [j.jammer_id for j in after.jammers] == ["drawn"]
    sim.remove_jammer("drawn")
    later = run(sim, 30)[-1]
    assert later.jammers == []
    assert later.drones[0].telemetry.fix_valid


def test_operator_command_reaches_the_drone():
    sim = Simulation(single())
    run(sim, 5)
    sim.send_command("alpha", "HOLD")
    assert run(sim, 3)[-1].drones[0].state.mode == "HOLD"
