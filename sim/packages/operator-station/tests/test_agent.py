"""The incident agents. The Mistral HTTP layer is mocked: no test reaches the network."""

import json

import httpx
import pytest
from operator_station import (
    AgentError,
    IncidentContext,
    MistralAgent,
    OperatorStation,
    StubAgent,
    make_agent,
    summarize_telemetry,
)
from sim_core import Anomaly, InProcessBus, OperatorConfig, Telemetry

ANOMALY = Anomaly(ts=40.0, drone_id="a", signal="avg_cn0", kind="jamming_suspected", score=4.0,
                  observed=22.0, predicted=39.5, lo=38.0, hi=41.0, message="low")  # fmt: skip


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


def test_mistral_success_sends_evidence_in_json_mode():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return chat_reply(json.dumps({
            "summary": "Jamming on leg 0-1", "explanation": "Signal lost near x=250.",
            "request": "Route around (550, 0).", "avoid_x": 550, "avoid_y": 0,
            "avoid_radius_m": 400,
        }))  # fmt: skip

    agent = mistral(handler)
    answer = agent.analyze(ctx())
    assert agent.name == "mistral:mistral-large-latest" and not agent.synchronous
    assert answer.summary == "Jamming on leg 0-1" and answer.avoid_radius_m == 400
    assert seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert body["model"] == "mistral-large-latest"
    assert body["response_format"] == {"type": "json_object"}
    evidence = json.loads(body["messages"][1]["content"].removeprefix("Evidence: "))
    assert evidence["hold_x"] == 400.0 and evidence["target_index"] == 1
    assert evidence["telemetry"]["degradation_start"]["x"] == 250.0


def test_mistral_partial_zone_and_chunked_content():
    text = json.dumps({"summary": "s", "explanation": "e", "request": "r",
                       "avoid_x": 1, "avoid_y": None, "avoid_radius_m": 5})  # fmt: skip
    content = [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": text}]
    answer = mistral(lambda _r: chat_reply(content)).analyze(ctx())
    assert answer.summary == "s"
    assert (answer.avoid_x, answer.avoid_y, answer.avoid_radius_m) == (None, None, None)


@pytest.mark.parametrize(
    "response",
    [
        chat_reply("this is not json"),
        chat_reply('{"summary": ["not", "a", "string"]}'),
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
    spoof = ANOMALY.model_copy(update={"kind": "spoofing_suspected", "signal": "cn0_std"})
    s = StubAgent().analyze(ctx(anomalies=[spoof]))
    assert "spoofing" in s.summary and (s.avoid_x, s.avoid_y) == (400.0, 0.0)
    bare = StubAgent().analyze(ctx(telemetry={}, route=[], target_index=None))
    assert bare.avoid_radius_m == 250 and (bare.avoid_x, bare.avoid_y) == (400.0, 0.0)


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
