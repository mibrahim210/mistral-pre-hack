"""End-to-end tests of the whole loop with the synthetic source."""

from pathlib import Path

import pytest
from runner import Simulation
from sim_core import DroneConfig, JammerConfig, load_scenario, physics

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def run(sim, ticks=None):
    snapshots = []
    while not sim.finished and (ticks is None or len(snapshots) < ticks):
        snapshots.append(sim.step())
    return snapshots


def single():
    scenario = load_scenario(SCENARIOS / "single_jammer.toml")
    scenario.operator.auto_hold = False  # these tests fly through the jammer
    return scenario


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


# ---- auto-hold, incidents, reroute ------------------------------------------
def test_fleet_anomaly_stops_the_drone_and_opens_a_stub_incident():
    scenario = load_scenario(SCENARIOS / "fleet.toml")
    scenario.operator.agent = "stub"
    sim = Simulation(scenario)
    snapshots = run(sim, 400)
    first = next(i for i, s in enumerate(snapshots) if s.incidents)
    inc = snapshots[first].incidents[0]
    assert inc.status == "awaiting_route" and inc.agent == "stub"
    assert inc.route == [tuple(map(float, p)) for p in sim._drone_configs[inc.drone_id].waypoints]
    assert inc.avoid_radius_m is not None and inc.explanation.startswith("[stub]")
    held = snapshots[first + 1].drones
    view = next(v for v in held if v.state.drone_id == inc.drone_id)
    assert view.state.mode == "HOLD" and view.state.speed_mps == 0.0
    # one open incident for that drone, however long the anomaly lasts
    assert sum(i.drone_id == inc.drone_id for i in snapshots[-1].incidents) == 1

    # a new itinerary resolves it and the drone flies it
    new = [(view.telemetry.x, view.telemetry.y - 800), (view.telemetry.x + 1500, 300.0)]
    sim.set_route(inc.drone_id, new)
    after = sim.snapshot()
    v = next(v for v in after.drones if v.state.drone_id == inc.drone_id)
    assert v.waypoints == new and v.target_index == 0
    assert next(i for i in after.incidents if i.incident_id == inc.incident_id).status == "resolved"
    later = run(sim, 5)[-1]
    assert next(v for v in later.drones if v.state.drone_id == inc.drone_id).state.mode == "MISSION"


def planning():
    scenario = load_scenario(SCENARIOS / "planning.toml")
    scenario.operator.detect = False
    return scenario


def test_planning_drones_wait_for_an_itinerary():
    sim = Simulation(planning())
    snapshots = run(sim, 3)
    assert not sim.finished  # all drones ARRIVED, but the run waits for the operator
    for view in snapshots[-1].drones:
        assert view.state.mode == "ARRIVED" and view.target_index is None
        assert len(view.waypoints) == 1
    sim.set_route("alpha", [(1000.0, 2000.0)])
    flown = run(sim, 100)
    alpha = [next(v for v in s.drones if v.state.drone_id == "alpha") for s in flown]
    assert alpha[0].state.mode == "MISSION" and alpha[0].waypoints == [(1000.0, 2000.0)]
    assert alpha[-1].state.mode == "ARRIVED"
    assert alpha[-1].telemetry.x == pytest.approx(1000.0, abs=20)


def test_set_route_and_dismiss_errors():
    sim = Simulation(planning())
    run(sim, 2)
    with pytest.raises(KeyError):
        sim.set_route("nope", [(0.0, 0.0)])
    with pytest.raises(ValueError):
        sim.set_route("alpha", [])
    sim.send_command("bravo", "LAND")
    with pytest.raises(ValueError):
        sim.set_route("bravo", [(0.0, 0.0)])
    with pytest.raises(KeyError):
        sim.dismiss_incident("nope")


def test_drones_can_be_added_routed_and_removed_on_a_blank_map():
    scenario = load_scenario(SCENARIOS / "blank.toml")
    scenario.operator.detect = False
    sim = Simulation(scenario)
    assert sim.step().drones == []
    sim.add_drone(DroneConfig(id="scout", waypoints=[(400.0, 500.0)]))
    [view] = sim.snapshot().drones  # on the map before any tick
    assert view.state.mode == "ARRIVED" and (view.state.x, view.state.y) == (400.0, 500.0)
    assert view.waypoints == [(400.0, 500.0)]
    sim.set_route("scout", [(1000.0, 500.0)])
    for _ in range(10):
        snap = sim.step()
    [view] = snap.drones
    assert view.state.mode == "MISSION" and 480 < view.state.x < 600
    assert view.telemetry is not None and view.telemetry.fix_valid
    with pytest.raises(ValueError):
        sim.add_drone(DroneConfig(id="scout", waypoints=[(0.0, 0.0)]))
    sim.remove_drone("scout")
    assert sim.step().drones == [] and "scout" not in sim.operator.latest
    with pytest.raises(KeyError):
        sim.remove_drone("scout")
