"""The incident agents. The Mistral HTTP layer is mocked: no test reaches the network."""

import json
import math

import httpx
import pytest
from operator_station import (
    AgentError,
    IncidentContext,
    MistralAgent,
    OperatorStation,
    StubAgent,
    incident_message,
    make_agent,
    settle_answer,
    summarize_telemetry,
)
from operator_station.agent import SYSTEM, AgentAnswer
from operator_station.planner import route_is_clear
from sim_core import Anomaly, InProcessBus, OperatorConfig, SafeZoneInfo, Telemetry

ANOMALY = Anomaly(ts=40.0, drone_id="a", signal="avg_cn0", kind="jamming_suspected", score=4.0,
                  observed=22.0, predicted=39.5, lo=38.0, hi=41.0, message="low")  # fmt: skip
SPOOF = ANOMALY.model_copy(update={"kind": "spoofing_suspected", "signal": "cn0_std"})
BASE = SafeZoneInfo(zone_id="base", x=100.0, y=900.0)
LAUNCH = SafeZoneInfo(zone_id="launch-a", x=0.0, y=0.0)


def ctx(**kw):
    rows = [
        Telemetry(ts=float(t), drone_id="a", x=10.0 * t, y=0, fix_valid=t < 30,
                  mode="MISSION", avg_cn0=39.5 if t < 25 else 22.0, sat_count=22 if t < 25 else 4)
        for t in range(41)
    ]  # fmt: skip
    base = IncidentContext(
        drone_id="a",
        ts=40.0,
        route=[(0.0, 0.0), (1000.0, 0.0)],
        target_index=1,
        hold_x=400.0,
        hold_y=0.0,
        anomalies=[ANOMALY],
        telemetry=summarize_telemetry(rows),
    )
    return base.model_copy(update=kw)


def world(**kw):
    """The same incident as the station hands it over: threat, map bounds and safe zones."""
    full = {"threat": "jamming", "world_width_m": 6000.0, "world_height_m": 4000.0,
            "safe_zones": [BASE, LAUNCH]}  # fmt: skip
    return ctx(**(full | kw))


def reply(**kw):
    """A model answer as JSON text; the zone is the one the stub estimates for ``ctx()``."""
    base = {"summary": "s", "explanation": "e", "request": "r",
            "avoid_x": 550, "avoid_y": 0, "avoid_radius_m": 250}  # fmt: skip
    return json.dumps(base | kw)


def mistral(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return MistralAgent("sk-test", model="mistral-large-latest", client=client, **kw)


def chat_reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_summary_finds_where_degradation_started():
    summary = ctx().telemetry
    assert summary["rows"] == 41 and summary["window"] == [0.0, 40.0]
    assert summary["baseline"]["avg_cn0"] == 39.5 and summary["baseline"]["fix_rate"] == 1.0
    assert summary["recent"]["avg_cn0"] == 22.0 and summary["recent"]["fix_rate"] == 0.0
    assert summary["degradation_start"] == {"ts": 25.0, "x": 250.0, "y": 0.0}
    assert 1 < len(summary["trend"]) <= 12
    assert summarize_telemetry([]) == {"rows": 0}


def test_briefing_says_what_where_and_what_the_options_are():
    text = incident_message(world())
    briefing, evidence = text.split("\n\nEvidence: ")
    assert briefing.startswith("Drone a is caught in jamming.")
    assert "holding at reported position (400, 0) at t=40 s" in briefing
    assert "old trajectory was: wp0 (0, 0) -> wp1 (1000, 0); it was heading to waypoint 1" in (
        briefing
    )
    assert "Safe zones: base (100, 900), launch-a (0, 0)." in briefing
    assert briefing.endswith("Map: x 0..6000, y 0..4000.")
    evidence = json.loads(evidence)
    assert evidence["anomalies"][0]["kind"] == "jamming_suspected"
    assert evidence["telemetry"]["degradation_start"]["x"] == 250.0
    # an old caller knows less; the briefing says so instead of inventing it
    bare = incident_message(ctx(route=[], target_index=None, threat="spoofing"))
    assert "caught in spoofing" in bare and "old trajectory is unknown" in bare
    assert "No safe zone is known." in bare and "Map bounds are unknown." in bare


def test_mistral_success_sends_briefing_in_json_mode():
    seen = {}
    route = [[250, 0], [250, 400], [1000, 400], [1000, 0]]

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return chat_reply(reply(summary="Jamming on leg 0-1", request="Detour north.",
                                avoid_radius_m=260, action="reroute", waypoints=route))  # fmt: skip

    agent = mistral(handler)
    answer = agent.analyze(world())
    assert agent.name == "mistral:mistral-large-latest" and not agent.synchronous
    assert answer.summary == "Jamming on leg 0-1" and answer.avoid_radius_m == 260
    # a sound route is kept as the model gave it
    assert answer.action == "reroute" and answer.request == "Detour north."
    assert answer.waypoints == [(250, 0), (250, 400), (1000, 400), (1000, 0)]
    assert answer.safe_zone_id is None
    assert seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert body["model"] == "mistral-large-latest"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": SYSTEM}
    assert body["messages"][1]["content"] == incident_message(world())
    for key in ('"action"', '"waypoints"', '"safe_zone_id"', "return_to_safe_zone", '"hold"'):
        assert key in SYSTEM


def test_mistral_partial_zone_and_chunked_content():
    text = reply(avoid_y=None, avoid_radius_m=5, action="hold", waypoints=[[1, 2]],
                 safe_zone_id="base")  # fmt: skip
    content = [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": text}]
    answer = mistral(lambda _r: chat_reply(content)).analyze(world())
    assert answer.summary == "s"
    assert (answer.avoid_x, answer.avoid_y, answer.avoid_radius_m) == (None, None, None)
    # hold never carries a route
    assert (answer.action, answer.waypoints, answer.safe_zone_id) == ("hold", None, None)


def test_model_route_through_the_zone_is_replaced_by_the_planner():
    straight = reply(action="reroute", waypoints=[[400, 0], [1000, 0]], request="Carry on.")
    answer = mistral(lambda _r: chat_reply(straight)).analyze(world())
    assert answer.action == "reroute" and answer.waypoints[-1] == (1000.0, 0.0)
    assert len(answer.waypoints) > 1
    assert route_is_clear((400.0, 0.0), answer.waypoints, (550.0, 0.0, 250.0),
                          width=6000.0, height=4000.0)  # fmt: skip
    assert answer.request.startswith("Carry on.") and "station's planner" in answer.request
    assert "crossed the avoid zone" in answer.request


@pytest.mark.parametrize(
    ("waypoints", "why"),
    [
        (None, "missing or unreadable"),
        ("north then east", "missing or unreadable"),
        ([[250, 0, 3], [1000, 0]], "missing or unreadable"),
        ([[250, 0], [250, float("nan")], [1000, 0]], "missing or unreadable"),
        ([[250, 0], [250, -400], [1000, -400], [1000, 0]], "left the map"),
        ([[250, 0], [250, 400], [1000, 400]], "did not end at the mission's destination"),
        ([[250, 0]] * 13 + [[250, 400], [1000, 400], [1000, 0]], "more than 12 waypoints"),
    ],
)
def test_unusable_model_routes_are_repaired(waypoints, why):
    text = reply(action="reroute", waypoints=waypoints)
    answer = mistral(lambda _r: chat_reply(text)).analyze(world())
    assert answer.action == "reroute" and answer.waypoints[-1] == (1000.0, 0.0)
    assert why in answer.request
    assert route_is_clear((400.0, 0.0), answer.waypoints, (550.0, 0.0, 250.0),
                          width=6000.0, height=4000.0)  # fmt: skip


def test_model_return_must_name_a_known_zone_and_end_in_it():
    good = reply(action="return_to_safe_zone", waypoints=[[200, 0], [100, 900]],
                 safe_zone_id="base")  # fmt: skip
    answer = mistral(lambda _r: chat_reply(good)).analyze(world())
    assert answer.action == "return_to_safe_zone" and answer.safe_zone_id == "base"
    assert answer.waypoints == [(200, 0), (100, 900)] and answer.request == "r"

    for bad in ({"safe_zone_id": "nowhere"}, {"waypoints": [[200, 0], [100, 500]]}):
        text = reply(**({"action": "return_to_safe_zone", "waypoints": [[200, 0], [100, 900]],
                         "safe_zone_id": "base"} | bad))  # fmt: skip
        answer = mistral(lambda _r, text=text: chat_reply(text)).analyze(world())
        # the planner's closest safe zone: the launch point, straight back out of the zone
        assert answer.action == "return_to_safe_zone" and answer.safe_zone_id == "launch-a"
        assert answer.waypoints == [(0.0, 0.0)] and "station's planner" in answer.request


def test_repair_falls_back_to_the_other_action_then_to_hold():
    # the destination is inside the model's zone: no detour, so back to a safe zone
    text = reply(avoid_x=900, avoid_radius_m=600, action="reroute", waypoints=[[1000, 0]])
    answer = mistral(lambda _r: chat_reply(text)).analyze(world(safe_zones=[BASE]))
    assert answer.action == "return_to_safe_zone" and answer.safe_zone_id == "base"
    assert answer.waypoints[-1] == (100.0, 900.0)
    assert answer.request.startswith("The model proposed a new trajectory to the destination")
    assert "safe zone base" in answer.request
    # no safe zone known either (an old caller): hold, without a route
    answer = mistral(lambda _r: chat_reply(text)).analyze(ctx())
    assert (answer.action, answer.waypoints, answer.safe_zone_id) == ("hold", None, None)
    assert "on hold" in answer.request


def test_settle_uses_the_station_estimate_when_the_model_gives_no_zone():
    proposed = AgentAnswer(request="Carry on.", action="reroute", waypoints=[(1000.0, 0.0)])
    answer = settle_answer(proposed, world())
    assert answer.action == "reroute" and len(answer.waypoints) > 1
    assert (answer.avoid_x, answer.avoid_y, answer.avoid_radius_m) == (550.0, 0.0, 250.0)
    # the hold position repeated at the head of a sound route is dropped, nothing else changes
    sound = AgentAnswer(action="return_to_safe_zone", safe_zone_id="launch-a",
                        waypoints=[(400.0, 0.0), (0.0, 0.0)])  # fmt: skip
    kept = settle_answer(sound, world())
    assert kept.waypoints == [(0.0, 0.0)] and kept.request == "" and kept.avoid_x is None


@pytest.mark.parametrize(
    "response",
    [
        chat_reply("this is not json"),
        chat_reply('{"summary": ["not", "a", "string"]}'),
        chat_reply('{"summary": "s", "action": "land"}'),
        chat_reply('["reroute"]'),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(500, text="server error"),
    ],
)
def test_mistral_bad_answers_raise(response):
    with pytest.raises(AgentError):
        mistral(lambda _r: response).analyze(ctx())


def test_mistral_timeout_raises():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AgentError, match="timed out"):
        mistral(handler, timeout_s=2).analyze(ctx())


def test_station_falls_back_to_stub_when_mistral_times_out():
    from .test_station import RUN, ListStore, ScriptedDetector, feed_mode

    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    bus = InProcessBus()
    op = OperatorStation(
        bus, ListStore(), RUN,
        config=OperatorConfig(store="memory", detect_every_s=5, flush_every_s=5),
        detector=ScriptedDetector(), routes={"a": [(0.0, 0.0), (100.0, 0.0)]},
        agent=mistral(handler, timeout_s=1),
    )  # fmt: skip
    for ts in range(21):
        feed_mode(bus, op, float(ts), cn0=39.5 if ts < 12 else 20.0)
    op.wait_agents(timeout=5)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route"
    assert inc.agent.startswith("stub (mistral failed: timed out")
    assert inc.explanation.startswith("[stub]")


def test_stub_is_deterministic_and_spoofing_widens_the_zone():
    a, b = StubAgent().analyze(ctx()), StubAgent().analyze(ctx())
    assert a == b and a.avoid_x > 400 and a.avoid_y == 0
    s = StubAgent().analyze(ctx(anomalies=[SPOOF]))
    assert "spoofing" in s.summary and (s.avoid_x, s.avoid_y) == (400.0, 0.0)
    bare = StubAgent().analyze(ctx(telemetry={}, route=[], target_index=None))
    assert bare.avoid_radius_m == 250 and (bare.avoid_x, bare.avoid_y) == (400.0, 0.0)
    # nothing to fly to and nowhere to return to: hold
    assert (bare.action, bare.waypoints, bare.safe_zone_id) == ("hold", None, None)
    assert "on hold" in bare.request and "holding position" in bare.summary


def test_stub_detours_around_jamming_when_it_can():
    a = StubAgent().analyze(world())
    assert a == StubAgent().analyze(world())
    assert a.action == "reroute" and a.safe_zone_id is None
    assert a.waypoints[-1] == (1000.0, 0.0) and (400.0, 0.0) not in a.waypoints
    zone = (a.avoid_x, a.avoid_y, a.avoid_radius_m)
    assert route_is_clear((400.0, 0.0), a.waypoints, zone, width=6000.0, height=4000.0)
    assert all(0 <= x <= 6000 and 0 <= y <= 4000 for x, y in a.waypoints)
    assert a.explanation.startswith("[stub]") and "rerouting a to its destination" in a.request
    assert "new trajectory" in a.summary
    # without map bounds or safe zones (an old caller) it still plans, just unbounded
    old = StubAgent().analyze(ctx())
    assert old.action == "reroute" and old.waypoints[-1] == (1000.0, 0.0)


def test_stub_returns_to_a_safe_zone_when_the_destination_is_in_the_zone():
    a = StubAgent().analyze(world(route=[(0.0, 0.0), (600.0, 0.0)]))
    assert a.action == "return_to_safe_zone" and a.safe_zone_id == "launch-a"
    assert a.waypoints == [(0.0, 0.0)]  # straight back, away from the centre
    assert "safe zone launch-a" in a.request and "No detour" in a.request
    # and holds when there is no safe zone outside it either
    inside = SafeZoneInfo(zone_id="pad", x=500.0, y=100.0)
    h = StubAgent().analyze(world(route=[(0.0, 0.0), (600.0, 0.0)], safe_zones=[inside]))
    assert (h.action, h.waypoints, h.safe_zone_id) == ("hold", None, None)


def test_stub_returns_to_the_closest_safe_zone_under_spoofing():
    # the zone is centred on the hold point (radius 500): the launch point is inside it
    s = StubAgent().analyze(world(anomalies=[SPOOF], threat="spoofing"))
    assert s.action == "return_to_safe_zone" and s.safe_zone_id == "base"
    assert s.waypoints == [(100.0, 900.0)]
    assert math.dist((400.0, 0.0), (0.0, 0.0)) < s.avoid_radius_m
    assert "spoofing" in s.request and s.explanation.startswith("[stub]")
    # a mission is not continued on spoofed positions: with no safe zone it holds
    h = StubAgent().analyze(world(anomalies=[SPOOF], threat="spoofing", safe_zones=[LAUNCH]))
    assert (h.action, h.waypoints) == ("hold", None)


def test_make_agent_picks_by_config_and_key(monkeypatch):
    assert make_agent(OperatorConfig(agent="off")) is None
    assert isinstance(make_agent(OperatorConfig(agent="stub")), StubAgent)
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    assert isinstance(make_agent(OperatorConfig(agent="auto")), StubAgent)
    with pytest.raises(RuntimeError, match="MISTRAL_API_KEY"):
        make_agent(OperatorConfig(agent="mistral"))
    monkeypatch.setenv("MISTRAL_API_KEY", "sk-x")
    monkeypatch.setenv("MISTRAL_MODEL", "mistral-large-4-0")
    agent = make_agent(OperatorConfig(agent="auto"))
    assert isinstance(agent, MistralAgent) and agent.name == "mistral:mistral-large-4-0"
    agent = make_agent(OperatorConfig(agent="auto", agent_model="other"))
    assert agent.name == "mistral:other"
    monkeypatch.setenv("MISTRAL_MODEL", "")  # empty, so a local .env cannot fill it
    assert make_agent(OperatorConfig(agent="mistral")).name == "mistral:mistral-large-latest"
