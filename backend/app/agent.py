"""Mistral Large 4 agent. It may only PROPOSE; it never sends a command.

The model returns the action, suggested type and rationale. Every number shown to the operator
comes from the backend's evidence record, never from the model.
"""
import json
import logging
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .config import get_settings
from .tracing import observe, langfuse

log = logging.getLogger("forewarn.agent")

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

Use only the evidence given. Answer with ONE JSON object and nothing else:
{"interference_detected": bool, "suggested_type": "jamming"|"spoofing"|"unknown",
 "type_confidence": number 0-1 (self-reported, not calibrated), "action": "ALT_HOLD"|"LAND"|"NONE",
 "rationale": "at most 3 short sentences citing the evidence values"}"""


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
    from mistralai.client import Mistral
    s = get_settings()
    client = Mistral(api_key=s.mistral_api_key)
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Evidence:\n" + json.dumps(evidence, default=str, indent=1)}]
    resp = client.chat.complete(model=s.mistral_model, messages=messages, temperature=0.2,
                                response_format={"type": "json_object"}, reasoning_effort="low")
    text = text_of(resp.choices[0].message.content)
    usage = getattr(resp, "usage", None)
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
        decision = Decision.model_validate_json(text)
        langfuse.update_current_span(output=decision.model_dump())
        return decision, None
    except ValidationError as exc:
        log.warning("agent output failed validation: %s", exc)
        return None, f"invalid agent output: {exc.errors()[:3]}"
    except Exception as exc:
        log.exception("agent call failed")
        return None, f"agent call failed: {exc}"
