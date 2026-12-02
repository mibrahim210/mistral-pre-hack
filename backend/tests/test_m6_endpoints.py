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
    assert rec["settings"]["threshold_dbhz"] == main.s.review_threshold_dbhz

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
