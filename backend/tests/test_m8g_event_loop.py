"""M8g Part 3 unit test: 100 ms asyncio ticker must stay responsive during slow forecast + DB I/O."""
import asyncio
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app import engine as eng
from app.alerts import AlertMonitor
from app.store import ProposalStore


def test_event_loop_ticker_responsive_during_slow_forecast_and_db(monkeypatch, tmp_path):
    store = ProposalStore(str(tmp_path / "approvals.db"))
    e = eng.Engine(store)
    t0 = datetime(2025, 9, 17, 8, 16, 20, tzinfo=timezone.utc)
    cutoff = t0 + timedelta(seconds=120)
    run = eng.Run(
        run_id="run-loop-test",
        scenario_id="2.1.2",
        speed=1.0,
        replay_start=t0,
        replay_end=t0 + timedelta(seconds=300),
        window_start=cutoff + timedelta(seconds=30),
        monitor=AlertMonitor(threshold=22.0),
    )
    e.run = run

    def slow_query(sql, params=None):
        time.sleep(0.45)
        return [{"ts": t0 + timedelta(seconds=i), "avg_cn0": 35.0} for i in range(121)]

    def slow_insert(table, rows, columns):
        time.sleep(0.35)

    def slow_forecast(model_name, ctx, horizon):
        time.sleep(0.65)
        arr = np.full(horizon, 30.0, dtype=np.float32)
        return {0.1: arr, 0.5: arr, 0.9: arr}, 650.0

    monkeypatch.setattr(eng.db, "query", slow_query)
    monkeypatch.setattr(eng.db, "insert", slow_insert)
    monkeypatch.setattr(eng, "forecast", slow_forecast)
    monkeypatch.setattr(eng.bus, "publish", lambda *a, **k: None)

    async def _run():
        gaps_ms: list[float] = []
        stop = asyncio.Event()

        async def ticker():
            prev = time.perf_counter()
            while not stop.is_set():
                await asyncio.sleep(0.1)
                now = time.perf_counter()
                gaps_ms.append((now - prev) * 1000.0)
                prev = now

        t_task = asyncio.create_task(ticker())
        await e._forecast_step(run, cutoff)
        stop.set()
        await t_task
        return gaps_ms

    gaps = asyncio.run(_run())
    assert len(gaps) >= 10
    assert max(gaps) < 300.0, f"Event loop blocked! max_gap_ms={max(gaps):.1f}"
    assert run.forecasts_made == 1
