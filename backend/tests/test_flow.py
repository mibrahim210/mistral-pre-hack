"""End-to-end flow with ClickHouse, Timestral and Mistral replaced by in-memory fakes:
replay -> forecast -> alert -> stub agent proposal -> approve -> fake drone -> mode_observed."""
import asyncio
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.update(AGENT_MODE="stub", DRONE_MODE="fake", OPERATOR_TOKEN="t",
                  SQLITE_PATH=os.path.join(tempfile.mkdtemp(), "a.db"), FORECAST_CONTEXT_S="120")

from app import db, engine as eng, executor  # noqa: E402
from app.store import ProposalStore  # noqa: E402

T0 = datetime(2025, 9, 1, 7, 0)
N = 300
TELEM = [{"ts": T0 + timedelta(seconds=i), "avg_cn0": 42.0 if i < 200 else max(10.0, 42 - (i - 200)),
          "min_cn0": 30.0, "cn0_std": 3.0, "sat_count": 12.0, "no_obs": 0, "gap": 0} for i in range(N)]
LIVE, EVENTS = [], []


def fake_query(sql, params=None):
    p = params or {}
    if "FROM scenarios" in sql:
        return [{"scenario_id": "syn", "window_start": T0 + timedelta(seconds=230)}]
    if "min(ts) AS a" in sql:
        return [{"a": TELEM[0]["ts"], "b": TELEM[-1]["ts"]}]
    if "FROM gnss_telemetry" in sql:
        return [dict(r) for r in TELEM]
    if "avg(avg_cn0) AS cn0_mean_60s" in sql:
        return [{"cn0_mean_60s": 30.0, "cn0_std_mean_60s": 3.0, "sats_min_60s": 12, "no_obs_s_60s": 0}]
    if "FROM gnss_live" in sql:
        a, c = p["a"], p["c"]
        return [{"ts": r[2], "avg_cn0": r[4]} for r in LIVE if a <= r[2].replace(tzinfo=None) <= c]
    raise AssertionError(sql)


def fake_insert(table, rows, columns):
    if table == "gnss_live":
        LIVE.extend(rows)


def fake_log(run_id, pid, event, actor, detail=None, recorded_ts=None, trace_id=""):
    EVENTS.append((pid, event))


def fake_forecast(name, ctx, h):
    last = float(ctx[~np.isnan(ctx)][-1])
    return {0.1: np.full(h, last - 12), 0.5: np.full(h, last - 5), 0.9: np.full(h, last)}, 1.0


db.query, db.insert, db.log_event = fake_query, fake_insert, fake_log
eng.forecast = fake_forecast


def test_full_flow():
    async def main():
        store = ProposalStore(os.environ["SQLITE_PATH"])
        e = eng.Engine(store)
        run = await e.start("syn", speed=400)
        for _ in range(400):
            await asyncio.sleep(0.01)
            if store.list(run.run_id):
                break
        props = store.list(run.run_id)
        assert props, f"no proposal; events={EVENTS[-10:]}"
        p = props[0]
        assert p["action"] == "ALT_HOLD" and p["state"] == "proposed"
        assert p["evidence"]["forecast"]["q10_min"] < 22
        assert store.decide(p["id"], True, "ibrahim")
        out = await executor.execute(e, p["id"], "ibrahim")
        assert out["state"] == "mode_observed", out
        try:
            await executor.execute(e, p["id"], "ibrahim")
            raise AssertionError("second dispatch allowed")
        except executor.Refused as exc:
            assert exc.status in (403, 409)
        await e.stop()
        names = [ev for _, ev in EVENTS]
        assert "disturbance_started" in names and "alert_raised" in names
        assert names.index("dispatching") < names.index("mode_observed")
    asyncio.run(main())


def test_capture_suspected_flow_proposes_land(monkeypatch):
    """End-to-end high-C/N0 spoofing capture (healthy q10, no signal loss) -> alert -> LAND."""
    cap_telem = [
        {
            "ts": T0 + timedelta(seconds=i),
            "avg_cn0": 42.0 if i < 65 else 50.0,
            "min_cn0": 35.0,
            "cn0_std": 0.6 if i >= 65 else 3.0,
            "sat_count": 12.0 if i < 65 else 4.0,
            "no_obs": 0,
            "gap": 0,
        }
        for i in range(140)
    ]
    cap_live, cap_events = [], []

    def cap_query(sql, params=None):
        p = params or {}
        if "FROM scenarios" in sql:
            return [{"scenario_id": "syn-capture", "window_start": T0 + timedelta(seconds=65)}]
        if "min(ts) AS a" in sql:
            return [{"a": cap_telem[0]["ts"], "b": cap_telem[-1]["ts"]}]
        if "FROM gnss_telemetry" in sql:
            return [dict(r) for r in cap_telem]
        if "avg(avg_cn0) AS cn0_mean_60s" in sql:
            return [{"cn0_mean_60s": 49.0, "cn0_std_mean_60s": 0.6, "sats_min_60s": 4.0, "no_obs_s_60s": 0.0}]
        if "FROM gnss_live" in sql:
            a, c = p["a"], p["c"]
            return [{"ts": r[2], "avg_cn0": r[4]} for r in cap_live if a <= r[2].replace(tzinfo=None) <= c]
        raise AssertionError(sql)

    def cap_insert(table, rows, columns):
        if table == "gnss_live":
            cap_live.extend(rows)

    def cap_log(run_id, pid, event, actor, detail=None, recorded_ts=None, trace_id=""):
        cap_events.append((pid, event, detail))

    monkeypatch.setattr(db, "query", cap_query)
    monkeypatch.setattr(db, "insert", cap_insert)
    monkeypatch.setattr(db, "log_event", cap_log)
    # Healthy forecast well above 22 dB-Hz so only capture_suspected can raise the alert.
    monkeypatch.setattr(
        eng,
        "forecast",
        lambda name, ctx, h: ({0.1: np.full(h, 38.0), 0.5: np.full(h, 45.0), 0.9: np.full(h, 50.0)}, 1.0),
    )

    async def main():
        store = ProposalStore(os.path.join(tempfile.mkdtemp(), "cap.db"))
        e = eng.Engine(store)
        run = await e.start("syn-capture", speed=400)
        for _ in range(400):
            await asyncio.sleep(0.01)
            if store.list(run.run_id):
                break
        props = store.list(run.run_id)
        assert props, f"no proposal; events={cap_events[-10:]}"
        p = props[0]
        assert p["action"] == "LAND" and p["state"] == "proposed"
        assert p["suggested_type"] == "spoofing"
        assert p["evidence"]["trigger"] == "capture_suspected"
        assert p["evidence"]["capture_suspected"] is True
        assert "avoid the spoofed area" in p["rationale"].lower()
        assert store.decide(p["id"], True, "ibrahim")
        out = await executor.execute(e, p["id"], "ibrahim")
        assert out["state"] == "mode_observed", out
        await e.stop()
        names = [ev for _, ev, _ in cap_events]
        assert "capture_suspected" in names and "alert_raised" in names
        raised = [detail for _, ev, detail in cap_events if ev == "alert_raised"]
        assert len(raised) == 1 and raised[0]["reason"] == "capture_suspected"

    asyncio.run(main())
