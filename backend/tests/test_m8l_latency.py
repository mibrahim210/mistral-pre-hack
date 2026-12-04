"""M8L unit tests: shorter output / max_tokens, hedged requests, and early drafting."""
import asyncio
import json
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from app import agent, engine as eng


VALID_JSON = json.dumps({
    "interference_detected": True,
    "suggested_type": "unknown",
    "type_confidence": 0.45,
    "action": "ALT_HOLD",
    "rationale": "q10 below 22 dB-Hz floor; hold altitude without GPS.",
})


def test_step2_shorter_output_config_and_required_fields(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(complete=self.complete)

        def complete(self, **kwargs):
            captured["req"] = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=[
                    {"type": "thinking", "thinking": "brief check"},
                    {"type": "text", "text": VALID_JSON},
                ]))],
                usage=SimpleNamespace(prompt_tokens=420, completion_tokens=110),
            )

    monkeypatch.setitem(sys.modules, "mistralai.client", SimpleNamespace(Mistral=FakeClient))
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(
        mistral_api_key="k",
        mistral_model="mistral-large-4-0",
        agent_max_tokens=512,
        agent_hedge="off",
        hedge_enabled=False,
        hedge_after_s=7.0,
    ))
    monkeypatch.setattr(agent.langfuse, "update_current_generation", lambda **kw: None)
    monkeypatch.setattr(agent.langfuse, "update_current_span", lambda **kw: None)

    decision, err = agent.decide({"run_id": "r1", "scenario_id": "2.1.2", "episode": 1}, mode="mistral")
    assert err is None and decision is not None
    assert captured["req"]["model"] == "mistral-large-4-0"
    assert captured["req"]["reasoning_effort"] == "low"
    assert captured["req"]["max_tokens"] == 512
    # Compact user JSON (no pretty-print newlines)
    assert "\n" not in captured["req"]["messages"][1]["content"]
    # Concise reasoning instruction + classification honesty intact
    sys_prompt = captured["req"]["messages"][0]["content"]
    assert "<= 60 words" in sys_prompt
    assert "use 'spoofing' only if capture_suspected is true" in sys_prompt
    # All required proposal fields present
    dumped = decision.model_dump()
    for field in ("interference_detected", "suggested_type", "type_confidence", "action", "rationale"):
        assert field in dumped


def _install_hedge_client(monkeypatch, handler, hedge_enabled=True, hedge_after_s=0.05):
    gens = []
    lock = threading.Lock()
    calls = [0]

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(complete=self.complete)

        def complete(self, **kwargs):
            with lock:
                calls[0] += 1
                idx = calls[0]
            content = handler(idx, kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                usage=SimpleNamespace(prompt_tokens=400, completion_tokens=100),
            )

    monkeypatch.setitem(sys.modules, "mistralai.client", SimpleNamespace(Mistral=FakeClient))
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(
        mistral_api_key="k",
        mistral_model="mistral-large-4-0",
        agent_max_tokens=512,
        agent_hedge="on" if hedge_enabled else "off",
        hedge_enabled=hedge_enabled,
        hedge_after_s=hedge_after_s,
    ))
    monkeypatch.setattr(agent.langfuse, "update_current_generation", lambda **kw: gens.append(kw))
    monkeypatch.setattr(agent.langfuse, "update_current_span", lambda **kw: None)
    return calls, gens


def test_step3_hedge_slow_primary_hedge_wins(monkeypatch):
    def handler(idx, _kw):
        if idx == 1:
            time.sleep(0.25)
            return VALID_JSON
        return VALID_JSON

    calls, gens = _install_hedge_client(monkeypatch, handler, hedge_enabled=True, hedge_after_s=0.04)
    dec, err, meta = agent.decide_with_meta({"run_id": "r1", "scenario_id": "2.1.2", "episode": 1}, mode="mistral")
    assert err is None and dec is not None and dec.action == "ALT_HOLD"
    assert meta["hedge_fired"] is True and meta["winner"] == "hedge"
    assert calls[0] == 2
    # Wait briefly for slow primary to also record its generation span
    time.sleep(0.3)
    metas = [g.get("metadata") for g in gens]
    assert any(m == {"hedge": "hedge", "winner": True} for m in metas)
    assert any(m == {"hedge": "primary", "winner": False} for m in metas)


def test_step3_hedge_fast_primary_no_hedge(monkeypatch):
    calls, gens = _install_hedge_client(monkeypatch, lambda idx, _kw: VALID_JSON, hedge_enabled=True, hedge_after_s=0.5)
    dec, err, meta = agent.decide_with_meta({"run_id": "r1", "scenario_id": "2.1.2", "episode": 1}, mode="mistral")
    assert err is None and dec is not None
    assert meta["hedge_fired"] is False and meta["winner"] == "primary"
    assert calls[0] == 1
    assert gens[0]["metadata"] == {"hedge": "primary", "winner": True}


def test_step3_hedge_invalid_first_waits_for_second(monkeypatch):
    def handler(idx, _kw):
        if idx == 1:
            return "not-valid-json"
        time.sleep(0.03)
        return VALID_JSON

    calls, _ = _install_hedge_client(monkeypatch, handler, hedge_enabled=True, hedge_after_s=0.5)
    dec, err, meta = agent.decide_with_meta({"run_id": "r1", "scenario_id": "2.1.2", "episode": 1}, mode="mistral")
    assert err is None and dec is not None
    assert meta["hedge_fired"] is True and meta["winner"] == "hedge"
    assert calls[0] == 2


def test_step3_hedge_both_fail_returns_error(monkeypatch):
    def handler(idx, _kw):
        raise RuntimeError(f"boom-{idx}")

    calls, _ = _install_hedge_client(monkeypatch, handler, hedge_enabled=True, hedge_after_s=0.05)
    dec, err, meta = agent.decide_with_meta({"run_id": "r1", "scenario_id": "2.1.2", "episode": 1}, mode="mistral")
    assert dec is None and err is not None and "agent call failed" in err
    assert meta["hedge_fired"] is True and meta["winner"] is None
    assert calls[0] == 2
