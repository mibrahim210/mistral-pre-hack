"""Large 4 content parsing preserves only final text and the human gate."""
import asyncio
import sys
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from app import agent


@pytest.mark.parametrize("content,expected", [
    ('{"action":"NONE"}', '{"action":"NONE"}'),
    ([{"type":"thinking","thinking":"private reasoning"},{"type":"text","text":"final"}], "final"),
    ([SimpleNamespace(type="thinking",thinking="private reasoning"),SimpleNamespace(type="text",text="final")], "final"),
    ([{"type":"text","text":"one"},SimpleNamespace(type="text",text="two")], "onetwo"),
    ([], ""),
])
def test_text_of(content, expected):
    assert agent.text_of(content) == expected


def test_empty_list_is_invalid_decision():
    with pytest.raises(ValidationError):
        agent.Decision.model_validate_json(agent.text_of([]))


@pytest.fixture
def response_content(monkeypatch):
    captured = {}
    def install(content):
        class Client:
            def __init__(self, **kwargs):
                self.chat = SimpleNamespace(complete=self.complete)
            def complete(self, **kwargs):
                captured["request"] = kwargs
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                                       usage=SimpleNamespace(prompt_tokens=5, completion_tokens=7))
        monkeypatch.setitem(sys.modules, "mistralai.client", SimpleNamespace(Mistral=Client))
        monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(
            mistral_api_key="private-test-key", mistral_model="mistral-large-4-0"))
        monkeypatch.setattr(agent.langfuse, "update_current_generation", lambda **kw: captured.update(generation=kw))
        return captured
    return install


def test_large4_thinking_is_not_returned_logged_or_stored(response_content, caplog):
    answer='{"interference_detected":true,"suggested_type":"unknown","type_confidence":0.3,"action":"ALT_HOLD","rationale":"Evidence warrants operator review."}'
    captured=response_content([SimpleNamespace(type="thinking",thinking="private reasoning"),
                               {"type":"text","text":answer}])
    decision,error=agent.decide({"scenario_id":"2.1.1"},mode="mistral")
    assert error is None and decision.action == "ALT_HOLD"
    assert captured["request"]["model"] == "mistral-large-4-0"
    assert captured["request"]["reasoning_effort"] == "low"
    assert captured["request"]["messages"][0]["content"] == agent.SYSTEM
    assert captured["generation"]["output"] == answer
    assert "private reasoning" not in caplog.text


def test_empty_response_records_error_and_never_creates_proposal(response_content, monkeypatch):
    from app import engine as eng
    response_content([])
    events=[]
    store=SimpleNamespace(create=lambda **kw: pytest.fail("invalid output must not create proposal"))
    engine=eng.Engine(store)
    engine.s=SimpleNamespace(agent_mode="mistral")
    run=SimpleNamespace(run_id="run-invalid",status="running")
    engine.run=run
    monkeypatch.setattr(engine,"_evidence",lambda *_:{"scenario_id":"2.1.1","trigger":"forecast"})
    monkeypatch.setattr(eng.db,"log_event",lambda run_id,pid,event,*args,**kw:events.append(event))
    monkeypatch.setattr(eng.bus,"publish",lambda *args:None)
    asyncio.run(engine._propose(run,{}))
    assert events == ["agent_error"]
