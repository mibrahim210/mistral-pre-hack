"""Verify the classification honesty rule in agent.SYSTEM and Decision validation."""
import json
import sys
from types import SimpleNamespace

import pytest
from app import agent


FIXTURES = [
    (
        "spoofing_capture",
        {
            "scenario_id": "2.1.1",
            "trigger": "forecast",
            "capture_suspected": True,
            "last_60s": {"cn0_mean_60s": 42.0, "cn0_std_mean_60s": 0.8, "sats_min_60s": 4, "no_obs_s_60s": 0},
        },
        "spoofing",
    ),
    (
        "jamming_loss",
        {
            "scenario_id": "1.8.1",
            "trigger": "signal_loss",
            "capture_suspected": False,
            "last_60s": {"cn0_mean_60s": 14.0, "cn0_std_mean_60s": 1.2, "sats_min_60s": 3, "no_obs_s_60s": 12},
        },
        "jamming",
    ),
    (
        "cn0_drop_only_unknown",
        {
            "scenario_id": "2.1.1",
            "trigger": "forecast",
            "capture_suspected": False,
            "last_60s": {"cn0_mean_60s": 21.5, "cn0_std_mean_60s": 1.6, "sats_min_60s": 15, "no_obs_s_60s": 0},
        },
        "unknown",
    ),
]


def test_system_contains_classification_honesty_rule():
    assert "use 'spoofing' only if capture_suspected is true" in agent.SYSTEM
    assert "last_60s.no_obs_s_60s >= 10 or last_60s.sats_min_60s <= 4" in agent.SYSTEM
    assert "C/N0 level or" in agent.SYSTEM and "spread alone cannot distinguish them." in agent.SYSTEM


@pytest.mark.parametrize("name,evidence,expected_type", FIXTURES)
def test_classification_fixtures_validate(monkeypatch, name, evidence, expected_type):
    payload = json.dumps({
        "interference_detected": True,
        "suggested_type": expected_type,
        "type_confidence": 0.5,
        "action": "ALT_HOLD",
        "rationale": f"Fixture {name} validated under honesty rule.",
    })
    captured = {}

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(complete=self.complete)

        def complete(self, **kwargs):
            captured["system"] = kwargs["messages"][0]["content"]
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=[{"type": "text", "text": payload}]))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20),
            )

    monkeypatch.setitem(sys.modules, "mistralai.client", SimpleNamespace(Mistral=Client))
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(
        mistral_api_key="test-key", mistral_model="mistral-large-4-0"))
    monkeypatch.setattr(agent.langfuse, "update_current_generation", lambda **kw: None)

    decision, err = agent.decide(evidence, mode="mistral")
    assert err is None
    assert decision is not None
    assert decision.suggested_type == expected_type
    assert "use 'spoofing' only if capture_suspected is true" in captured["system"]
