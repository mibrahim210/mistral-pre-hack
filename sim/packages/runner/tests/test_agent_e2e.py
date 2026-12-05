"""The real local agent (stub) and its planner, end to end on the shipped scenarios."""

import math
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from runner import Simulation
from sim_core import load_scenario

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


@dataclass
class Run:
    """What a full run leaves behind: the last incident states, true tracks, jammer clearance."""

    sim: Simulation
    proposals: dict = field(default_factory=dict)  # incident_id -> incident as proposed
    incidents: dict = field(default_factory=dict)  # incident_id -> last seen
    tracks: dict = field(default_factory=dict)  # drone_id -> [(x, y)] true positions
    reentries: list = field(default_factory=list)  # (ts, drone, jammer, metres past deny edge)
    clearance: dict = field(default_factory=dict)  # (drone, jammer) -> min margin once out
    final: object = None

    def incidents_of(self, drone_id):
        return [i for i in self.incidents.values() if i.drone_id == drone_id]

    def incident(self, drone_id):
        [incident] = self.incidents_of(drone_id)
        return incident

    def view(self, drone_id):
        return next(v for v in self.final.drones if v.state.drone_id == drone_id)

    def final_distance(self, drone_id, x, y):
        state = self.view(drone_id).state
        return math.hypot(state.x - x, state.y - y)

    def destination(self, drone_id):
        return next(d.waypoints[-1] for d in self.sim.scenario.drones if d.id == drone_id)


def run_scenario(name, autonomy="propose"):
    scenario = load_scenario(SCENARIOS / f"{name}.toml")
    scenario.operator.agent = "stub"
    scenario.operator.store = "memory"
    scenario.operator.agent_autonomy = autonomy
    sim = Simulation(scenario)
    run = Run(sim)
    applied_at = {}  # drone_id -> first tick after its proposal was applied
    out = set()  # (drone, jammer) pairs seen outside the deny radius since the apply
    try:
        for _ in range(100_000):
            if sim.finished:
                break
            snapshot = sim.step()
            run.final = snapshot
            for inc in snapshot.incidents:
                run.incidents[inc.incident_id] = inc
                if inc.status == "awaiting_route" and inc.incident_id not in run.proposals:
                    run.proposals[inc.incident_id] = inc
                    if autonomy == "propose":
                        sim.accept_proposal(inc.incident_id)
                if inc.applied_action:
                    applied_at.setdefault(inc.drone_id, snapshot.ts)
            for view in snapshot.drones:
                state = view.state
                run.tracks.setdefault(state.drone_id, []).append((state.x, state.y))
                if state.drone_id not in applied_at or snapshot.ts <= applied_at[state.drone_id]:
                    continue
                for jammer in filter(lambda j: j.active, snapshot.jammers):
                    key = (state.drone_id, jammer.jammer_id)
                    margin = (
                        math.hypot(state.x - jammer.x, state.y - jammer.y) - jammer.deny_radius_m
                    )
                    if margin > 0:
                        out.add(key)
                        run.clearance[key] = min(run.clearance.get(key, margin), margin)
                    elif key in out:
                        run.reentries.append((snapshot.ts, *key, margin))
        else:
            raise AssertionError("scenario never finished")
    finally:
        sim.close()
    return run


def assert_proposal(run, drone_id, threat, action, safe_zone_id=None):
    """The incident, as proposed (when it was ever shown) and as resolved, matches."""
    inc = run.incident(drone_id)
    proposed = run.proposals.get(inc.incident_id, inc)  # "execute" applies it before it shows
    assert proposed.threat == threat
    assert proposed.action == action
    assert proposed.proposed_route
    assert proposed.safe_zone_id == safe_zone_id
    assert inc.new_route
    assert inc.status == "resolved" and inc.applied_action == action


def assert_safe_flight(run, drone_id):
    """Out of every deny radius after the proposal, never back in, and on the map."""
    assert run.reentries == []
    assert any(drone == drone_id for drone, _ in run.clearance), "never got out of a deny radius"
    width, height = run.final.width_m, run.final.height_m
    assert all(0 <= x <= width and 0 <= y <= height for x, y in run.tracks[drone_id])


@pytest.fixture(scope="module")
def single_jammer():
    return run_scenario("single_jammer")


@pytest.fixture(scope="module")
def spoofing():
    return run_scenario("spoofing")


@pytest.fixture(scope="module")
def fleet():
    return run_scenario("fleet")


def test_single_jammer_reroutes_alpha_to_its_destination(single_jammer):
    assert_proposal(single_jammer, "alpha", "jamming", "reroute")
    assert len(single_jammer.incidents_of("alpha")) == 1
    view = single_jammer.view("alpha")
    assert view.state.mode == "ARRIVED"
    assert single_jammer.final_distance("alpha", *single_jammer.destination("alpha")) < 50.0


def test_single_jammer_reroute_stays_out_of_the_deny_radius(single_jammer):
    assert_safe_flight(single_jammer, "alpha")


def test_spoofed_drone_returns_to_the_safe_zone(spoofing):
    assert_proposal(spoofing, "alpha", "spoofing", "return_to_safe_zone", "rally-south")
    assert len(spoofing.incidents_of("alpha")) == 1
    zone = next(z for z in spoofing.final.safe_zones if z.zone_id == "rally-south")
    assert spoofing.final_distance("alpha", zone.x, zone.y) <= zone.radius_m
    assert all(
        0 <= x <= spoofing.final.width_m and 0 <= y <= spoofing.final.height_m
        for x, y in spoofing.tracks["alpha"]
    )


def test_spoofing_leaves_the_other_drone_alone(spoofing):
    assert spoofing.incidents_of("bravo") == []
    assert spoofing.view("bravo").state.mode == "ARRIVED"
    assert spoofing.final_distance("bravo", *spoofing.destination("bravo")) < 50.0


def test_fleet_reroutes_charlie_and_everyone_ends_arrived(fleet):
    assert_proposal(fleet, "charlie", "jamming", "reroute")
    assert len(fleet.incidents_of("charlie")) == 1
    assert fleet.final_distance("charlie", *fleet.destination("charlie")) < 50.0
    assert_safe_flight(fleet, "charlie")
    assert all(v.state.mode == "ARRIVED" for v in fleet.final.drones)


def test_fleet_sends_bravo_back_to_the_safe_zone(fleet):
    inc = fleet.incident("bravo")
    proposed = fleet.proposals[inc.incident_id]
    assert proposed.action == "return_to_safe_zone" and proposed.safe_zone_id == "rally-south"
    assert inc.status == "resolved" and inc.applied_action == "return_to_safe_zone"
    zone = next(z for z in fleet.final.safe_zones if z.zone_id == "rally-south")
    assert fleet.final_distance("bravo", zone.x, zone.y) <= zone.radius_m


def test_execute_autonomy_applies_the_reroute_without_the_operator():
    run = run_scenario("single_jammer", autonomy="execute")
    assert run.proposals == {}  # nothing waited for the operator
    assert_proposal(run, "alpha", "jamming", "reroute")
    assert len(run.incidents_of("alpha")) == 1
    assert run.view("alpha").state.mode == "ARRIVED"
    assert run.final_distance("alpha", *run.destination("alpha")) < 50.0
    assert_safe_flight(run, "alpha")
