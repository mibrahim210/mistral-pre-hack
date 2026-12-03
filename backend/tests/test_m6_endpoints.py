"""Tests for M6 read-only endpoints (/backtest, /backtest/{id}/series, /runs/{id}/record, /readonly/snapshot, /health)."""
import os
import sys
import tempfile

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("AGENT_MODE", "stub")
os.environ.setdefault("DRONE_MODE", "fake")
os.environ.setdefault("OPERATOR_TOKEN", "t")
os.environ.setdefault("SQLITE_PATH", os.path.join(tempfile.mkdtemp(), "m6.db"))

from app import db, main  # noqa: E402


def test_backtest_endpoint():
    data = main.backtest()
    assert data["frozen_before_holdout"]["threshold_dbhz"] == 22.0
    assert data["frozen_before_holdout"]["context_s"] == 600
    assert data["frozen_before_holdout"]["horizon_s"] == 60
    assert len(data["notes"]) == 4
    rows = data["rows"]
    assert len(rows) == 8
    holdout = [r for r in rows if r["split"] == "holdout"]
    assert {r["scenario"] for r in holdout} == {"2.1.2", "3.3.1"}
    assert all(r["profile"] in ("REVIEW", "WATCH (dropped)") for r in rows)


def test_backtest_series_and_404(monkeypatch):
    def fake_query(sql, params=None):
        p = params or {}
        if "FROM scenarios" in sql:
            return [{"scenario_id": "2.1.2"}] if p.get("s") == "2.1.2" else []
        if "FROM gnss_telemetry" in sql:
            assert p["b"] == 5
            return [
                {"t": "2025-09-17 08:20:00", "cn0": 35.5, "sats": 18.0, "no_obs": 0},
                {"t": "2025-09-17 08:20:05", "cn0": float("nan"), "sats": None, "no_obs": 5},
            ]
        raise AssertionError(sql)

    monkeypatch.setattr(db, "query", fake_query)
    series = main.backtest_series("2.1.2", bucket_s=5)
    assert series == [
        {"t": "2025-09-17 08:20:00", "cn0": 35.5, "sats": 18.0, "no_obs": 0},
        {"t": "2025-09-17 08:20:05", "cn0": None, "sats": None, "no_obs": 5},
    ]
    with pytest.raises(HTTPException) as exc:
        main.backtest_series("unknown-scenario", bucket_s=5)
    assert exc.value.status_code == 404


def test_run_record_and_404(monkeypatch):
    def fake_query(sql, params=None):
        p = params or {}
        if "FROM runs" in sql:
            if p.get("r") != "run-1":
                return []
            return [{"run_id": "run-1", "scenario_id": "2.1.1", "speed": 10.0,
                     "settings": '{"threshold": 22.0}'}]
        if "FROM forecasts" in sql:
            return [{"count": 42, "median_latency_ms": 185.5}]
        if "FROM action_events" in sql:
            return [{"run_id": "run-1", "proposal_id": "", "event": "run_started",
                     "actor": "operator", "wall_ts": "2026-12-02 18:00:00.000",
                     "recorded_ts": None, "trace_id": "", "detail": '{"speed": 10.0}'}]
        raise AssertionError(sql)

    monkeypatch.setattr(db, "query", fake_query)
    monkeypatch.setattr(main.store, "list", lambda run_id=None: [{"id": "prop-1", "run_id": run_id}])
    rec = main.run_record("run-1")
    assert rec["run"]["run_id"] == "run-1"
    assert rec["run"]["settings"] == {"threshold": 22.0}
    assert rec["forecast_summary"] == {"count": 42, "median_latency_ms": 185.5}
    assert rec["events"][0]["detail"] == {"speed": 10.0}
    assert rec["proposals"] == [{"id": "prop-1", "run_id": "run-1"}]
    assert "real" in rec["provenance"] and "simulated" in rec["provenance"]
    assert rec["settings"] is None
    assert rec["run_config"] is None
    assert rec["provenance"]["drone_mode"] is None
    assert rec["provenance"]["agent_mode"] is None

    with pytest.raises(HTTPException) as exc:
        main.run_record("missing-run")
    assert exc.value.status_code == 404


def test_health_and_snapshot(monkeypatch):
    monkeypatch.setattr(db, "query", lambda sql, params=None: [{"ok": 1}])
    monkeypatch.setenv("LANGFUSE_PROJECT_ID", "proj-123")
    monkeypatch.setattr(main.s, "langfuse_public_key", "pk-test")
    monkeypatch.setattr(main.s, "langfuse_secret_key", "sk-test")
    h = main.health()
    assert h["operator_token_configured"] is bool(main.s.operator_token)
    assert h["langfuse_trace_url"].endswith("/project/proj-123/traces/{trace_id}")

    monkeypatch.delenv("LANGFUSE_PROJECT_ID", raising=False)
    h2 = main.health()
    assert h2["langfuse_trace_url"] is None

    monkeypatch.setattr(main.engine, "run", None)
    snap = main.snapshot()
    assert len(snap["backtest_holdout"]) == 4
    assert {r["scenario"] for r in snap["backtest_holdout"]} == {"2.1.2", "3.3.1"}
    assert len(snap["backtest_notes"]) == 4


def test_start_records_configuration_after_engine_start(monkeypatch):
    import asyncio
    calls = []

    class Run:
        run_id = "run-recorded"

        def summary(self):
            return {"run_id": self.run_id}

    async def start(*args):
        calls.append("started")
        return Run()

    def log(run_id, pid, event, actor, detail):
        assert calls == ["started"]
        assert (run_id, pid, event, actor) == ("run-recorded", "", "run_config", "system")
        assert detail["settings"] == main.health()["settings"]
        assert detail["drone_mode"] == main.s.drone_mode
        assert detail["agent_mode"] == main.s.agent_mode
        assert detail["timestral_model"] == main.s.timestral_model
        assert detail["allowed_actions"] == sorted(main.s.allowed)
        assert not any("token" in key.lower() or "secret" in key.lower() for key in detail)
        calls.append("recorded")

    monkeypatch.setattr(main.engine, "start", start)
    monkeypatch.setattr(db, "log_event", log)
    monkeypatch.setattr(db, "query", lambda *args: [{"ok": 1}])
    assert asyncio.run(main.start_run(main.RunReq(scenario_id="2.1.1"))) == {"run_id": "run-recorded"}
    assert calls == ["started", "recorded"]


def test_record_uses_run_configuration_after_settings_change(monkeypatch):
    import json
    recorded = {"settings": {**main._health_settings(), "threshold_dbhz": 19.5},
                "drone_mode": "fake", "agent_mode": "stub",
                "timestral_model": "recorded-model", "allowed_actions": ["LAND"],
                "trace_url": "https://example.test/recorded/{trace_id}"}

    def query(sql, params=None):
        if "FROM runs" in sql:
            return [{"run_id": "historic", "settings": "{}"}]
        if "FROM forecasts" in sql:
            return [{"count": 0, "median_latency_ms": float("nan")}]
        if "FROM action_events" in sql:
            return [{"event": "run_config", "detail": json.dumps(recorded)}]
        raise AssertionError(sql)

    monkeypatch.setattr(db, "query", query)
    monkeypatch.setattr(main.store, "list", lambda *_: [])
    monkeypatch.setattr(main.s, "review_threshold_dbhz", 27.0)
    monkeypatch.setattr(main.s, "drone_mode", "bridge")
    monkeypatch.setattr(main.s, "agent_mode", "mistral")
    rec = main.run_record("historic")
    assert rec["settings"] == recorded["settings"]
    assert rec["run_config"] == recorded
    assert rec["provenance"]["drone_mode"] == "fake"
    assert rec["provenance"]["agent_mode"] == "stub"
    assert rec["trace_url"] == recorded["trace_url"]
