"""The incident agent's OpenTelemetry spans. Spans are collected in memory: nothing is exported."""

import json

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from operator_station import AgentError, IncidentContext, MistralAgent, tracing
from operator_station import agent as agent_module
from sim_core import Anomaly

ANOMALY = Anomaly(ts=40.0, drone_id="a", signal="avg_cn0", kind="jamming_suspected", score=4.0,
                  observed=22.0, predicted=39.5, lo=38.0, hi=41.0, message="low")  # fmt: skip
CTX = IncidentContext(drone_id="a", ts=40.0, hold_x=500.0, hold_y=500.0, anomalies=[ANOMALY])
REPLY = {
    "id": "cmpl-1",
    "model": "mistral-medium-2508",
    "usage": {"prompt_tokens": 812, "completion_tokens": 64, "total_tokens": 876},
    "choices": [{
        "finish_reason": "stop",
        "message": {"role": "assistant", "content": json.dumps({"summary": "s", "action": "hold"})},
    }],
}  # fmt: skip


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(agent_module, "tracer", provider.get_tracer("test"))
    monkeypatch.delenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT", raising=False)
    return exporter


def analyze(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return MistralAgent("sk-test", model="mistral-medium-latest", client=client).analyze(CTX)


def test_chat_span_follows_the_genai_conventions(spans):
    analyze(lambda _r: httpx.Response(200, json=REPLY))
    chat, agent = spans.get_finished_spans()  # the child ends first
    assert chat.name == "chat mistral-medium-latest" and chat.kind is SpanKind.CLIENT
    assert chat.parent.span_id == agent.context.span_id
    assert dict(chat.attributes) == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "mistral",
        "gen_ai.request.model": "mistral-medium-latest",
        "gen_ai.request.temperature": 0.2,
        "gen_ai.output.type": "json",
        "server.address": "api.mistral.ai",
        "server.port": 443,
        "gen_ai.response.id": "cmpl-1",
        "gen_ai.response.model": "mistral-medium-2508",
        "gen_ai.usage.input_tokens": 812,
        "gen_ai.usage.output_tokens": 64,
        "gen_ai.response.finish_reasons": ("stop",),
    }
    assert agent.name == "invoke_agent incident_agent"
    assert agent.attributes["gen_ai.operation.name"] == "invoke_agent"
    assert agent.attributes["incident.drone_id"] == "a"
    assert agent.attributes["incident.sim_ts"] == 40.0
    assert agent.attributes["incident.proposed_action"] == "hold"
    assert agent.attributes["incident.action"] == "hold"
    assert agent.attributes["incident.route_replaced"] is False


def test_content_is_recorded_only_when_opted_in(spans, monkeypatch):
    monkeypatch.setenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT", "span_only")
    analyze(lambda _r: httpx.Response(200, json=REPLY))
    chat = spans.get_finished_spans()[0]
    sent = json.loads(chat.attributes["gen_ai.input.messages"])
    assert [m["role"] for m in sent] == ["system", "user"]
    assert sent[0]["parts"] == [{"type": "text", "content": agent_module.SYSTEM}]
    (got,) = json.loads(chat.attributes["gen_ai.output.messages"])
    assert got["role"] == "assistant" and got["finish_reason"] == "stop"
    assert json.loads(got["parts"][0]["content"])["action"] == "hold"


@pytest.mark.parametrize(
    ("response", "chat_error", "agent_error"),
    [
        (httpx.Response(500, text="server error"), "500", "500"),
        (httpx.Response(200, text="<html>"), "malformed_answer", "malformed_answer"),
        (httpx.Response(200, json={"choices": []}), None, "malformed_answer"),
    ],
)
def test_failures_are_marked_on_the_spans(spans, response, chat_error, agent_error):
    with pytest.raises(AgentError):
        analyze(lambda _r: response)
    chat, agent = spans.get_finished_spans()
    assert chat.attributes.get("error.type") == chat_error
    assert (chat.status.status_code is StatusCode.ERROR) == (chat_error is not None)
    assert agent.attributes["error.type"] == agent_error
    assert agent.status.status_code is StatusCode.ERROR


def test_timeout_is_marked(spans):
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AgentError, match="timed out"):
        analyze(handler)
    assert [s.attributes["error.type"] for s in spans.get_finished_spans()] == ["timeout"] * 2


def test_setup_is_off_without_an_endpoint(monkeypatch):
    monkeypatch.setattr(tracing, "_configured", False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    assert tracing.setup_tracing() is False
