"""Verify disturbance triggers at coalesce(drift_start, window_start)."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from app import engine as eng


def _run_loop_with(window_start, drift_start, timestamps):
    triggered_at = []

    async def fake_disturbance(on, run_id, scenario_id):
        if on:
            triggered_at.append(run.cutoff)
        return {"ok": True, "simulated": True}

    store = SimpleNamespace(expire_run=lambda *_: [])
    engine = eng.Engine(store)
    run = eng.Run(
        run_id="run-drift-test",
        scenario_id="2.1.1",
        speed=1000.0,
        replay_start=timestamps[0],
        replay_end=timestamps[-1],
        window_start=window_start,
        drift_start=drift_start,
        monitor=eng.AlertMonitor(threshold=22.0),
    )
    engine.run = run
    rows = [
        {"ts": ts, "avg_cn0": 35.0, "min_cn0": 30.0, "cn0_std": 1.0,
         "sat_count": 20.0, "no_obs": 0, "gap": 0}
        for ts in timestamps
    ]

    orig_query = eng.db.query
    orig_insert = eng.db.insert
    orig_log = eng.db.log_event
    orig_dist = eng.drone.disturbance
    orig_pub = eng.bus.publish
    try:
        eng.db.query = lambda *a, **kw: rows
        eng.db.insert = lambda *a, **kw: None
        eng.db.log_event = lambda *a, **kw: None
        eng.drone.disturbance = fake_disturbance
        eng.bus.publish = lambda *a, **kw: None
        engine.s = SimpleNamespace(forecast_step_s=999)
        asyncio.run(engine._loop(run))
    finally:
        eng.db.query = orig_query
        eng.db.insert = orig_insert
        eng.db.log_event = orig_log
        eng.drone.disturbance = orig_dist
        eng.bus.publish = orig_pub

    return triggered_at, run.summary()


def test_disturbance_triggers_at_drift_start_not_window_start():
    w0 = datetime(2025, 9, 17, 7, 0, 18, tzinfo=timezone.utc)
    d0 = datetime(2025, 9, 17, 7, 15, 35, tzinfo=timezone.utc)
    ts = [
        datetime(2025, 9, 17, 7, 0, 18, tzinfo=timezone.utc),
        datetime(2025, 9, 17, 7, 15, 34, tzinfo=timezone.utc),
        datetime(2025, 9, 17, 7, 15, 35, tzinfo=timezone.utc),
        datetime(2025, 9, 17, 7, 15, 36, tzinfo=timezone.utc),
    ]
    triggered, summary = _run_loop_with(w0, d0, ts)
    assert triggered == [d0]
    assert summary["drift_start"] == d0


def test_disturbance_falls_back_to_window_start_when_drift_start_none():
    w0 = datetime(2025, 9, 17, 7, 0, 18, tzinfo=timezone.utc)
    ts = [
        datetime(2025, 9, 17, 7, 0, 17, tzinfo=timezone.utc),
        datetime(2025, 9, 17, 7, 0, 18, tzinfo=timezone.utc),
        datetime(2025, 9, 17, 7, 0, 19, tzinfo=timezone.utc),
    ]
    triggered, summary = _run_loop_with(w0, None, ts)
    assert triggered == [w0]
    assert summary["drift_start"] is None
