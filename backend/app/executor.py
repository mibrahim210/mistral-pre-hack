"""The only code path that can command the drone. Called after an operator approval."""
import logging

from . import db, drone
from .bus import bus
from .config import get_settings
from .tracing import langfuse

log = logging.getLogger("forewarn.executor")


class Refused(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


def _publish(store, pid):
    bus.publish("proposal", store.get(pid))


async def execute(engine, pid: str, operator: str) -> dict:
    s = get_settings()
    store = engine.store
    p = store.get(pid)
    run = engine.run
    if p is None:
        raise Refused(404, "unknown proposal")
    if p["state"] != "approved" or p["decided_by"] != operator:
        raise Refused(403, "this operator has not approved this proposal")
    if run is None or run.status != "running" or p["run_id"] != run.run_id:
        store.set_state(pid, {"approved"}, "expired")
        db.log_event(p["run_id"], pid, "expired", "system", {"why": "not the current run"})
        _publish(store, pid)
        raise Refused(409, "proposal belongs to another or finished run")
    if p["vehicle_id"] != s.vehicle_id:
        raise Refused(409, "wrong vehicle")
    if p["action"] not in s.allowed:
        store.set_state(pid, {"approved"}, "rejected")
        db.log_event(run.run_id, pid, "rejected", "system", {"why": "action not allowed", "action": p["action"]})
        _publish(store, pid)
        raise Refused(400, "action not allowed")
    m = run.monitor
    if not m.active or m.episode != p["episode"]:
        store.set_state(pid, {"approved"}, "expired")
        db.log_event(run.run_id, pid, "expired", "system", {"why": "alert cleared since proposal"})
        _publish(store, pid)
        raise Refused(409, "the alert that triggered this proposal has cleared")
    # Atomic claim: re-checks state, run, vehicle, allowed action and time-to-live in one UPDATE.
    if not store.claim(pid, run.run_id, s.vehicle_id, s.allowed):
        cur = store.get(pid)
        if cur["state"] == "approved":           # still approved: only freshness can have failed
            store.set_state(pid, {"approved"}, "expired")
            db.log_event(run.run_id, pid, "expired", "system", {"why": "time-to-live passed"})
            _publish(store, pid)
            raise Refused(410, "stale evidence: time-to-live passed")
        raise Refused(409, f"already {cur['state']}")

    db.log_event(run.run_id, pid, "dispatching", "system", {"action": p["action"]}, trace_id=p["trace_id"])
    _publish(store, pid)
    try:
        res = await drone.set_mode(p["action"], pid)
    except drone.DroneError as exc:
        store.set_state(pid, {"dispatching"}, "dispatch_failed")
        db.log_event(run.run_id, pid, "dispatch_failed", "system", {"error": str(exc)}, trace_id=p["trace_id"])
        _publish(store, pid)
        return store.get(pid)

    if res.get("ack_result") is None:
        final = "outcome_unknown"
    elif res["ack_result"] != 0:
        final = "ack_rejected"
    else:
        store.set_state(pid, {"dispatching"}, "ack_accepted")
        db.log_event(run.run_id, pid, "ack_accepted", "autopilot", res, trace_id=p["trace_id"])
        _publish(store, pid)
        final = "mode_observed" if res.get("observed_mode") == p["action"] else "outcome_unknown"
    store.set_state(pid, {"dispatching", "ack_accepted"}, final)
    db.log_event(run.run_id, pid, final, "autopilot", res, trace_id=p["trace_id"])
    try:
        langfuse.create_score(trace_id=p["trace_id"], name="execution_outcome",
                              value=1 if final == "mode_observed" else 0, comment=final)
    except Exception:
        pass
    _publish(store, pid)
    return store.get(pid)
