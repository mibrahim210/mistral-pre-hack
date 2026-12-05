from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from operator_station.agent import AgentAnswer, IncidentContext
from sim_core import (
    JammerConfig,
    SafeZoneConfig,
    Scenario,
    SpooferConfig,
    WorldSnapshot,
    load_scenario,
)
from webui.app import create_app
from webui.fake import FakeSimulation

FLEET = Path(__file__).resolve().parents[3] / "scenarios" / "fleet.toml"


def scenario() -> Scenario:
    return load_scenario(FLEET)


@pytest.fixture
def client():
    app = create_app(lambda: FakeSimulation(scenario()), speed=5.0, autoplay=False)
    with TestClient(app) as c:
        yield c


def snap(c) -> dict:
    return c.get("/api/snapshot").json()


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "<canvas" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_snapshot_validates(client):
    body = snap(client)
    ws = WorldSnapshot.model_validate(body["data"])
    assert len(ws.drones) == 3 and len(ws.jammers) == 2
    assert body["status"]["name"] == "fleet"
    assert body["status"]["playing"] is False


def test_pause_and_step(client):
    t0 = snap(client)["data"]["ts"]
    assert client.post("/api/control", json={"action": "step"}).status_code == 200
    assert snap(client)["data"]["ts"] == t0 + 1.0
    client.post("/api/control", json={"action": "pause"})
    assert snap(client)["data"]["ts"] == t0 + 1.0


def test_reset_and_speed_clamp(client):
    for _ in range(3):
        client.post("/api/control", json={"action": "step"})
    assert snap(client)["data"]["ts"] == 3.0
    client.post("/api/control", json={"action": "reset"})
    assert snap(client)["data"]["ts"] == 0.0
    assert client.post("/api/control", json={"speed": 1000}).json()["speed"] == 50
    assert client.post("/api/control", json={"speed": 0.01}).json()["speed"] == 0.25
    assert client.post("/api/control", json={"action": "play"}).json()["playing"] is True


def test_invalid_control(client):
    assert client.post("/api/control", json={"action": "explode"}).status_code == 422


def test_drone_command(client):
    r = client.post("/api/drones/alpha/command", json={"action": "HOLD"})
    assert r.status_code == 200
    client.post("/api/control", json={"action": "step"})
    modes = {d["state"]["drone_id"]: d["state"]["mode"] for d in snap(client)["data"]["drones"]}
    assert modes["alpha"] == "HOLD" and modes["bravo"] == "MISSION"
    assert client.post("/api/drones/nope/command", json={"action": "HOLD"}).status_code == 404
    assert client.post("/api/drones/alpha/command", json={"action": "DANCE"}).status_code == 422


def test_jammer_lifecycle(client):
    cfg = {"id": "jam-new", "x": 100, "y": 100, "deny_radius_m": 200}
    assert client.post("/api/jammers", json=cfg).status_code == 201
    ids = [j["jammer_id"] for j in snap(client)["data"]["jammers"]]
    assert "jam-new" in ids
    assert client.post("/api/jammers", json=cfg).status_code == 409
    assert client.post("/api/jammers", json={"id": "bad", "x": 0, "y": 0}).status_code == 422
    assert client.delete("/api/jammers/jam-new").status_code == 200
    ids = [j["jammer_id"] for j in snap(client)["data"]["jammers"]]
    assert "jam-new" not in ids
    assert client.delete("/api/jammers/jam-new").status_code == 404


def test_websocket_snapshot(client):
    with client.websocket_connect("/ws") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "snapshot"
        WorldSnapshot.model_validate(msg["data"])
        assert "playing" in msg["status"]
        client.post("/api/control", json={"action": "step"})
        assert ws.receive_json()["data"]["ts"] == 1.0


def test_background_loop_advances():
    app = create_app(lambda: FakeSimulation(scenario()), speed=50.0, autoplay=True)
    with TestClient(app) as c, c.websocket_connect("/ws") as ws:
        first = ws.receive_json()["data"]["ts"]
        for _ in range(3):
            last = ws.receive_json()["data"]["ts"]
        assert last > first


# ---- FakeSimulation itself ------------------------------------------------
def test_fake_moves_along_waypoints():
    sim = FakeSimulation(scenario())
    s0 = sim.step()
    s1 = sim.step()
    a0 = next(d for d in s0.drones if d.state.drone_id == "alpha").state
    a1 = next(d for d in s1.drones if d.state.drone_id == "alpha").state
    assert (a0.x, a0.y) == (300, 2000)
    assert a1.x == pytest.approx(315) and a1.y == pytest.approx(2000)
    assert a1.heading_rad == pytest.approx(0)


def test_fake_jammer_degrades_and_drifts():
    sc = scenario()
    sc.drones = sc.drones[:1]
    sc.jammers = []
    sc.operator.auto_hold = False  # fly into the jammer to see the drift
    sim = FakeSimulation(sc)
    sim.step()
    clean = sim.step().drones[0].telemetry
    assert clean.fix_valid and clean.avg_cn0 > 37
    # jammer right on the drone's route
    sim.add_jammer(JammerConfig(id="j", x=1000, y=2000, deny_radius_m=300))
    errs = []
    saw_nofix = False
    for _ in range(60):
        v = sim.step().drones[0]
        if not v.telemetry.fix_valid:
            saw_nofix = True
            errs.append(
                ((v.telemetry.x - v.state.x) ** 2 + (v.telemetry.y - v.state.y) ** 2) ** 0.5
            )
    assert saw_nofix
    assert errs[-1] > errs[0]  # drift grows without a fix
    sim.remove_jammer("j")
    with pytest.raises(KeyError):
        sim.remove_jammer("j")
    with pytest.raises(ValueError):
        sim.add_jammer(JammerConfig(id="j2", x=0, y=0, deny_radius_m=1))
        sim.add_jammer(JammerConfig(id="j2", x=0, y=0, deny_radius_m=1))


def test_fake_commands_and_finish():
    sim = FakeSimulation(scenario())
    sim.step()
    sim.send_command("alpha", "LAND")
    for _ in range(10):
        sim.step()
    modes = {d.state.drone_id: d.state.mode for d in sim.snapshot().drones}
    assert modes["alpha"] == "LANDED"
    with pytest.raises(KeyError):
        sim.send_command("zzz", "HOLD")
    assert not sim.finished


# ---- spoofers, forecasts, anomalies, alerts -------------------------------
def spoof_scenario() -> Scenario:
    sc = scenario()
    sc.drones = sc.drones[:1]  # alpha flies east along y=2000 at 15 m/s
    sc.spoofers = [SpooferConfig(id="sp", x=600, y=2000, radius_m=400, offset_y_m=300, drift_mps=6)]
    return sc


def test_spoofer_lifecycle(client):
    cfg = {"id": "sp-new", "x": 100, "y": 100, "radius_m": 250}
    assert client.post("/api/spoofers", json=cfg).status_code == 201
    got = snap(client)["data"]["spoofers"]
    assert [s["spoofer_id"] for s in got] == ["sp-new"] and got[0]["radius_m"] == 250
    assert client.post("/api/spoofers", json=cfg).status_code == 409
    assert client.post("/api/spoofers", json={"id": "bad"}).status_code == 422
    assert client.delete("/api/spoofers/sp-new").status_code == 200
    assert snap(client)["data"]["spoofers"] == []
    assert client.delete("/api/spoofers/sp-new").status_code == 404


def test_fake_spoofing_forecasts_anomalies_alerts():
    sim = FakeSimulation(spoof_scenario())
    last = None
    for _ in range(40):
        last = WorldSnapshot.model_validate(sim.step().model_dump(mode="json"))
    assert last.store == "memory"
    assert [s.spoofer_id for s in last.spoofers] == ["sp"]
    v = last.drones[0]
    t = v.telemetry
    # captured: the position walks away while the fix stays valid and the signal looks too clean
    assert v.interference.spoof is not None and v.interference.spoof.spoofer_id == "sp"
    assert t.fix_valid and t.cn0_std < 1.0 and t.avg_cn0 > 41
    assert ((t.x - v.state.x) ** 2 + (t.y - v.state.y) ** 2) ** 0.5 > 50
    assert {f.signal for f in v.forecasts} == {"avg_cn0", "cn0_std", "sat_count"}
    f = v.forecasts[0]
    assert len(f.median) == len(f.lo) == len(f.hi) > 5 and f.start_ts > f.issued_ts
    assert [a.kind for a in v.anomalies] == ["spoofing_suspected"]
    assert any(a.kind == "spoofing_suspected" and a.drone_id == "alpha" for a in last.alerts)


def test_fake_jamming_raises_alerts():
    sc = scenario()
    sc.drones = sc.drones[:1]
    sc.jammers = [JammerConfig(id="j", x=1000, y=2000, deny_radius_m=300)]
    sc.operator.auto_hold = False  # fly on through the jammer to see every kind of alert
    sim = FakeSimulation(sc)
    kinds = set()
    for _ in range(70):
        s = sim.step()
        kinds |= {a.kind for a in s.drones[0].anomalies}
    assert "signal_loss" in kinds and "jamming_suspected" in kinds
    assert {a.kind for a in s.alerts} >= {"signal_loss", "jamming_suspected"}
    assert not FakeSimulation(scenario()).step().alerts


def test_page_has_new_elements(client):
    html = client.get("/").text
    for needle in (
        'id="alert-log"',
        'id="chart"',
        'id="store"',
        'id="chart-signal"',
        "Spoofer zone",
        'id="btn-add-spoofer"',
        'id="btn-add-jammer"',
        'id="add-radius"',
    ):
        assert needle in html
    js = client.get("/static/app.js").text
    assert "Waiting for a forecast" in js and "Jamming suspected" in js
    assert '"/api/spoofers"' in js and '"/api/jammers"' in js


# ---- routes and incidents ---------------------------------------------------
def jammed_scenario() -> Scenario:
    sc = scenario()
    sc.drones = sc.drones[:1]  # alpha flies east along y=2000
    sc.jammers = [JammerConfig(id="j", x=1000, y=2000, deny_radius_m=300)]
    return sc


def incident_client(autoplay=False):
    return TestClient(create_app(lambda: FakeSimulation(jammed_scenario()), autoplay=autoplay))


def step(c, n=1):
    for _ in range(n):
        c.post("/api/control", json={"action": "step"})


def test_route_endpoint(client):
    r = client.post("/api/drones/alpha/route", json={"waypoints": [[400, 2100], [900, 2500]]})
    assert r.status_code == 200
    assert r.json() == {"drone_id": "alpha", "waypoints": [[400, 2100], [900, 2500]]}
    alpha = next(d for d in snap(client)["data"]["drones"] if d["state"]["drone_id"] == "alpha")
    assert alpha["waypoints"] == [[400, 2100], [900, 2500]] and alpha["target_index"] == 0
    step(client)
    alpha = next(d for d in snap(client)["data"]["drones"] if d["state"]["drone_id"] == "alpha")
    assert alpha["state"]["mode"] == "MISSION" and alpha["state"]["y"] > 2000
    assert client.post("/api/drones/nope/route", json={"waypoints": [[0, 0]]}).status_code == 404
    assert client.post("/api/drones/alpha/route", json={"waypoints": []}).status_code == 422
    assert client.post("/api/drones/alpha/route", json={}).status_code == 422
    client.post("/api/drones/bravo/command", json={"action": "LAND"})
    r = client.post("/api/drones/bravo/route", json={"waypoints": [[0, 0]]})
    assert r.status_code == 409
    # REROUTE is not a plain command
    assert client.post("/api/drones/alpha/command", json={"action": "REROUTE"}).status_code == 422


def test_fake_incident_lifecycle_and_route_resolves_it():
    with incident_client() as c:
        incidents = []
        for _ in range(30):
            step(c)
            incidents = snap(c)["data"]["incidents"]
            if incidents:
                break
        [inc] = incidents
        assert inc["status"] == "analyzing" and inc["drone_id"] == "alpha"
        assert inc["route"] == [[300, 2000], [5700, 2000]] and inc["target_index"] == 1
        step(c)
        alpha = snap(c)["data"]["drones"][0]
        assert alpha["state"]["mode"] == "HOLD"
        step(c, 3)
        [inc] = snap(c)["data"]["incidents"]
        assert inc["status"] == "awaiting_route" and inc["agent"] == "stub"
        assert inc["explanation"] and inc["request"] and inc["avoid_radius_m"] > 0
        new = [[inc["hold_x"], 2800], [5700, 2800]]
        assert c.post("/api/drones/alpha/route", json={"waypoints": new}).status_code == 200
        [inc] = snap(c)["data"]["incidents"]
        assert inc["status"] == "resolved" and inc["new_route"] == new
        assert inc["resolved_ts"] is not None
        r = c.post(f"/api/incidents/{inc['incident_id']}/dismiss", json={"resume": True})
        assert r.status_code == 409


def test_dismiss_endpoint():
    with incident_client() as c:
        for _ in range(30):
            step(c)
            if snap(c)["data"]["incidents"]:
                break
        inc_id = snap(c)["data"]["incidents"][0]["incident_id"]
        assert c.post("/api/incidents/nope/dismiss", json={}).status_code == 404
        r = c.post(f"/api/incidents/{inc_id}/dismiss")  # no body: resume defaults to true
        assert r.status_code == 200 and r.json() == {"incident_id": inc_id, "status": "dismissed"}
        [inc] = snap(c)["data"]["incidents"]
        assert inc["status"] == "dismissed"
        step(c)
        assert snap(c)["data"]["drones"][0]["state"]["mode"] == "MISSION"
        assert c.post(f"/api/incidents/{inc_id}/dismiss").status_code == 409


def test_dismiss_without_resume_keeps_the_hold():
    sim = FakeSimulation(jammed_scenario())
    while not sim.snapshot().incidents:
        sim.step()
    inc = sim.snapshot().incidents[0]
    sim.dismiss_incident(inc.incident_id, resume=False)
    assert sim.step().drones[0].state.mode == "HOLD"
    with pytest.raises(ValueError):
        sim.dismiss_incident(inc.incident_id)
    with pytest.raises(KeyError):
        sim.dismiss_incident("nope")


def test_fake_planning_scenario_waits_for_routes():
    sim = FakeSimulation(load_scenario(FLEET.parent / "planning.toml"))
    for _ in range(3):
        s = sim.step()
    assert not sim.finished
    assert {d.state.mode for d in s.drones} == {"ARRIVED"}
    sim.set_route("alpha", [(600.0, 2000.0)])
    for _ in range(30):
        s = sim.step()
    alpha = next(d for d in s.drones if d.state.drone_id == "alpha")
    assert alpha.state.mode == "ARRIVED" and alpha.state.x == pytest.approx(600)
    assert alpha.waypoints == [(600.0, 2000.0)]
    with pytest.raises(ValueError):
        sim.set_route("alpha", [])
    with pytest.raises(KeyError):
        sim.set_route("zzz", [(0.0, 0.0)])


BLANK = FLEET.parent / "blank.toml"


def blank_client(autoplay=None):
    return TestClient(create_app(lambda: FakeSimulation(load_scenario(BLANK)), autoplay=autoplay))


def test_blank_scenario_starts_paused_and_drones_are_placed_then_routed():
    with blank_client() as c:
        body = snap(c)
        assert body["data"]["drones"] == [] and body["status"]["playing"] is False
        r = c.post("/api/drones", json={"x": 400, "y": 500})
        assert r.status_code == 201 and r.json() == {"drone_id": "alpha"}
        assert c.post("/api/drones", json={"x": 400, "y": 900, "speed_mps": 20}).json() == {
            "drone_id": "bravo"
        }
        ts = snap(c)["data"]["ts"]
        drones = {d["state"]["drone_id"]: d for d in snap(c)["data"]["drones"]}
        assert list(drones) == ["alpha", "bravo"] and snap(c)["data"]["ts"] == ts  # still paused
        a = drones["alpha"]
        assert a["state"]["mode"] == "ARRIVED" and a["waypoints"] == [[400.0, 500.0]]
        assert (a["state"]["x"], a["state"]["y"]) == (400.0, 500.0)
        assert (
            c.post("/api/drones/alpha/route", json={"waypoints": [[900, 500]]}).status_code == 200
        )
        step(c, 5)
        a = next(d for d in snap(c)["data"]["drones"] if d["state"]["drone_id"] == "alpha")
        assert a["state"]["mode"] == "MISSION" and a["state"]["x"] > 420


def test_add_drone_errors_and_remove():
    with blank_client() as c:
        assert c.post("/api/drones", json={"x": -5, "y": 10}).status_code == 422
        assert c.post("/api/drones", json={"x": 10, "y": 99999}).status_code == 422
        assert c.post("/api/drones", json={"x": 10, "y": 10, "speed_mps": 0}).status_code == 422
        assert c.post("/api/drones", json={"x": 10, "y": 10, "id": "scout"}).status_code == 201
        assert c.post("/api/drones", json={"x": 20, "y": 10, "id": "scout"}).status_code == 409
        assert c.delete("/api/drones/scout").status_code == 200
        assert snap(c)["data"]["drones"] == []
        assert c.delete("/api/drones/scout").status_code == 404
        # reset goes back to the blank, paused map
        c.post("/api/drones", json={"x": 10, "y": 10})
        c.post("/api/control", json={"action": "play"})
        status = c.post("/api/control", json={"action": "reset"}).json()
        assert status["playing"] is False and snap(c)["data"]["drones"] == []


def test_planned_scenario_still_plays_at_once_in_auto_mode():
    with TestClient(create_app(lambda: FakeSimulation(scenario()), autoplay=None)) as c:
        assert snap(c)["status"]["playing"] is True


# ---- agent proposals: accept, safe zones, autonomy ---------------------------
DETOUR = [(900.0, 2800.0), (5700.0, 2000.0)]


class FixedAgent:
    """Answers every incident the same way and remembers what it was asked."""

    name = "fixed"
    synchronous = True

    def __init__(self, **answer) -> None:
        self.answer = AgentAnswer(summary="s", explanation="e", request="r", **answer)
        self.seen: list[IncidentContext] = []

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        self.seen.append(ctx)
        return self.answer


def fake_with(agent: FixedAgent, sc: Scenario | None = None) -> FakeSimulation:
    sim = FakeSimulation(sc or jammed_scenario())
    sim._agent = agent
    return sim


def run_until_answered(sim: FakeSimulation, limit: int = 60):
    """Step until the agent has answered the first incident; returns the stored incident."""
    for _ in range(limit):
        sim.step()
        inc = next(iter(sim._incidents.values()), None)
        if inc is not None and inc.status != "analyzing":
            return inc
    raise AssertionError("no incident was answered")


def test_snapshot_lists_configured_safe_zones():
    sc = scenario()
    sc.safe_zones = []
    assert FakeSimulation(sc).step().safe_zones == []
    sc.safe_zones = [
        SafeZoneConfig(id="base", x=200, y=300),
        SafeZoneConfig(id="rally", x=4000, y=3500, radius_m=80),
    ]
    with TestClient(create_app(lambda: FakeSimulation(sc), autoplay=False)) as c:
        want = [
            {"zone_id": "base", "x": 200, "y": 300, "radius_m": 150},
            {"zone_id": "rally", "x": 4000, "y": 3500, "radius_m": 80},
        ]
        assert snap(c)["data"]["safe_zones"] == want
        c.post("/api/jammers", json={"id": "jn", "x": 1, "y": 1, "deny_radius_m": 5})
        assert snap(c)["data"]["safe_zones"] == want  # also after a refresh between ticks


def test_fake_gives_the_agent_threat_bounds_and_safe_zones():
    sc = jammed_scenario()
    sc.safe_zones = [SafeZoneConfig(id="base", x=200, y=300, radius_m=90)]
    agent = FixedAgent()
    sim = fake_with(agent, sc)
    inc = run_until_answered(sim)
    [ctx] = agent.seen
    assert ctx.threat == "jamming" and inc.threat == "jamming"
    assert (ctx.world_width_m, ctx.world_height_m) == (sc.world.width_m, sc.world.height_m)
    zones = {z.zone_id: (z.x, z.y, z.radius_m) for z in ctx.safe_zones}
    assert zones == {"base": (200, 300, 90), "launch-alpha": (300, 2000, 150)}
    assert inc.agent == "fixed" and (inc.summary, inc.explanation, inc.request) == ("s", "e", "r")
    # the launch position is not a configured zone: it is not drawn on the map
    assert [z.zone_id for z in sim.snapshot().safe_zones] == ["base"]


def test_fake_threat_is_set_when_the_incident_opens():
    sim = FakeSimulation(spoof_scenario())
    while not sim._incidents:
        sim.step()
    [inc] = sim.snapshot().incidents
    assert inc.status == "analyzing" and inc.threat == "spoofing" and inc.action is None


def test_fake_records_the_agent_proposal():
    agent = FixedAgent(
        action="return_to_safe_zone",
        waypoints=[(300, 2000)],
        safe_zone_id="launch-alpha",
        avoid_x=1000,
        avoid_y=2000,
        avoid_radius_m=300,
    )
    inc = run_until_answered(fake_with(agent))
    assert inc.status == "awaiting_route" and inc.action == "return_to_safe_zone"
    assert inc.proposed_route == [(300.0, 2000.0)] and inc.safe_zone_id == "launch-alpha"
    assert (inc.avoid_x, inc.avoid_y, inc.avoid_radius_m) == (1000, 2000, 300)
    assert inc.applied_action is None and inc.new_route is None
    WorldSnapshot.model_validate(fake_with(agent).step().model_dump(mode="json"))


@pytest.mark.parametrize("waypoints", [None, []])
def test_fake_route_action_without_waypoints_is_a_hold(waypoints):
    agent = FixedAgent(action="reroute", waypoints=waypoints, safe_zone_id="base")
    sim = fake_with(agent)
    inc = run_until_answered(sim)
    assert inc.status == "awaiting_route" and inc.action == "hold"
    assert inc.proposed_route is None and inc.safe_zone_id is None
    with pytest.raises(ValueError):
        sim.accept_proposal(inc.incident_id)


def test_fake_accept_reroutes_the_drone_and_resolves_the_incident():
    sim = fake_with(FixedAgent(action="reroute", waypoints=DETOUR))
    inc = run_until_answered(sim)
    assert sim.snapshot().drones[0].state.mode == "HOLD"
    with pytest.raises(KeyError):
        sim.accept_proposal("nope")
    sim.accept_proposal(inc.incident_id)
    [got] = sim.snapshot().incidents
    assert got.status == "resolved" and got.applied_action == "reroute"
    assert got.new_route == DETOUR and got.resolved_ts is not None
    view = sim.snapshot().drones[0]
    assert view.waypoints == DETOUR and view.target_index == 0
    y0 = view.state.y
    view = sim.step().drones[0]
    assert view.state.mode == "MISSION" and view.state.y > y0
    with pytest.raises(ValueError):  # already resolved
        sim.accept_proposal(inc.incident_id)


def test_fake_accept_needs_an_answered_incident_with_a_route():
    sim = fake_with(FixedAgent(action="hold"))
    while not sim._incidents:
        sim.step()
    [inc] = sim._incidents.values()
    assert inc.status == "analyzing"
    with pytest.raises(ValueError):
        sim.accept_proposal(inc.incident_id)
    inc = run_until_answered(sim)
    assert inc.status == "awaiting_route" and inc.action == "hold"
    with pytest.raises(ValueError):
        sim.accept_proposal(inc.incident_id)
    assert inc.status == "awaiting_route" and inc.applied_action is None
    assert sim.step().drones[0].state.mode == "HOLD"


def test_fake_manual_route_leaves_applied_action_unset():
    sim = fake_with(FixedAgent(action="reroute", waypoints=DETOUR))
    inc = run_until_answered(sim)
    sim.set_route("alpha", [(900.0, 1200.0), (5700.0, 2000.0)])
    assert inc.status == "resolved" and inc.applied_action is None
    assert inc.new_route == [(900.0, 1200.0), (5700.0, 2000.0)]
    assert inc.action == "reroute" and inc.proposed_route == DETOUR  # the proposal is kept


def test_fake_execute_mode_applies_a_route_proposal_at_once():
    sc = jammed_scenario()
    sc.operator.agent_autonomy = "execute"
    sim = fake_with(FixedAgent(action="return_to_safe_zone", waypoints=[(300, 2000)]), sc)
    inc = run_until_answered(sim)
    assert inc.status == "resolved" and inc.applied_action == "return_to_safe_zone"
    assert inc.new_route == [(300.0, 2000.0)]
    view = sim.snapshot().drones[0]
    assert view.state.mode == "MISSION" and view.waypoints == [(300.0, 2000.0)]


def test_fake_execute_mode_leaves_a_hold_to_the_operator():
    sc = jammed_scenario()
    sc.operator.agent_autonomy = "execute"
    sim = fake_with(FixedAgent(action="hold"), sc)
    inc = run_until_answered(sim)
    assert inc.status == "awaiting_route" and inc.applied_action is None
    assert sim.step().drones[0].state.mode == "HOLD"


def test_accept_endpoint():
    with incident_client() as c:
        sim = c.app.state.runtime.sim
        for _ in range(30):
            step(c)
            if snap(c)["data"]["incidents"]:
                break
        inc_id = snap(c)["data"]["incidents"][0]["incident_id"]
        assert c.post("/api/incidents/nope/accept").status_code == 404
        assert c.post(f"/api/incidents/{inc_id}/accept").status_code == 409  # still analyzing
        step(c, 4)
        stored = sim._incidents[inc_id]
        assert stored.status == "awaiting_route"
        # whatever the stub chose, make it a hold: nothing to accept
        stored.action, stored.proposed_route = "hold", None
        r = c.post(f"/api/incidents/{inc_id}/accept")
        assert r.status_code == 409 and "no proposed route" in r.json()["detail"]
        stored.action, stored.proposed_route = "reroute", list(DETOUR)
        r = c.post(f"/api/incidents/{inc_id}/accept")
        assert r.status_code == 200
        assert r.json() == {
            "incident_id": inc_id,
            "status": "resolved",
            "action": "reroute",
            "waypoints": [[900.0, 2800.0], [5700.0, 2000.0]],
        }
        body = snap(c)["data"]  # refreshed without a step
        [inc] = body["incidents"]
        assert inc["status"] == "resolved" and inc["applied_action"] == "reroute"
        assert inc["new_route"] == [[900.0, 2800.0], [5700.0, 2000.0]]
        assert body["drones"][0]["waypoints"] == [[900.0, 2800.0], [5700.0, 2000.0]]
        assert c.post(f"/api/incidents/{inc_id}/accept").status_code == 409  # already resolved
        step(c)
        assert snap(c)["data"]["drones"][0]["state"]["mode"] == "MISSION"


def test_accept_is_broadcast():
    with incident_client() as c:
        sim = c.app.state.runtime.sim
        step(c, 40)
        [stored] = sim._incidents.values()
        if stored.status != "awaiting_route":  # the stub may already act on its own
            pytest.skip("incident not waiting")
        stored.action, stored.proposed_route = "return_to_safe_zone", [(300.0, 2000.0)]
        with c.websocket_connect("/ws") as ws:
            ws.receive_json()
            r = c.post(f"/api/incidents/{stored.incident_id}/accept")
            assert r.json()["action"] == "return_to_safe_zone"
            assert r.json()["waypoints"] == [[300.0, 2000.0]]
            [inc] = ws.receive_json()["data"]["incidents"]
            assert inc["status"] == "resolved" and inc["applied_action"] == "return_to_safe_zone"
