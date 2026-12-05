"""The incident agent's proposal through the whole loop: recorded, accepted, or executed."""

from pathlib import Path

import pytest
from operator_station import AgentAnswer
from runner import Simulation
from sim_core import SafeZoneConfig, load_scenario

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"
ZONES = [
    SafeZoneConfig(id="base", x=200.0, y=300.0),
    SafeZoneConfig(id="rally", x=5000.0, y=3500.0, radius_m=80.0),
]


class HomeAgent:
    """Sends the drone to the first configured safe zone, whatever happened."""

    name = "fake:home"
    synchronous = True

    def __init__(self):
        self.contexts = []

    def analyze(self, ctx):
        self.contexts.append(ctx)
        zone = ctx.safe_zones[0]
        return AgentAnswer(
            summary="go back",
            action="return_to_safe_zone",
            waypoints=[(ctx.hold_x, zone.y), (zone.x, zone.y)],
            safe_zone_id=zone.zone_id,
        )


def fleet(agent, autonomy="propose"):
    scenario = load_scenario(SCENARIOS / "fleet.toml")
    scenario.operator.agent = "stub"
    scenario.operator.agent_autonomy = autonomy
    scenario.safe_zones = list(ZONES)
    sim = Simulation(scenario)
    sim.operator.agent = agent
    return scenario, sim


def run_until_incident(sim, ticks=400):
    for _ in range(ticks):
        snapshot = sim.step()
        if snapshot.incidents:
            return snapshot
    raise AssertionError("no incident opened")


def drone_view(snapshot, drone_id):
    return next(v for v in snapshot.drones if v.state.drone_id == drone_id)


def test_snapshot_carries_the_configured_safe_zones():
    scenario = load_scenario(SCENARIOS / "planning.toml")
    scenario.operator.detect = False
    scenario.safe_zones = []
    assert Simulation(scenario).step().safe_zones == []  # launch positions are not listed
    scenario.safe_zones = list(ZONES)
    sim = Simulation(scenario)
    for snapshot in (sim.snapshot(), sim.step()):
        assert [(z.zone_id, z.x, z.y, z.radius_m) for z in snapshot.safe_zones] == [
            ("base", 200.0, 300.0, 150.0),
            ("rally", 5000.0, 3500.0, 80.0),
        ]


def test_proposal_is_shown_then_accepted_by_the_operator():
    agent = HomeAgent()
    scenario, sim = fleet(agent)
    snapshot = run_until_incident(sim)
    [inc] = snapshot.incidents
    assert inc.status == "awaiting_route" and inc.agent == "fake:home"
    assert inc.threat in ("jamming", "spoofing", "interference")
    assert inc.action == "return_to_safe_zone" and inc.safe_zone_id == "base"
    assert inc.proposed_route == [(inc.hold_x, 300.0), (200.0, 300.0)]
    assert inc.applied_action is None
    # the agent was told the map bounds and where the drone may go back to
    ctx = agent.contexts[0]
    assert (ctx.world_width_m, ctx.world_height_m) == (
        scenario.world.width_m,
        scenario.world.height_m,
    )
    launch = next(d for d in scenario.drones if d.id == inc.drone_id).waypoints[0]
    assert [z.zone_id for z in ctx.safe_zones] == ["base", "rally", f"launch-{inc.drone_id}"]
    assert (ctx.safe_zones[-1].x, ctx.safe_zones[-1].y) == tuple(map(float, launch))
    assert ctx.threat == inc.threat
    # nothing is sent until the operator accepts
    assert drone_view(sim.step(), inc.drone_id).state.mode == "HOLD"

    sim.accept_proposal(inc.incident_id)
    after = sim.snapshot()
    view = drone_view(after, inc.drone_id)
    assert view.waypoints == inc.proposed_route and view.target_index == 0
    done = next(i for i in after.incidents if i.incident_id == inc.incident_id)
    assert done.status == "resolved" and done.applied_action == "return_to_safe_zone"
    assert done.new_route == inc.proposed_route
    assert drone_view(sim.step(), inc.drone_id).state.mode == "MISSION"

    with pytest.raises(ValueError):  # already resolved
        sim.accept_proposal(inc.incident_id)
    with pytest.raises(KeyError):
        sim.accept_proposal("nope")


def test_accept_is_refused_without_a_route_or_for_a_landing_drone():
    class Stay(HomeAgent):
        def analyze(self, ctx):
            return AgentAnswer(summary="stay put", action="hold")

    _, sim = fleet(Stay())
    [inc] = run_until_incident(sim).incidents
    assert inc.action == "hold" and inc.proposed_route is None
    with pytest.raises(ValueError):
        sim.accept_proposal(inc.incident_id)
    assert sim.snapshot().incidents[0].status == "awaiting_route"

    _, sim = fleet(HomeAgent())
    [inc] = run_until_incident(sim).incidents
    sim.send_command(inc.drone_id, "LAND")  # taken at once, before any telemetry says so
    with pytest.raises(ValueError):
        sim.accept_proposal(inc.incident_id)
    assert sim.snapshot().incidents[0].status == "awaiting_route"


def test_execute_mode_sends_the_proposed_route_by_itself():
    _, sim = fleet(HomeAgent(), autonomy="execute")
    snapshot = run_until_incident(sim)
    [inc] = snapshot.incidents
    assert inc.status == "resolved" and inc.applied_action == "return_to_safe_zone"
    assert inc.resolved_ts == inc.opened_ts and inc.new_route == inc.proposed_route
    for _ in range(3):
        later = sim.step()
    view = drone_view(later, inc.drone_id)
    assert view.waypoints == inc.proposed_route and view.state.mode == "MISSION"
    assert sim.poll() is False  # nothing pending; still callable with no argument
