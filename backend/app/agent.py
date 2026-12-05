"""Mistral Large 4 agent. It may only PROPOSE; it never sends a command.

The model returns the action, suggested type and rationale. Every number shown to the operator
comes from the backend's evidence record, never from the model.
"""
import concurrent.futures
import contextvars
import json
import logging
import threading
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
- ALT_HOLD: hold altitude without relying on GPS for position so a human operator can take over control (the drone may drift with wind).
- LAND: descend and land immediately where it is without GPS, avoiding further exposure to a spoofed area.
- NONE: no action is warranted.
Never propose Return-to-Launch: under spoofing it trusts false coordinates.

Action selection policy (jamming vs. spoofing):
- Jamming (suggested_type == 'jamming'): can be overcome by switching to a human operator; propose ALT_HOLD for operator handover and note this in rationale.
- Spoofing (suggested_type == 'spoofing' / capture_suspected is true): risks loss of control, so the drone must avoid the spoofed area; propose LAND (never RTL) to stop immediately and state in rationale that the spoofed area must be avoided.
- Unknown (suggested_type == 'unknown'): when interference is detected without a clear jamming/spoofing distinction, default to ALT_HOLD for non-GPS stabilization and operator assessment (or LAND if severe signal loss warrants immediate landing).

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
def _call_mistral(evidence: dict, hedge_role: str = "primary", claim_winner=None) -> tuple[Decision | None, str | None, dict]:
    s = get_settings()
    t_init0 = time.perf_counter()
    client = _get_mistral_client(s.mistral_api_key)
    client_init_ms = (time.perf_counter() - t_init0) * 1000.0
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Evidence:" + json.dumps(evidence, default=str, separators=(",", ":"))}]
    max_tokens = int(getattr(s, "agent_max_tokens", 2500))
    t_call0 = time.perf_counter()
    text = ""
    usage = None
    decision = None
    error = None
    is_winner = False
    try:
        req_kwargs = dict(
            model=s.mistral_model,
            messages=messages,
            temperature=0.2,
            response_format={"type": "json_object"},
            reasoning_effort="low",
        )
        if max_tokens > 0:
            req_kwargs["max_tokens"] = max_tokens
        resp = client.chat.complete(**req_kwargs)
        mistral_call_s = time.perf_counter() - t_call0
        text = text_of(resp.choices[0].message.content)
        usage = getattr(resp, "usage", None)
        t_val0 = time.perf_counter()
        try:
            decision = Decision.model_validate_json(text)
            validate_ms = (time.perf_counter() - t_val0) * 1000.0
            log.info("agent.validate run_id=%s episode=%s hedge=%s validate_ms=%.3f",
                     evidence.get("run_id"), evidence.get("episode"), hedge_role, validate_ms)
            is_winner = claim_winner(hedge_role) if claim_winner is not None else True
        except ValidationError as exc:
            log.warning("agent output failed validation (hedge=%s): %s", hedge_role, exc)
            error = f"invalid agent output: {exc.errors()[:3]}"
    except Exception as exc:
        mistral_call_s = time.perf_counter() - t_call0
        log.exception("agent call failed (hedge=%s)", hedge_role)
        error = f"agent call failed: {exc}"

    prompt_tokens = getattr(usage, "prompt_tokens", None) if usage else None
    output_tokens = getattr(usage, "completion_tokens", None) if usage else None
    reasoning_tokens = (
        getattr(usage, "reasoning_tokens", None)
        or getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None)
    ) if usage else None
    log.info(
        "agent.timing run_id=%s episode=%s hedge=%s winner=%s client_init_ms=%.1f mistral_call_s=%.3f "
        "prompt_tokens=%s output_tokens=%s reasoning_tokens=%s",
        evidence.get("run_id"), evidence.get("episode"), hedge_role, is_winner,
        client_init_ms, mistral_call_s, prompt_tokens, output_tokens, reasoning_tokens,
    )
    gen_meta = {"hedge": hedge_role, "winner": is_winner}
    langfuse.update_current_generation(
        model=s.mistral_model, input=messages, output=text,
        usage_details={"input": getattr(usage, "prompt_tokens", 0),
                       "output": getattr(usage, "completion_tokens", 0)} if usage else None,
        metadata=gen_meta)
    meta = {
        "role": hedge_role,
        "winner": is_winner,
        "call_s": round(mistral_call_s, 3),
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
    }
    return decision, error, meta


def _stub(evidence: dict) -> str:
    """AGENT_MODE=stub: deterministic answer for UI work without an API key. Labelled as such."""
    if evidence.get("capture_suspected"):
        return json.dumps({
            "interference_detected": True,
            "suggested_type": "spoofing",
            "type_confidence": 0.6,
            "action": "LAND",
            "rationale": "STUB AGENT (no Mistral call). Spoofing capture suspected; LAND immediately to avoid the spoofed area and prevent loss of control.",
        })
    last_60s = evidence.get("last_60s") or {}
    no_obs = last_60s.get("no_obs_s_60s")
    sats_min = last_60s.get("sats_min_60s")
    if (no_obs is not None and no_obs >= 10) or (sats_min is not None and sats_min <= 4):
        return json.dumps({
            "interference_detected": True,
            "suggested_type": "jamming",
            "type_confidence": 0.5,
            "action": "ALT_HOLD",
            "rationale": "STUB AGENT (no Mistral call). Jamming signal degradation detected; ALT_HOLD for handover to human operator.",
        })
    return json.dumps({
        "interference_detected": True,
        "suggested_type": "unknown",
        "type_confidence": 0.3,
        "action": "ALT_HOLD",
        "rationale": "STUB AGENT (no Mistral call). Forecast q10 below threshold; ALT_HOLD for operator assessment.",
    })


@observe(name="agent.decide")
def decide_with_meta(evidence: dict, mode: str = "mistral") -> tuple[Decision | None, str | None, dict]:
    """Return (decision, error, meta). Supports hedged Mistral calls when AGENT_HEDGE=on."""
    if mode == "stub":
        try:
            decision = Decision.model_validate_json(_stub(evidence))
            langfuse.update_current_span(output=decision.model_dump())
            return decision, None, {"hedge_fired": False, "winner": "stub"}
        except Exception as exc:
            return None, f"agent call failed: {exc}", {"hedge_fired": False, "winner": None}

    s = get_settings()
    hedge_on = bool(
        getattr(
            s,
            "hedge_enabled",
            str(getattr(s, "agent_hedge", "off")).strip().lower() not in ("off", "0", "false", "no"),
        )
    )
    hedge_after_s = float(getattr(s, "hedge_after_s", 7.0))

    if not hedge_on or hedge_after_s <= 0:
        decision, error, meta = _call_mistral(evidence, hedge_role="primary")
        if decision is not None:
            langfuse.update_current_span(output=decision.model_dump(), metadata={"hedge_fired": False, "winner": "primary"})
            return decision, None, {**meta, "hedge_fired": False, "winner": "primary"}
        return None, error, {**meta, "hedge_fired": False, "winner": None}

    win_lock = threading.Lock()
    winner_box: list[str | None] = [None]

    def claim_winner(role: str) -> bool:
        with win_lock:
            if winner_box[0] is None:
                winner_box[0] = role
                return True
            return False

    def submit_attempt(pool: concurrent.futures.ThreadPoolExecutor, role: str):
        ctx = contextvars.copy_context()
        return pool.submit(ctx.run, _call_mistral, evidence, role, claim_winner)

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="mistral-hedge")
    try:
        f_primary = submit_attempt(pool, "primary")
        done, _ = concurrent.futures.wait([f_primary], timeout=hedge_after_s)
        if f_primary in done:
            dec, err, meta = f_primary.result()
            if dec is not None:
                langfuse.update_current_span(
                    output=dec.model_dump(),
                    metadata={"hedge_fired": False, "winner": "primary"},
                )
                return dec, None, {**meta, "hedge_fired": False, "winner": "primary"}
            # Primary finished early but failed/invalid -> fire one hedge attempt
            f_hedge = submit_attempt(pool, "hedge")
            dec2, err2, meta2 = f_hedge.result()
            if dec2 is not None:
                langfuse.update_current_span(
                    output=dec2.model_dump(),
                    metadata={"hedge_fired": True, "winner": "hedge"},
                )
                return dec2, None, {**meta2, "hedge_fired": True, "winner": "hedge"}
            return None, err2 or err, {**meta2, "hedge_fired": True, "winner": None}

        # Primary still pending after hedge_after_s -> fire one identical hedge
        f_hedge = submit_attempt(pool, "hedge")
        pending = {f_primary, f_hedge}
        last_err = None
        last_meta: dict = {}
        while pending:
            done_now, pending = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in done_now:
                dec, err, meta = fut.result()
                last_meta = meta
                if dec is not None:
                    for other in pending:
                        other.cancel()
                    wrole = meta.get("role")
                    langfuse.update_current_span(
                        output=dec.model_dump(),
                        metadata={"hedge_fired": True, "winner": wrole},
                    )
                    return dec, None, {**meta, "hedge_fired": True, "winner": wrole}
                last_err = err
        return None, last_err or "agent call failed", {**last_meta, "hedge_fired": True, "winner": None}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def decide(evidence: dict, mode: str = "mistral") -> tuple[Decision | None, str | None]:
    """Return (decision, error). Invalid model output gives (None, error) and no proposal."""
    decision, error, _ = decide_with_meta(evidence, mode=mode)
    return decision, error
