"""SIEVAXIS Forewarn API: replay, forecast, propose, human approval, execute, audit."""
import asyncio
import json
import logging
import math
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from . import agent, db, drone
from .bus import bus
from .config import get_settings
from .copilot import stream_answer
from .engine import Engine
from .executor import Refused, execute
from .store import ProposalStore
from .tracing import langfuse

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("forewarn")

s = get_settings()
store = ProposalStore(s.sqlite_path)
engine = Engine(store)


async def _loop_watchdog():
    """100 ms asyncio loop ticker: logs any event-loop stall > 500 ms."""
    prev = time.perf_counter()
    while True:
        await asyncio.sleep(0.1)
        now = time.perf_counter()
        gap_ms = (now - prev) * 1000.0
        prev = now
        if gap_ms > 500.0:
            log.warning("event_loop_gap_ms=%.1f", gap_ms)


async def _expiry_loop():
    while True:
        await asyncio.sleep(1)
        try:
            for pid in store.expire_stale():
                p = store.get(pid)
                await asyncio.to_thread(
                    db.log_event, p["run_id"], pid, "expired", "system", {"why": "time-to-live passed"}
                )
                bus.publish("proposal", p)
        except Exception:
            log.exception("expiry loop")


async def _warmup_mistral(trigger: str) -> None:
    cfg = get_settings()
    if cfg.agent_mode != "mistral" or not cfg.mistral_api_key:
        return
    t0 = time.perf_counter()
    try:
        def _do():
            client = agent._get_mistral_client(cfg.mistral_api_key)
            client.models.list()

        await asyncio.to_thread(_do)
        log.info("mistral warmup (%s) ok in %.1f ms", trigger, (time.perf_counter() - t0) * 1000.0)
    except Exception as exc:
        log.warning("mistral warmup (%s) failed in %.1f ms: %s", trigger, (time.perf_counter() - t0) * 1000.0, exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_expiry_loop())
    watchdog = asyncio.create_task(_loop_watchdog())
    warmup = asyncio.create_task(_warmup_mistral("startup"))
    yield
    warmup.cancel()
    watchdog.cancel()
    task.cancel()
    await engine.stop("shutdown")
    langfuse.flush()


app = FastAPI(title="SIEVAXIS Forewarn", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _operator(token: str | None, name: str | None) -> str:
    if not s.operator_token or token != s.operator_token:
        raise HTTPException(401, "operator token required")
    if not name or not name.strip():
        raise HTTPException(400, "X-Operator-Name required")
    return name.strip()[:64]


# ------------------------------------------------------------------ status
_BACKTEST_PATH = Path(__file__).with_name("backtest_results.json")


def _backtest_data() -> dict:
    return json.loads(_BACKTEST_PATH.read_text(encoding="utf-8"))


def _langfuse_trace_url() -> str | None:
    pid = os.environ.get("LANGFUSE_PROJECT_ID", "").strip()
    if pid and s.langfuse_public_key and s.langfuse_secret_key:
        return f"{s.langfuse_host.rstrip('/')}/project/{pid}/traces/{{trace_id}}"
    return None


def _health_settings() -> dict:
    return {"context_s": s.forecast_context_s, "horizon_s": s.forecast_horizon_s,
            "step_s": s.forecast_step_s, "threshold_dbhz": s.review_threshold_dbhz,
            "ttl_s": s.proposal_ttl_s, "model": s.timestral_model,
            "forecast_consecutive": 2, "signal_loss_s": s.signal_loss_s,
            "clear_sats_fraction": s.clear_sats_fraction,
            "capture_cn0_margin_db": s.capture_cn0_margin_db,
            "capture_max_sats": s.capture_max_sats, "capture_min_s": s.capture_min_s}


@app.get("/health")
def health():
    try:
        db.query("SELECT 1 AS ok")
        ch = True
    except Exception as exc:
        ch = str(exc)
    return {"ok": True, "clickhouse": ch, "agent_mode": s.agent_mode, "drone_mode": s.drone_mode,
            "langfuse": bool(s.langfuse_public_key), "langfuse_trace_url": _langfuse_trace_url(),
            "operator_token_configured": bool(s.operator_token),
            "allowed_actions": sorted(s.allowed),
            "settings": _health_settings()}


@app.get("/backtest")
def backtest():
    return _backtest_data()


@app.get("/backtest/{scenario_id}/series")
def backtest_series(scenario_id: str, bucket_s: int = 5):
    sc = db.query("SELECT scenario_id FROM scenarios WHERE scenario_id = {s:String}",
                  {"s": scenario_id})
    if not sc:
        raise HTTPException(404, f"unknown scenario {scenario_id}")
    b = max(1, min(int(bucket_s), 300))
    rows = db.query(
        "SELECT toStartOfInterval(ts, toIntervalSecond({b:UInt32})) AS t,"
        " avg(avg_cn0) AS cn0, avg(sat_count) AS sats, sum(no_obs) AS no_obs"
        " FROM gnss_telemetry WHERE scenario_id = {s:String}"
        " GROUP BY t ORDER BY t",
        {"s": scenario_id, "b": b},
    )
    out = []
    for r in rows:
        cn0 = r.get("cn0")
        sats = r.get("sats")
        out.append({
            "t": str(r["t"]),
            "cn0": None if cn0 is None or (isinstance(cn0, float) and not math.isfinite(cn0)) else float(cn0),
            "sats": None if sats is None or (isinstance(sats, float) and not math.isfinite(sats)) else float(sats),
            "no_obs": int(r.get("no_obs") or 0),
        })
    return out


@app.get("/scenarios")
def scenarios():
    return db.query(
        "SELECT s.scenario_id AS scenario_id, s.attack_type AS attack_type, s.split AS split,"
        " s.window_start AS window_start, s.window_end AS window_end, s.drift_start AS drift_start,"
        " s.note AS note, min(t.ts) AS data_start, max(t.ts) AS data_end, count() AS rows"
        " FROM scenarios s LEFT JOIN gnss_telemetry t ON t.scenario_id = s.scenario_id"
        " GROUP BY scenario_id, attack_type, split, window_start, window_end, drift_start, note ORDER BY scenario_id")


# ------------------------------------------------------------------ runs
class RunReq(BaseModel):
    scenario_id: str
    speed: float = 1.0
    start: str | None = None
    end: str | None = None


@app.post("/runs")
async def start_run(req: RunReq):
    try:
        run = await engine.start(req.scenario_id, req.speed, req.start, req.end)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    db.log_event(run.run_id, "", "run_config", "system", {
        "settings": _health_settings(), "drone_mode": s.drone_mode,
        "agent_mode": s.agent_mode, "mistral_model": s.mistral_model,
        "timestral_model": s.timestral_model, "drift_start": getattr(run, "drift_start", None),
        "allowed_actions": sorted(s.allowed), "trace_url": _langfuse_trace_url(),
    })
    asyncio.create_task(_warmup_mistral("start_run"))
    return run.summary()


@app.post("/runs/{run_id}/stop")
async def stop_run(run_id: str):
    if not engine.run or engine.run.run_id != run_id:
        raise HTTPException(404, "not the current run")
    await engine.stop("stopped")
    return engine.run.summary()


@app.get("/runs/current")
def current_run():
    return engine.run.summary() if engine.run else None


@app.get("/runs")
def runs():
    return db.query("SELECT * FROM runs ORDER BY started_wall DESC LIMIT 50")


@app.get("/runs/{run_id}/events")
def run_events(run_id: str):
    """Assurance record: append-only events from ClickHouse, oldest first."""
    rows = db.query("SELECT * FROM action_events WHERE run_id = {r:String} ORDER BY wall_ts",
                    {"r": run_id})
    for r in rows:
        try:
            r["detail"] = json.loads(r["detail"])
        except Exception:
            pass
    return rows


@app.get("/runs/{run_id}/record")
def run_record(run_id: str):
    rows = db.query("SELECT * FROM runs WHERE run_id = {r:String} LIMIT 1", {"r": run_id})
    if not rows:
        raise HTTPException(404, f"unknown run {run_id}")
    run_row = dict(rows[0])
    try:
        if isinstance(run_row.get("settings"), str):
            run_row["settings"] = json.loads(run_row["settings"])
    except Exception:
        pass
    fsum = db.query(
        "SELECT count() AS count, quantileExact(0.5)(latency_ms) AS median_latency_ms"
        " FROM forecasts WHERE run_id = {r:String} AND step = 1",
        {"r": run_id},
    )
    f_count = int(fsum[0]["count"]) if fsum else 0
    f_med = fsum[0]["median_latency_ms"] if fsum and f_count > 0 else None
    if isinstance(f_med, float) and not math.isfinite(f_med):
        f_med = None
    events = run_events(run_id)
    recorded = next((e["detail"] for e in events
                     if e["event"] == "run_config" and isinstance(e["detail"], dict)), None)
    return {
        "run": run_row,
        "settings": recorded.get("settings") if recorded else None,
        "run_config": recorded,
        "forecast_summary": {"count": f_count, "median_latency_ms": float(f_med) if f_med is not None else None},
        "events": events,
        "proposals": store.list(run_id),
        "generated_wall": time.time(),
        "trace_url": recorded.get("trace_url") if recorded else None,
        "provenance": {
            "real": "Jammertest 2025 receiver C/N0 and satellite counts (RINEX 1 Hz), attack windows from the test plan.",
            "simulated": "Drone, corridor, and GPS-glitch disturbance (ArduPilot SITL + AirSim in bridge mode; acknowledgements simulated in fake mode).",
            "drone_mode": recorded.get("drone_mode") if recorded else None,
            "agent_mode": recorded.get("agent_mode") if recorded else None,
        },
    }


@app.get("/runs/{run_id}/telemetry")
def run_telemetry(run_id: str, last_s: int = 900):
    return db.query(
        "SELECT ts, avg_cn0, min_cn0, cn0_std, sat_count, no_obs, gap FROM gnss_live"
        " WHERE run_id = {r:String} ORDER BY ts DESC LIMIT {n:UInt32}", {"r": run_id, "n": last_s})[::-1]


@app.get("/runs/{run_id}/forecasts")
def run_forecasts(run_id: str, last: int = 1):
    """Latest N forecast curves (q10/q50/q90 per step) for the run."""
    return db.query(
        "SELECT cutoff_ts, step, target_ts, q10, q50, q90, latency_ms FROM forecasts"
        " WHERE run_id = {r:String} AND cutoff_ts IN (SELECT DISTINCT cutoff_ts FROM forecasts"
        " WHERE run_id = {r:String} ORDER BY cutoff_ts DESC LIMIT {n:UInt32})"
        " ORDER BY cutoff_ts, step", {"r": run_id, "n": last})


# ------------------------------------------------------------------ proposals
@app.get("/proposals")
def proposals(run_id: str | None = None):
    return store.list(run_id or (engine.run.run_id if engine.run else None))


@app.get("/proposals/{pid}")
def proposal(pid: str):
    p = store.get(pid)
    if not p:
        raise HTTPException(404, "unknown proposal")
    return p


def _decided(pid: str, approve: bool, op: str):
    p = store.get(pid)
    if not p:
        raise HTTPException(404, "unknown proposal")
    if not store.decide(pid, approve, op):
        cur = store.get(pid)
        if cur["state"] == "expired":
            db.log_event(p["run_id"], pid, "expired", "system", {"why": "decision after time-to-live"})
            bus.publish("proposal", cur)
            raise HTTPException(410, "stale evidence: time-to-live passed")
        raise HTTPException(409, f"already {cur['state']}")
    event = "approved" if approve else "rejected"
    db.log_event(p["run_id"], pid, event, op, {"action": p["action"]}, trace_id=p["trace_id"])
    try:
        langfuse.create_score(trace_id=p["trace_id"], name="human_decision",
                              value=1 if approve else 0, comment=f"{event} by {op}")
    except Exception:
        pass
    bus.publish("proposal", store.get(pid))


@app.post("/proposals/{pid}/approve")
async def approve(pid: str, x_operator_token: str | None = Header(None),
                  x_operator_name: str | None = Header(None)):
    op = _operator(x_operator_token, x_operator_name)
    _decided(pid, True, op)
    try:
        return await execute(engine, pid, op)
    except Refused as exc:
        raise HTTPException(exc.status, exc.reason)


@app.post("/proposals/{pid}/reject")
def reject(pid: str, x_operator_token: str | None = Header(None),
           x_operator_name: str | None = Header(None)):
    op = _operator(x_operator_token, x_operator_name)
    _decided(pid, False, op)
    return store.get(pid)


@app.post("/proposals/{pid}/override-land")
async def override_land(pid: str, x_operator_token: str | None = Header(None),
                        x_operator_name: str | None = Header(None)):
    """Operator rejects the agent's action and chooses LAND instead (recorded as an override)."""
    op = _operator(x_operator_token, x_operator_name)
    p = store.get(pid)
    if not p:
        raise HTTPException(404, "unknown proposal")
    _decided(pid, False, op)
    child = store.create(run_id=p["run_id"], vehicle_id=p["vehicle_id"], episode=p["episode"],
                         action="LAND", ttl_s=s.proposal_ttl_s, evidence=p["evidence"],
                         origin="operator_override", parent_id=pid,
                         rationale=f"Operator override of {pid} by {op}", trace_id=p["trace_id"],
                         state="approved", decided_by=op)
    db.log_event(p["run_id"], child["id"], "operator_override", op, {"parent": pid, "action": "LAND"},
                 trace_id=p["trace_id"])
    bus.publish("proposal", child)
    try:
        return await execute(engine, child["id"], op)
    except Refused as exc:
        raise HTTPException(exc.status, exc.reason)


# ------------------------------------------------------------------ drone + read-only data
@app.get("/drone/state")
async def drone_state():
    return await drone.state()


async def _proxy_camera(name: str, with_meta: bool):
    cfg = get_settings()
    if cfg.drone_mode == "fake":
        raise HTTPException(404, "no simulator in fake mode")
    if name not in ("overview", "chase", "front"):
        raise HTTPException(404, f"unknown camera {name}")
    suffix = f"/camera/{name}/frame" if with_meta else f"/camera/{name}"
    url = cfg.drone_bridge_url.rstrip("/") + suffix
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(url, headers={"X-Bridge-Token": cfg.bridge_token})
    except Exception as exc:
        raise HTTPException(503, f"bridge camera unavailable ({type(exc).__name__})")
    if r.status_code == 404:
        raise HTTPException(404, f"unknown camera {name}")
    if r.status_code >= 400:
        raise HTTPException(503, f"bridge camera unavailable (HTTP {r.status_code})")
    headers = {"Cache-Control": "no-store"}
    if with_meta and "x-frame-meta" in r.headers:
        headers["X-Frame-Meta"] = r.headers["x-frame-meta"]
        headers["Access-Control-Expose-Headers"] = "X-Frame-Meta"
    return Response(content=r.content, media_type="image/png", headers=headers)


@app.get("/drone/camera/{name}")
async def drone_camera(name: str):
    return await _proxy_camera(name, with_meta=False)


@app.get("/drone/camera/{name}/frame")
async def drone_camera_frame(name: str):
    return await _proxy_camera(name, with_meta=True)


@app.get("/readonly/snapshot")
def snapshot():
    run = engine.run
    bt = _backtest_data()
    out = {
        "run": run.summary() if run else None,
        "latest_run": None,
        "proposals": [],
        "events": [],
        "backtest_holdout": [r for r in bt["rows"] if r.get("split") == "holdout"],
        "backtest_notes": bt["notes"],
    }
    if run:
        out["proposals"] = store.list(run.run_id)[:10]
        out["events"] = run_events(run.run_id)[-40:]
    else:
        try:
            recent = db.query("SELECT * FROM runs ORDER BY started_wall DESC LIMIT 1")
            if recent:
                lr = dict(recent[0])
                out["latest_run"] = lr
                out["proposals"] = store.list(lr["run_id"])[:10]
                out["events"] = run_events(lr["run_id"])[-40:]
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ copilot
class CopilotReq(BaseModel):
    question: str
    history: list[dict] = []


@app.post("/copilot")
def copilot(req: CopilotReq):
    state, chunks, close = stream_answer(req.question, req.history, snapshot())

    def gen():
        try:
            yield from chunks
        finally:
            close()

    return StreamingResponse(
        gen(), status_code=200 if state["ok"] else 503,
        media_type="text/plain; charset=utf-8",
        headers={"X-Copilot-Backend": state["backend"],
                 "Access-Control-Expose-Headers": "X-Copilot-Backend"},
    )


# ------------------------------------------------------------------ live stream
@app.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    q = bus.subscribe()
    try:
        await sock.send_text(json.dumps({"type": "run", "data": engine.run.summary() if engine.run else None},
                                        default=str))
        while True:
            msg = await q.get()
            await sock.send_text(msg)
    except WebSocketDisconnect:
        pass
    finally:
        bus.unsubscribe(q)
