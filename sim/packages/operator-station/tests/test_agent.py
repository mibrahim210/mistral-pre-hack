"""The incident agents. The Mistral HTTP layer is mocked: no test reaches the network."""

import itertools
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
from operator_station.agent import DEFAULT_MODEL, SYSTEM, AgentAnswer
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


# The station's zone for ``ctx()``: degradation began 150 m behind the hold point (400, 0), so
# the source is estimated 150 m ahead, radius 250 m.
ZONE = (550.0, 0.0, 250.0)


def reply(**kw):
    """A model answer as JSON text."""
    base = {"summary": "s", "explanation": "e", "request": "r"}
    return json.dumps(base | kw)


def mistral(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return MistralAgent("sk-test", model="mistral-medium-latest", client=client, **kw)


def zone_of(answer):
    return (answer.avoid_x, answer.avoid_y, answer.avoid_radius_m)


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
    # the station's own zone estimate, in plain words: the model plans around it
    assert (
        "The station estimates the interference zone as a circle of radius 250 m centred on "
        "(550, 0), from where degradation began and where the drone was stopped. The hold "
        "position is 150 m from the centre, inside it. Plan every route around this circle."
    ) in briefing
    # and the planner's clear routes per option, the shortest return first
    assert briefing.endswith(
        "Clear routes the station's planner found from the hold position, 50 m outside the "
        "circle: reroute to the destination via (320, 230) -> (550, 326) -> (780, 230) -> "
        "(1000, 0) (1061 m); return to launch-a via (0, 0) (400 m); return to base via "
        "(100, 900) (949 m)."
    )
    evidence = json.loads(evidence)
    assert evidence["anomalies"][0]["kind"] == "jamming_suspected"
    assert evidence["telemetry"]["degradation_start"]["x"] == 250.0
    # an old caller knows less; the briefing says so instead of inventing it
    bare = incident_message(ctx(route=[], target_index=None, threat="spoofing"))
    assert "caught in spoofing" in bare and "old trajectory is unknown" in bare
    assert "No safe zone is known." in bare and "Map bounds are unknown." in bare
    spoof = incident_message(world(anomalies=[SPOOF], threat="spoofing"))
    assert "radius 500 m centred on (400, 0), on the hold position itself: under spoofing" in spoof
    # no reroute under spoofing; launch-a lies inside the circle
    assert (
        "outside the circle: return to base via (100, 900) (949 m). No clear route reaches "
        "launch-a."
    ) in spoof
    assert "reroute to" not in spoof.split("Evidence")[0]


def test_mistral_success_sends_briefing_in_json_mode():
    seen = {}
    route = [[250, 0], [250, 320], [850, 320], [1000, 0]]

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return chat_reply(reply(summary="Jamming on leg 0-1", request="Detour north.",
                                action="reroute", waypoints=route))  # fmt: skip

    agent = mistral(handler)
    answer = agent.analyze(world())
    assert agent.name == "mistral:mistral-medium-latest" and not agent.synchronous
    # the zone shown to the operator is the station's, the one the route was checked against
    assert answer.summary == "Jamming on leg 0-1" and zone_of(answer) == ZONE
    # a sound route is kept as the model gave it
    assert answer.action == "reroute" and answer.request == "Detour north."
    assert answer.waypoints == [(250, 0), (250, 320), (850, 320), (1000, 0)]
    assert answer.safe_zone_id is None
    assert seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert body["model"] == "mistral-medium-latest"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": SYSTEM}
    assert body["messages"][1]["content"] == incident_message(world())
    for key in ('"action"', '"waypoints"', '"safe_zone_id"', "return_to_safe_zone", '"hold"'):
        assert key in SYSTEM
    assert "avoid_" not in SYSTEM  # the model no longer estimates the zone


def test_default_model_answers_fast():
    # a reasoning model takes over a minute per incident, past agent_timeout_s
    assert DEFAULT_MODEL == "mistral-medium-latest"


def test_model_zone_is_ignored_and_chunked_content_is_read():
    # a zone the model still sends, even a malformed one, is dropped for the station's
    text = reply(avoid_x="far", avoid_y=None, avoid_radius_m=5, action="hold",
                 waypoints=[[1, 2]], safe_zone_id="base")  # fmt: skip
    content = [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": text}]
    answer = mistral(lambda _r: chat_reply(content)).analyze(world())
    assert answer.summary == "s"
    assert zone_of(answer) == ZONE
    # hold never carries a route
    assert (answer.action, answer.waypoints, answer.safe_zone_id) == ("hold", None, None)


def test_model_route_through_the_zone_is_replaced_by_the_planner():
    straight = reply(action="reroute", waypoints=[[400, 0], [1000, 0]], request="Carry on.")
    answer = mistral(lambda _r: chat_reply(straight)).analyze(world())
    assert answer.action == "reroute" and answer.waypoints[-1] == (1000.0, 0.0)
    assert len(answer.waypoints) > 1
    assert route_is_clear((400.0, 0.0), answer.waypoints, ZONE, width=6000.0, height=4000.0)
    # the request describes the route flown, not the model's
    assert answer.request.startswith("I propose rerouting a to its destination (1000, 0)")
    assert "Carry on." not in answer.request and "station's planner" in answer.request
    assert "crossed the estimated interference zone" in answer.request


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
    assert route_is_clear((400.0, 0.0), answer.waypoints, ZONE, width=6000.0, height=4000.0)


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
    # the destination (600, 0) is inside the station's zone: no detour, so back to a safe zone
    near = [(0.0, 0.0), (600.0, 0.0)]
    text = reply(action="reroute", waypoints=[[600, 0]])
    answer = mistral(lambda _r: chat_reply(text)).analyze(world(route=near, safe_zones=[BASE]))
    assert answer.action == "return_to_safe_zone" and answer.safe_zone_id == "base"
    assert answer.waypoints[-1] == (100.0, 900.0)
    assert answer.request.startswith("The model proposed a new trajectory to the destination")
    assert "safe zone base" in answer.request
    # no safe zone known either (an old caller): hold, without a route
    answer = mistral(lambda _r: chat_reply(text)).analyze(ctx(route=near))
    assert (answer.action, answer.waypoints, answer.safe_zone_id) == ("hold", None, None)
    assert "on hold" in answer.request


def test_settle_checks_against_the_station_estimate_not_the_model_zone():
    # the model's zone sits behind the drone, so straight on would clear it; the station's
    # zone lies ahead and the route is replaced
    proposed = AgentAnswer(request="Carry on.", action="reroute", waypoints=[(1000.0, 0.0)],
                           avoid_x=100.0, avoid_y=0.0, avoid_radius_m=150.0)  # fmt: skip
    answer = settle_answer(proposed, world())
    assert answer.action == "reroute" and len(answer.waypoints) > 1
    assert zone_of(answer) == ZONE
    # the hold position repeated at the head of a sound route is dropped, nothing else changes
    sound = AgentAnswer(action="return_to_safe_zone", safe_zone_id="launch-a",
                        waypoints=[(400.0, 0.0), (0.0, 0.0)])  # fmt: skip
    kept = settle_answer(sound, world())
    assert kept.waypoints == [(0.0, 0.0)] and kept.request == "" and zone_of(kept) == ZONE


# ---- regressions from a live test (scenario single_jammer) ----------------------------------
LOSS = ANOMALY.model_copy(update={"kind": "signal_loss", "signal": "sat_count"})
JAMMER = (3000.0, 2300.0, 600.0)  # the true jammer, unknown to the station


def single_jammer():
    """alpha held on its way east, as the station briefed the models in the live test."""
    return IncidentContext(
        drone_id="alpha", ts=150.0, route=[(300.0, 2000.0), (5700.0, 2000.0)], target_index=1,
        hold_x=2574.0, hold_y=1969.0, anomalies=[LOSS], threat="jamming",
        telemetry={"degradation_start": {"ts": 80.0, "x": 1428.0, "y": 1975.0}},
        world_width_m=6000.0, world_height_m=4000.0,
        safe_zones=[SafeZoneInfo(zone_id="base-west", x=500.0, y=1400.0),
                    SafeZoneInfo(zone_id="rally-south", x=2000.0, y=1000.0),
                    SafeZoneInfo(zone_id="launch-alpha", x=300.0, y=2000.0)],
    )  # fmt: skip


def _gap(c, a, b):
    """Distance from point ``c`` to segment ``a-b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(c, (a[0] + t * dx, a[1] + t * dy))


@pytest.mark.parametrize(
    "model_zone",
    [
        (2574, 1969, 1146),  # mistral-medium: centred on the hold point itself
        (1916, 1962, 600),  # mistral-small: behind the drone
    ],
)
def test_straight_on_through_the_jammer_is_not_accepted(model_zone):
    ax, ay, ar = model_zone
    text = reply(avoid_x=ax, avoid_y=ay, avoid_radius_m=ar, action="reroute",
                 waypoints=[[5700, 2000]], request="Continue to the destination.")  # fmt: skip
    answer = mistral(lambda _r: chat_reply(text)).analyze(single_jammer())
    hold = (2574.0, 1969.0)
    # the station's zone, shown on the map: ahead of the drone, from its own evidence
    assert answer.avoid_x == pytest.approx(3148, abs=2) and answer.avoid_y == pytest.approx(1966)
    assert answer.avoid_radius_m == pytest.approx(1146, abs=1)
    assert answer.action == "reroute" and answer.waypoints[-1] == (5700.0, 2000.0)
    assert answer.waypoints != [(5700.0, 2000.0)] and len(answer.waypoints) > 1
    assert "crossed the estimated interference zone" in answer.request
    assert route_is_clear(hold, answer.waypoints, zone_of(answer), width=6000.0, height=4000.0)
    # once out of the way it came in, the route keeps out of the true jammer's deny radius
    pts = answer.waypoints
    assert all(_gap(JAMMER[:2], a, b) > JAMMER[2] for a, b in itertools.pairwise(pts))


def test_jamming_zone_is_ahead_even_without_a_degradation_start():
    # no degradation start: the zone is still put ahead on the heading, so the hold point is
    # not its centre (from which any direction would count as a way out)
    c = world(telemetry={})
    stub = StubAgent().analyze(c)
    assert stub.avoid_x == pytest.approx(525.0) and stub.avoid_radius_m == 250.0
    answer = settle_answer(AgentAnswer(action="reroute", waypoints=[(1000.0, 0.0)]), c)
    assert answer.action == "reroute" and len(answer.waypoints) > 1


def test_model_reroute_under_spoofing_becomes_a_return():
    spoof = world(anomalies=[SPOOF], threat="spoofing")
    text = reply(action="reroute", waypoints=[[1000, 0]], request="Carry on east.")
    answer = mistral(lambda _r: chat_reply(text)).analyze(spoof)
    # same choice as the stub: the closest safe zone outside the zone (launch-a is inside it)
    assert answer.action == "return_to_safe_zone" and answer.safe_zone_id == "base"
    assert answer.waypoints == [(100.0, 900.0)] and zone_of(answer) == (400.0, 0.0, 500.0)
    assert "under spoofing" in answer.request and "safe zone base" in answer.request
    assert answer.request.startswith("The model proposed a new trajectory")
    # a sound reroute too: from the zone's centre "straight out" can be straight on
    detour = reply(action="reroute", waypoints=[[400, 600], [1000, 600], [1000, 0]])
    answer = mistral(lambda _r: chat_reply(detour)).analyze(spoof)
    assert answer.action == "return_to_safe_zone"
    # nowhere to return to: hold, never a reroute
    answer = mistral(lambda _r: chat_reply(text)).analyze(spoof.model_copy(
        update={"safe_zones": [LAUNCH]}))  # fmt: skip
    assert (answer.action, answer.waypoints) == ("hold", None) and "on hold" in answer.request


def test_a_clear_route_that_wanders_is_replaced():
    # live: a return that went all the way round the zone's square before heading home, and
    # so flew back into the spoofer
    spoof = world(anomalies=[SPOOF], threat="spoofing")
    loop = reply(action="return_to_safe_zone", safe_zone_id="base",
                 waypoints=[[400, 600], [1000, 600], [1000, 1200], [100, 900]])  # fmt: skip
    answer = mistral(lambda _r: chat_reply(loop)).analyze(spoof)
    assert answer.action == "return_to_safe_zone" and answer.waypoints == [(100.0, 900.0)]
    assert "2749 m long where a clear one of 949 m exists" in answer.request


def test_return_from_the_zone_centre_does_not_head_on():
    # under spoofing the hold point is the centre: a return straight on to a safe zone ahead
    # would fly on through the spoofer, so the planner picks one behind or aside
    ahead = SafeZoneInfo(zone_id="ahead", x=1000.0, y=0.0)
    spoof = world(anomalies=[SPOOF], threat="spoofing", safe_zones=[ahead, BASE, LAUNCH])
    text = reply(action="return_to_safe_zone", waypoints=[[1000, 0]], safe_zone_id="ahead")
    answer = mistral(lambda _r: chat_reply(text)).analyze(spoof)
    assert answer.action == "return_to_safe_zone" and answer.safe_zone_id == "base"
    assert "direction the drone was flying" in answer.request
    stub = StubAgent().analyze(spoof)
    assert (stub.safe_zone_id, stub.waypoints) == ("base", [(100.0, 900.0)])
    # with only the zone ahead: hold
    only = spoof.model_copy(update={"safe_zones": [ahead]})
    assert StubAgent().analyze(only).action == "hold"
    assert mistral(lambda _r: chat_reply(text)).analyze(only).action == "hold"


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
    monkeypatch.setenv("MISTRAL_REASONING_EFFORT", "")  # empty, so a local .env cannot fill it
    agent = make_agent(OperatorConfig(agent="auto"))
    assert isinstance(agent, MistralAgent) and agent.name == "mistral:mistral-large-4-0"
    agent = make_agent(OperatorConfig(agent="auto", agent_model="other"))
    assert agent.name == "mistral:other"
    assert agent.reasoning_effort is None
    monkeypatch.setenv("MISTRAL_REASONING_EFFORT", "low")
    assert make_agent(OperatorConfig(agent="auto")).reasoning_effort == "low"
    agent = make_agent(OperatorConfig(agent="auto", agent_reasoning_effort="medium"))
    assert agent.reasoning_effort == "medium"
    monkeypatch.setenv("MISTRAL_MODEL", "")  # empty, so a local .env cannot fill it
    assert make_agent(OperatorConfig(agent="mistral")).name == "mistral:mistral-medium-latest"
