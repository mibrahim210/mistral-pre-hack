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
