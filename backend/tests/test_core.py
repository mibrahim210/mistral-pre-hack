"""Unit tests for the safety-critical parts: alert rules and the approval store."""
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.alerts import AlertMonitor  # noqa: E402
from app.store import ProposalStore  # noqa: E402

T0 = datetime(2025, 9, 1, 7, 0, tzinfo=timezone.utc)


def warm(m, n=60, cn0=42.0, sats=12):
    for i in range(n):
        m.on_observation(T0 + timedelta(seconds=i), cn0, sats, 0)


def test_two_consecutive_breaches_raise_once():
    m = AlertMonitor(threshold=22.0)
    warm(m)
    assert m.on_forecast(T0, 21.0) == []
    ev = m.on_forecast(T0, 20.0)
    assert [e["kind"] for e in ev] == ["alert_raised"] and ev[0]["reason"] == "forecast"
    assert m.on_forecast(T0, 19.0) == []          # no second alert while active
    assert m.episode == 1


def test_single_breach_does_not_raise():
    m = AlertMonitor(threshold=22.0)
    warm(m)
    for q in (21, 30, 21, 30):
        assert m.on_forecast(T0, q) == []


def test_skipped_forecast_gives_no_event():
    m = AlertMonitor(threshold=22.0)
    warm(m)
    assert m.on_forecast(T0, None) == []


def test_signal_loss_raises():
    m = AlertMonitor(threshold=22.0, signal_loss_s=10)
    warm(m)
    kinds = []
    for i in range(12):
        kinds += [e["kind"] for e in m.on_observation(T0 + timedelta(seconds=100 + i), None, 0, 1)]
    assert kinds.count("alert_raised") == 1


def test_clear_needs_sats_back():
    m = AlertMonitor(threshold=22.0)
    warm(m)
    m.on_forecast(T0, 10); m.on_forecast(T0, 10)
    m.on_observation(T0 + timedelta(seconds=200), 40.0, 5, 0)      # sats < 80% of 12
    assert m.on_forecast(T0, 40) == [] and m.on_forecast(T0, 40) == []
    assert m.active
    m.on_observation(T0 + timedelta(seconds=201), 40.0, 11, 0)
    kinds = [e["kind"] for e in m.on_forecast(T0, 40)]
    assert "alert_cleared" in kinds and not m.active


def test_capture_flag():
    m = AlertMonitor(threshold=22.0, capture_min_s=20)
    warm(m)
    kinds = []
    for i in range(25):
        kinds += [e["kind"] for e in m.on_observation(T0 + timedelta(seconds=300 + i), 50.0, 4, 0)]
    assert "capture_suspected" in kinds and m.capture


def test_capture_suspected_raises_alert_once():
    m = AlertMonitor(threshold=22.0, capture_min_s=20)
    warm(m)
    events = []
    for i in range(25):
        events += m.on_observation(T0 + timedelta(seconds=300 + i), 50.0, 4, 0)
    raised = [e for e in events if e["kind"] == "alert_raised"]
    assert len(raised) == 1
    assert raised[0]["reason"] == "capture_suspected"
    assert m.active and m.capture and m.episode == 1
    # Alert must not clear while capture flag remains active, even with healthy forecasts.
    assert m.on_forecast(T0 + timedelta(seconds=330), 40.0) == []
    assert m.on_forecast(T0 + timedelta(seconds=335), 40.0) == []
    assert m.active
    # Once capture ends and satellites recover, alert can clear.
    end_evs = m.on_observation(T0 + timedelta(seconds=340), 42.0, 11, 0)
    assert any(e["kind"] == "capture_ended" for e in end_evs) and not m.capture
    clear_evs = m.on_forecast(T0 + timedelta(seconds=345), 40.0)
    assert any(e["kind"] == "alert_cleared" for e in clear_evs) and not m.active


def test_capture_suspected_no_duplicate_when_already_active():
    m = AlertMonitor(threshold=22.0, capture_min_s=20)
    warm(m)
    m.on_forecast(T0 + timedelta(seconds=100), 18.0)
    ev = m.on_forecast(T0 + timedelta(seconds=105), 18.0)
    assert [e["kind"] for e in ev] == ["alert_raised"] and m.episode == 1
    events = []
    for i in range(25):
        events += m.on_observation(T0 + timedelta(seconds=300 + i), 50.0, 4, 0)
    assert any(e["kind"] == "capture_suspected" for e in events)
    assert not any(e["kind"] == "alert_raised" for e in events)
    assert m.capture and m.active and m.episode == 1


def _store():
    return ProposalStore(os.path.join(tempfile.mkdtemp(), "a.db"))


def _make(st, ttl=30, action="ALT_HOLD"):
    return st.create(run_id="r1", vehicle_id="drone1", episode=1, action=action, ttl_s=ttl,
                     evidence={"x": 1}, rationale="r", suggested_type="unknown", type_confidence=0.3)


def test_approve_then_claim_once():
    st = _store(); p = _make(st)
    assert st.decide(p["id"], True, "op")
    assert not st.decide(p["id"], False, "op2")        # second decision refused
    assert st.claim(p["id"], "r1", "drone1", {"ALT_HOLD", "LAND"})
    assert not st.claim(p["id"], "r1", "drone1", {"ALT_HOLD", "LAND"})


def test_claim_checks_run_vehicle_action():
    st = _store()
    for args in (("r2", "drone1", {"ALT_HOLD"}), ("r1", "drone2", {"ALT_HOLD"}), ("r1", "drone1", {"LAND"})):
        p = _make(st); st.decide(p["id"], True, "op")
        assert not st.claim(p["id"], *args)


def test_expired_decision_refused():
    st = _store(); p = _make(st, ttl=0)
    time.sleep(0.01)
    assert not st.decide(p["id"], True, "op")
    assert st.get(p["id"])["state"] == "expired"


def test_stale_claim_refused():
    st = _store(); p = _make(st, ttl=1)
    st.decide(p["id"], True, "op")
    time.sleep(1.1)
    assert not st.claim(p["id"], "r1", "drone1", {"ALT_HOLD"})


def test_concurrent_approvals_dispatch_at_most_once():
    st = _store(); p = _make(st)
    st.decide(p["id"], True, "op")
    wins = []

    def go():
        if st.claim(p["id"], "r1", "drone1", {"ALT_HOLD"}):
            wins.append(1)
    ts = [threading.Thread(target=go) for _ in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(wins) == 1 and st.get(p["id"])["state"] == "dispatching"


def test_expire_run():
    st = _store(); a = _make(st); b = _make(st)
    st.decide(b["id"], True, "op")
    assert set(st.expire_run("r1")) == {a["id"], b["id"]}
