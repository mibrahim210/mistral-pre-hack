"""OpenTelemetry traces for the incident agent, following the GenAI semantic conventions
(https://github.com/open-telemetry/semantic-conventions-genai, status: development).

One Mistral incident gives two spans: ``invoke_agent incident_agent`` (the whole analysis, with
what the station did with the answer) and its child ``chat <model>`` (the HTTP call, with the
model, token usage and finish reason).

Off by default. :func:`setup_tracing` exports over OTLP/HTTP once ``OTEL_EXPORTER_OTLP_ENDPOINT``
(or ``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT``) is set, e.g. to an OpenTelemetry Collector; without
it the spans are no-ops. Prompts and answers are only recorded when
``OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT`` is ``SPAN_ONLY`` or ``SPAN_AND_EVENT``.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any
from urllib.parse import urlsplit

from opentelemetry import trace
from opentelemetry.trace import Span

log = logging.getLogger(__name__)

PROVIDER = "mistral"  # gen_ai.provider.name
AGENT_NAME = "incident_agent"  # gen_ai.agent.name
DEFAULT_SERVICE_NAME = "operator-station"

# A proxy until a tracer provider is installed (by setup_tracing or by the application).
tracer = trace.get_tracer("operator_station")

_lock = threading.Lock()
_configured = False


def setup_tracing() -> bool:
    """Install an OTLP/HTTP exporter if the environment names an endpoint. True if traces are
    exported. Safe to call more than once; leaves an already installed tracer provider alone."""
    global _configured
    with _lock:
        if _configured:
            return True
        endpoint = os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.environ.get(
            "OTEL_EXPORTER_OTLP_ENDPOINT"
        )
        if not endpoint or os.environ.get("OTEL_SDK_DISABLED", "").strip().lower() == "true":
            return False
        if not isinstance(trace.get_tracer_provider(), trace.ProxyTracerProvider):
            _configured = True  # the application (or opentelemetry-instrument) set one up
            return True
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            named = os.environ.get("OTEL_SERVICE_NAME") or "service.name=" in os.environ.get(
                "OTEL_RESOURCE_ATTRIBUTES", ""
            )
            resource = Resource.create({} if named else {"service.name": DEFAULT_SERVICE_NAME})
            # The provider flushes pending spans when the interpreter exits.
            provider = TracerProvider(resource=resource)
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
            trace.set_tracer_provider(provider)
        except Exception as exc:  # noqa: BLE001 - tracing must never stop a run
            log.warning("OpenTelemetry tracing is off: %s", exc)
            return False
        _configured = True
        log.info("OpenTelemetry traces exported to %s", endpoint)
        return True


def capture_content() -> bool:
    """Whether prompts and answers may be recorded on spans (off unless opted in)."""
    value = os.environ.get("OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT", "").strip().upper()
    return value in ("SPAN_ONLY", "SPAN_AND_EVENT")


def agent_attributes(model: str) -> dict[str, Any]:
    return {
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.provider.name": PROVIDER,
        "gen_ai.agent.name": AGENT_NAME,
        "gen_ai.request.model": model,
    }


def chat_attributes(body: dict[str, Any], url: str) -> dict[str, Any]:
    """Request attributes of a chat completion span."""
    attrs: dict[str, Any] = {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": PROVIDER,
        "gen_ai.request.model": body["model"],
    }
    if "temperature" in body:
        attrs["gen_ai.request.temperature"] = float(body["temperature"])
    if (body.get("response_format") or {}).get("type") in ("json_object", "json_schema"):
        attrs["gen_ai.output.type"] = "json"
    parts = urlsplit(url)
    if parts.hostname:
        attrs["server.address"] = parts.hostname
        attrs["server.port"] = parts.port or (443 if parts.scheme == "https" else 80)
    if capture_content():
        attrs["gen_ai.input.messages"] = json.dumps(
            [
                {"role": m.get("role"), "parts": [{"type": "text", "content": m.get("content")}]}
                for m in body.get("messages", [])
            ],
            ensure_ascii=False,
        )
    return attrs


def record_chat_response(span: Span, payload: Any) -> None:
    """Response attributes of a chat completion span; tolerant of an odd payload."""
    if not span.is_recording() or not isinstance(payload, dict):
        return
    if isinstance(payload.get("id"), str):
        span.set_attribute("gen_ai.response.id", payload["id"])
    if isinstance(payload.get("model"), str):
        span.set_attribute("gen_ai.response.model", payload["model"])
    usage = payload.get("usage")
    if isinstance(usage, dict):
        for key, attr in (
            ("prompt_tokens", "gen_ai.usage.input_tokens"),
            ("completion_tokens", "gen_ai.usage.output_tokens"),
        ):
            if isinstance(usage.get(key), int):
                span.set_attribute(attr, usage[key])
    choices = payload.get("choices")
    choices = [c for c in choices if isinstance(c, dict)] if isinstance(choices, list) else []
    reasons = [c["finish_reason"] for c in choices if isinstance(c.get("finish_reason"), str)]
    if reasons:
        span.set_attribute("gen_ai.response.finish_reasons", reasons)
    if choices and capture_content():
        messages = []
        for choice in choices:
            message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
            content = message.get("content")
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False)
            messages.append(
                {
                    "role": message.get("role", "assistant"),
                    "parts": [{"type": "text", "content": content}],
                    "finish_reason": choice.get("finish_reason") or "",
                }
            )
        span.set_attribute("gen_ai.output.messages", json.dumps(messages, ensure_ascii=False))
