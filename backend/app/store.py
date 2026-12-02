"""Proposal store (SQLite). The only place that decides whether a command may be dispatched.

State machine (every proposal ends in exactly one terminal state):
  proposed -> approved | rejected* | expired*
  approved -> dispatching            (atomic claim, re-checks run, freshness, clear rule)
  dispatching -> ack_accepted | ack_rejected* | outcome_unknown* | dispatch_failed*
  ack_accepted -> mode_observed* | outcome_unknown*
  (* = terminal)
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid

TERMINAL = {"rejected", "expired", "ack_rejected", "outcome_unknown", "dispatch_failed",
            "mode_observed"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  vehicle_id TEXT NOT NULL,
  episode INTEGER NOT NULL,
  origin TEXT NOT NULL,            -- agent | operator_override
  parent_id TEXT,
  action TEXT NOT NULL,
  state TEXT NOT NULL,
  created_wall REAL NOT NULL,
  ttl_s REAL NOT NULL,
  evidence_json TEXT NOT NULL,
  rationale TEXT,
  suggested_type TEXT,
  type_confidence REAL,
  trace_id TEXT,
  decided_by TEXT,
  decided_wall REAL,
  updated_wall REAL NOT NULL
);
"""


class ProposalStore:
    def __init__(self, path: str):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def create(self, *, run_id, vehicle_id, episode, action, ttl_s, evidence, origin="agent",
               parent_id=None, rationale=None, suggested_type=None, type_confidence=None,
               trace_id="", state="proposed", decided_by=None) -> dict:
        pid = "prop-" + uuid.uuid4().hex[:10]
        now = time.time()
        with self._lock:
            self._db.execute(
                "INSERT INTO proposals (id, run_id, vehicle_id, episode, origin, parent_id, action,"
                " state, created_wall, ttl_s, evidence_json, rationale, suggested_type,"
                " type_confidence, trace_id, decided_by, decided_wall, updated_wall)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, run_id, vehicle_id, episode, origin, parent_id, action, state, now, ttl_s,
                 json.dumps(evidence, default=str), rationale, suggested_type, type_confidence,
                 trace_id, decided_by, now if decided_by else None, now))
        return self.get(pid)

    def get(self, pid: str) -> dict | None:
        row = self._db.execute("SELECT * FROM proposals WHERE id = ?", (pid,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["evidence"] = json.loads(d.pop("evidence_json"))
        d["expires_wall"] = d["created_wall"] + d["ttl_s"]
        return d

    def list(self, run_id: str | None = None) -> list[dict]:
        sql, args = "SELECT id FROM proposals", ()
        if run_id:
            sql, args = sql + " WHERE run_id = ?", (run_id,)
        rows = self._db.execute(sql + " ORDER BY created_wall DESC", args).fetchall()
        return [self.get(r["id"]) for r in rows]

    def _transition(self, pid: str, frm: set[str], to: str, extra_sql: str = "",
                    extra_args: tuple = (), **cols) -> bool:
        """Atomic compare-and-set: changes exactly one row only if its state is in `frm`."""
        sets = ", ".join(["state = ?", "updated_wall = ?"] + [f"{k} = ?" for k in cols])
        marks = ",".join("?" * len(frm))
        sql = f"UPDATE proposals SET {sets} WHERE id = ? AND state IN ({marks}) {extra_sql}"
        args = (to, time.time(), *cols.values(), pid, *frm, *extra_args)
        with self._lock:
            return self._db.execute(sql, args).rowcount == 1

    def decide(self, pid: str, approve: bool, operator: str) -> bool:
        now = time.time()
        # A decision on a proposal past its time-to-live is refused; it expires instead.
        if self._transition(pid, {"proposed"}, "expired", "AND created_wall + ttl_s < ?", (now,)):
            return False
        return self._transition(pid, {"proposed"}, "approved" if approve else "rejected",
                                "AND created_wall + ttl_s >= ?", (now,),
                                decided_by=operator, decided_wall=now)

    def claim(self, pid: str, run_id: str, vehicle_id: str, allowed: set[str]) -> bool:
        """approved -> dispatching, only if still fresh, same run/vehicle and an allowed action."""
        marks = ",".join("?" * len(allowed))
        return self._transition(
            pid, {"approved"}, "dispatching",
            f"AND run_id = ? AND vehicle_id = ? AND action IN ({marks}) AND created_wall + ttl_s >= ?",
            (run_id, vehicle_id, *sorted(allowed), time.time()))

    def set_state(self, pid: str, frm: set[str], to: str) -> bool:
        return self._transition(pid, frm, to)

    def expire_stale(self) -> list[str]:
        now = time.time()
        rows = self._db.execute(
            "SELECT id FROM proposals WHERE state IN ('proposed','approved') AND created_wall + ttl_s < ?",
            (now,)).fetchall()
        done = []
        for r in rows:
            if self._transition(r["id"], {"proposed", "approved"}, "expired",
                                "AND created_wall + ttl_s < ?", (now,)):
                done.append(r["id"])
        return done

    def expire_run(self, run_id: str) -> list[str]:
        """On replay stop/restart, every open proposal of that run expires."""
        rows = self._db.execute("SELECT id FROM proposals WHERE run_id = ? AND state IN"
                                " ('proposed','approved')", (run_id,)).fetchall()
        return [r["id"] for r in rows if self._transition(r["id"], {"proposed", "approved"}, "expired")]
