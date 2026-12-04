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


def _make_engine_for_draft(monkeypatch, delay_s=0.0):
    created = []
    events = []
    discarded = []
    bus_msgs = []
    dec = agent.Decision.model_validate_json(VALID_JSON)

    class FakeStore:
        def create(self, **kw):
            p = {"id": f"prop-{len(created)+1}", **kw}
            created.append(p)
            return p

    engine = eng.Engine(FakeStore())
    engine.s = SimpleNamespace(
        agent_mode="mistral",
        review_threshold_dbhz=22.0,
        proposal_ttl_s=30,
        vehicle_id="drone1",
        early_draft_enabled=True,
        agent_early_draft="on",
    )
    t0 = datetime(2025, 9, 17, 8, 20, 25, tzinfo=timezone.utc)
    from app.alerts import AlertMonitor
    run = eng.Run(
        run_id="run-draft",
        scenario_id="2.1.2",
        speed=1.0,
        replay_start=t0 - timedelta(seconds=120),
        replay_end=t0 + timedelta(seconds=120),
        window_start=t0 + timedelta(seconds=26),
        cutoff=t0,
        monitor=AlertMonitor(threshold=22.0),
        latest_forecast={"q10_min": 18.0, "cutoff": t0},
        latest_obs={"avg_cn0": 24.0, "sat_count": 10},
    )
    engine.run = run

    def fake_propose_traced(run_id, evidence):
        if delay_s > 0:
            time.sleep(delay_s)
        return dec, None, "trace-123", {"hedge_fired": False, "winner": "primary"}

    monkeypatch.setattr(engine, "_propose_traced", fake_propose_traced)
    monkeypatch.setattr(engine, "_evidence", lambda r, ev: {
        "run_id": r.run_id, "scenario_id": r.scenario_id, "episode": ev["episode"],
        "trigger": ev["reason"], "evidence_cutoff": r.cutoff, "forecast": r.latest_forecast,
    })
    monkeypatch.setattr(eng.db, "log_event", lambda run_id, pid, event, actor, detail, **kw: events.append((event, detail)))
    monkeypatch.setattr(eng.bus, "publish", lambda topic, payload: bus_msgs.append((topic, payload)))
    orig_discard = engine._record_draft_discarded
    monkeypatch.setattr(engine, "_record_draft_discarded", lambda *a, **kw: (discarded.append(a), orig_discard(*a, **kw)))
    return engine, run, t0, created, events, discarded, bus_msgs


def test_step4_early_draft_confirmed_publishes_at_alert_time(monkeypatch):
    engine, run, t0, created, events, discarded, _ = _make_engine_for_draft(monkeypatch, delay_s=0.0)

    async def scenario():
        # 1st breaching forecast -> starts internal draft, NO alert, NO proposal
        evs1 = run.monitor.on_forecast(t0, 18.0)
        assert evs1 == []
        engine._start_early_draft(run, t0)
        await asyncio.sleep(0.05)  # draft completes internally before 2nd forecast
        assert created == []
        assert [e[0] for e in events] == []

        # 2nd consecutive breaching forecast -> alert raised, draft published immediately with confirming forecast
        t1 = t0 + timedelta(seconds=5)
        run.cutoff = t1
        run.latest_forecast = {"q10_min": 17.5, "cutoff": t1}
        evs2 = run.monitor.on_forecast(t1, 17.5)
        assert len(evs2) == 1 and evs2[0]["kind"] == "alert_raised"
        await engine._propose(run, evs2[0])

    asyncio.run(scenario())
    assert len(created) == 1
    assert created[0]["evidence"]["evidence_cutoff"] == t0 + timedelta(seconds=5)
    assert created[0]["evidence"]["forecast"]["q10_min"] == 17.5
    assert created[0]["evidence"]["early_draft_used"] is True
    assert discarded == []
    assert any(e[0] == "proposed" and e[1]["early_draft_used"] is True for e in events)


def test_step4_early_draft_not_confirmed_discards_silently(monkeypatch):
    engine, run, t0, created, events, discarded, bus_msgs = _make_engine_for_draft(monkeypatch, delay_s=0.0)

    async def scenario():
        # 1st breaching forecast starts draft
        assert run.monitor.on_forecast(t0, 18.0) == []
        engine._start_early_draft(run, t0)
        await asyncio.sleep(0.05)
        # Next forecast does NOT breach -> discard draft
        t1 = t0 + timedelta(seconds=5)
        assert run.monitor.on_forecast(t1, 30.0) == []
        engine._discard_early_draft(run, reason="next_forecast_did_not_confirm")

    asyncio.run(scenario())
    assert created == []
    assert events == []
    assert bus_msgs == []
    assert len(discarded) == 1 and discarded[0][3] == "next_forecast_did_not_confirm"


def test_step4_early_draft_alert_before_draft_ready_publishes_on_completion(monkeypatch):
    engine, run, t0, created, events, discarded, _ = _make_engine_for_draft(monkeypatch, delay_s=0.15)

    async def scenario():
        assert run.monitor.on_forecast(t0, 18.0) == []
        engine._start_early_draft(run, t0)
        # Alert arrives while draft is still in flight
        t1 = t0 + timedelta(seconds=5)
        run.cutoff = t1
        run.latest_forecast = {"q10_min": 16.0, "cutoff": t1}
        evs2 = run.monitor.on_forecast(t1, 16.0)
        assert len(evs2) == 1 and evs2[0]["kind"] == "alert_raised"
        assert not run._draft_task.done()
        await engine._propose(run, evs2[0])

    asyncio.run(scenario())
    assert len(created) == 1
    assert created[0]["evidence"]["early_draft_used"] is True
    assert created[0]["evidence"]["forecast"]["q10_min"] == 16.0
    assert discarded == []
