"""SIEVAXIS Forewarn API: replay, forecast, propose, human approval, execute, audit."""
import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import db, drone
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


async def _expiry_loop():
    while True:
        await asyncio.sleep(1)
        try:
            for pid in store.expire_stale():
                p = store.get(pid)
                db.log_event(p["run_id"], pid, "expired", "system", {"why": "time-to-live passed"})
                bus.publish("proposal", p)
        except Exception:
            log.exception("expiry loop")


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_expiry_loop())
    yield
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
@app.get("/health")
def health():
    try:
        db.query("SELECT 1 AS ok")
        ch = True
    except Exception as exc:
        ch = str(exc)
    return {"ok": True, "clickhouse": ch, "agent_mode": s.agent_mode, "drone_mode": s.drone_mode,
            "langfuse": bool(s.langfuse_public_key), "allowed_actions": sorted(s.allowed),
            "settings": {"context_s": s.forecast_context_s, "horizon_s": s.forecast_horizon_s,
                         "step_s": s.forecast_step_s, "threshold_dbhz": s.review_threshold_dbhz,
                         "ttl_s": s.proposal_ttl_s, "model": s.timestral_model}}


@app.get("/scenarios")
def scenarios():
    return db.query(
        "SELECT s.scenario_id AS scenario_id, s.attack_type AS attack_type, s.split AS split,"
        " s.window_start AS window_start, s.window_end AS window_end, s.note AS note,"
        " min(t.ts) AS data_start, max(t.ts) AS data_end, count() AS rows"
        " FROM scenarios s LEFT JOIN gnss_telemetry t ON t.scenario_id = s.scenario_id"
        " GROUP BY scenario_id, attack_type, split, window_start, window_end, note ORDER BY scenario_id")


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


@app.get("/readonly/snapshot")
def snapshot():
    run = engine.run
    out = {"run": run.summary() if run else None, "proposals": [], "events": []}
    if run:
        out["proposals"] = store.list(run.run_id)[:10]
        out["events"] = run_events(run.run_id)[-40:]
    return out


# ------------------------------------------------------------------ copilot
class CopilotReq(BaseModel):
    question: str
    history: list[dict] = []


@app.post("/copilot")
def copilot(req: CopilotReq):
    snap = snapshot()

    def gen():
        try:
            yield from stream_answer(req.question, req.history, snap)
        except Exception as exc:
            yield f"\n[copilot unavailable: {exc}]"
    return StreamingResponse(gen(), media_type="text/plain; charset=utf-8")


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
