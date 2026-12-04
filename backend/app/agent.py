"""Mistral Large 4 agent. It may only PROPOSE; it never sends a command.

The model returns the action, suggested type and rationale. Every number shown to the operator
comes from the backend's evidence record, never from the model.
"""
import json
import logging
import time
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .config import get_settings
from .tracing import observe, langfuse

log = logging.getLogger("forewarn.agent")
_mistral_client = None
_mistral_client_key = None


def _get_mistral_client(api_key: str):
    global _mistral_client, _mistral_client_key
    from mistralai.client import Mistral
    key = (Mistral, api_key)
    if _mistral_client is None or _mistral_client_key != key:
        _mistral_client = Mistral(api_key=api_key)
        _mistral_client_key = key
    return _mistral_client

SYSTEM = """You are the decision-support agent of a GNSS-interference mission console for a
non-kinetic resupply drone. You only PROPOSE an action; a human operator approves or rejects it.

Allowed actions:
- ALT_HOLD: hold altitude without relying on GPS for position. The drone may drift with wind.
- LAND: descend and land where it is.
- NONE: no action is warranted.
Never propose Return-to-Launch: under spoofing it trusts false coordinates.

Classification of jamming vs spoofing is experimental: use "unknown" when unsure. Low C/N0 spread
alone is NOT a spoofing signature (it also occurs under heavy jamming). High C/N0 on very few
satellites suggests possible spoofer capture.
suggested_type: use 'spoofing' only if capture_suspected is true; use 'jamming' only if
last_60s.no_obs_s_60s >= 10 or last_60s.sats_min_60s <= 4; otherwise 'unknown'. C/N0 level or
spread alone cannot distinguish them.

Use only the evidence given. Keep internal reasoning very concise (<= 60 words) and answer with
ONE compact single-line JSON object and nothing else:
{"interference_detected":bool,"suggested_type":"jamming"|"spoofing"|"unknown","type_confidence":number 0-1 (self-reported, not calibrated),"action":"ALT_HOLD"|"LAND"|"NONE","rationale":"1-2 short sentences (<=45 words) citing key evidence values"}"""


class Decision(BaseModel):
    interference_detected: bool
    suggested_type: Literal["jamming", "spoofing", "unknown"]
    type_confidence: float = Field(ge=0, le=1)
    action: Literal["ALT_HOLD", "LAND", "NONE"]
    rationale: str = Field(max_length=800)


def text_of(content) -> str:
    """Keep answer text only; never return thinking or other content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for chunk in content:
            kind = chunk.get("type") if isinstance(chunk, dict) else getattr(chunk, "type", None)
            text = chunk.get("text") if isinstance(chunk, dict) else getattr(chunk, "text", None)
            if kind == "text" and isinstance(text, str):
                parts.append(text)
        return "".join(parts)
    return ""


@observe(name="mistral.decide", as_type="generation")
def _call_mistral(evidence: dict) -> str:
    s = get_settings()
    t_init0 = time.perf_counter()
    client = _get_mistral_client(s.mistral_api_key)
    client_init_ms = (time.perf_counter() - t_init0) * 1000.0
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Evidence:" + json.dumps(evidence, default=str, separators=(",", ":"))}]
    max_tokens = int(getattr(s, "agent_max_tokens", 512))
    t_call0 = time.perf_counter()
    resp = client.chat.complete(model=s.mistral_model, messages=messages, temperature=0.2,
                                max_tokens=max_tokens,
                                response_format={"type": "json_object"}, reasoning_effort="low")
    mistral_call_s = time.perf_counter() - t_call0
    text = text_of(resp.choices[0].message.content)
    usage = getattr(resp, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", None) if usage else None
    output_tokens = getattr(usage, "completion_tokens", None) if usage else None
    reasoning_tokens = (
        getattr(usage, "reasoning_tokens", None)
        or getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None)
    ) if usage else None
    log.info(
        "agent.timing run_id=%s episode=%s client_init_ms=%.1f mistral_call_s=%.3f "
        "prompt_tokens=%s output_tokens=%s reasoning_tokens=%s",
        evidence.get("run_id"), evidence.get("episode"), client_init_ms, mistral_call_s,
        prompt_tokens, output_tokens, reasoning_tokens,
    )
    langfuse.update_current_generation(
        model=s.mistral_model, input=messages, output=text,
        usage_details={"input": getattr(usage, "prompt_tokens", 0),
                       "output": getattr(usage, "completion_tokens", 0)} if usage else None)
    return text


def _stub(evidence: dict) -> str:
    """AGENT_MODE=stub: deterministic answer for UI work without an API key. Labelled as such."""
    return json.dumps({"interference_detected": True, "suggested_type": "unknown",
                       "type_confidence": 0.3, "action": "ALT_HOLD",
                       "rationale": "STUB AGENT (no Mistral call). Forecast q10 below threshold."})


@observe(name="agent.decide")
def decide(evidence: dict, mode: str = "mistral") -> tuple[Decision | None, str | None]:
    """Return (decision, error). Invalid model output gives (None, error) and no proposal."""
    try:
        text = _stub(evidence) if mode == "stub" else _call_mistral(evidence)
        t_val0 = time.perf_counter()
        decision = Decision.model_validate_json(text)
        validate_ms = (time.perf_counter() - t_val0) * 1000.0
        log.info("agent.validate run_id=%s episode=%s validate_ms=%.3f",
                 evidence.get("run_id"), evidence.get("episode"), validate_ms)
        langfuse.update_current_span(output=decision.model_dump())
        return decision, None
    except ValidationError as exc:
        log.warning("agent output failed validation: %s", exc)
        return None, f"invalid agent output: {exc.errors()[:3]}"
    except Exception as exc:
        log.exception("agent call failed")
        return None, f"agent call failed: {exc}"
