"""Replay -> forecast -> alert -> agent proposal. One active run at a time.

Evidence cutoff: the replay writes one recorded second at a time into gnss_live, and every
forecast and agent query filters ts <= cutoff, so nothing after the cutoff is ever visible.
The GPS disturbance is triggered from the scenario's recorded attack window, never from the
forecast, so a late or missed forecast stays visible.
"""
import asyncio
import concurrent.futures
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from . import db, drone
from .agent import decide_with_meta
from .alerts import AlertMonitor
from .bus import bus
from .config import get_settings
from .forecast import forecast
from .store import ProposalStore
from .tracing import observe, langfuse

log = logging.getLogger("forewarn.engine")


def _utc(ts) -> datetime:
    ts = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts))
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


@dataclass
class Run:
    run_id: str
    scenario_id: str
    speed: float
    replay_start: datetime
    replay_end: datetime
    window_start: datetime | None
    drift_start: datetime | None = None
    status: str = "running"
    cutoff: datetime | None = None
    monitor: AlertMonitor | None = None
    latest_forecast: dict | None = None
    latest_obs: dict | None = None
    disturbance_started: bool = False
    forecasts_made: int = 0
    forecasts_skipped: int = 0
    started_wall: float = field(default_factory=time.time)
    _draft_task: asyncio.Task | None = None
    _draft_cutoff: datetime | None = None
    _draft_episode: int = 0

    def summary(self) -> dict:
        m = self.monitor
        return {"run_id": self.run_id, "scenario_id": self.scenario_id, "speed": self.speed,
                "status": self.status, "cutoff": self.cutoff, "replay_start": self.replay_start,
                "replay_end": self.replay_end, "window_start": self.window_start,
                "drift_start": self.drift_start,
                "alert_active": bool(m and m.active), "episode": m.episode if m else 0,
                "capture_suspected": bool(m and m.capture),
                "baseline_cn0": m.baseline_cn0 if m else None,
                "baseline_sats": m.baseline_sats if m else None,
                "forecasts_made": self.forecasts_made, "forecasts_skipped": self.forecasts_skipped,
                "latest_forecast": self.latest_forecast, "latest_obs": self.latest_obs}


class Engine:
    def __init__(self, store: ProposalStore):
        self.s = get_settings()
        self.store = store
        self.run: Run | None = None
        self._task: asyncio.Task | None = None
        self._forecast_busy = False
        self._forecast_executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="timestral"
        )

    # ---------------------------------------------------------------- run control
    async def start(self, scenario_id: str, speed: float = 1.0, start: str | None = None,
                    end: str | None = None) -> Run:
        await self.stop()
        sc = db.query("SELECT scenario_id, window_start, coalesce(drift_start, window_start) AS drift_start"
                      " FROM scenarios WHERE scenario_id = {s:String}",
                      {"s": scenario_id})
        if not sc:
            raise ValueError(f"unknown scenario {scenario_id}")
        rng = db.query("SELECT min(ts) AS a, max(ts) AS b FROM gnss_telemetry WHERE scenario_id = {s:String}",
                       {"s": scenario_id})[0]
        r0 = _utc(start) if start else _utc(rng["a"])
        r1 = _utc(end) if end else _utc(rng["b"])
        run = Run(run_id="run-" + time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:4],
                  scenario_id=scenario_id, speed=max(0.1, float(speed)), replay_start=r0,
                  replay_end=r1, window_start=_utc(sc[0]["window_start"]),
                  drift_start=_utc(sc[0]["drift_start"]) if sc[0].get("drift_start") is not None else _utc(sc[0]["window_start"]))
        run.monitor = AlertMonitor(
            threshold=self.s.review_threshold_dbhz, signal_loss_s=self.s.signal_loss_s,
            clear_sats_fraction=self.s.clear_sats_fraction, capture_margin_db=self.s.capture_cn0_margin_db,
            capture_max_sats=self.s.capture_max_sats, capture_min_s=self.s.capture_min_s)
        db.insert("runs", [[run.run_id, scenario_id, run.speed, r0, r1, db.now_utc(),
                            f'{{"context_s": {self.s.forecast_context_s}, "horizon_s": {self.s.forecast_horizon_s},'
                            f' "threshold": {self.s.review_threshold_dbhz}, "model": "{self.s.timestral_model}"}}']],
                  ["run_id", "scenario_id", "speed", "replay_start", "replay_end", "started_wall", "settings"])
        db.log_event(run.run_id, "", "run_started", "operator",
                     {"scenario_id": scenario_id, "speed": run.speed, "replay_start": r0, "replay_end": r1})
        self.run = run
        self._task = asyncio.create_task(self._loop(run))
        bus.publish("run", run.summary())
        return run

    async def stop(self, reason: str = "stopped"):
        run, task = self.run, self._task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if run and run.status == "running":
            if run._draft_task and not run._draft_task.done():
                run._draft_task.cancel()
            run._draft_task = None
            run.status = reason
            for pid in self.store.expire_run(run.run_id):
                db.log_event(run.run_id, pid, "expired", "system", {"why": "run ended"})
                bus.publish("proposal", self.store.get(pid))
            if run.disturbance_started:
                await drone.disturbance(False, run.run_id, run.scenario_id)
            db.log_event(run.run_id, "", "run_" + reason, "system", {})
            bus.publish("run", run.summary())

    # ---------------------------------------------------------------- replay loop
    async def _loop(self, run: Run):
        rows = await asyncio.to_thread(
            db.query,
            "SELECT ts, avg_cn0, min_cn0, cn0_std, sat_count, no_obs, gap FROM gnss_telemetry"
            " WHERE scenario_id = {s:String} AND ts >= {a:DateTime64(3)} AND ts <= {b:DateTime64(3)}"
            " ORDER BY ts", {"s": run.scenario_id, "a": run.replay_start.replace(tzinfo=None),
                             "b": run.replay_end.replace(tzinfo=None)})
        t0 = time.perf_counter()
        step = self.s.forecast_step_s
        try:
            for i, r in enumerate(rows):
                await asyncio.sleep(max(0.0, t0 + i / run.speed - time.perf_counter()))
                ts = _utc(r["ts"])
                obs = {k: (None if r[k] is None else float(r[k]))
                       for k in ("avg_cn0", "min_cn0", "cn0_std", "sat_count")}
                obs.update(ts=ts, no_obs=int(r["no_obs"]), gap=int(r["gap"]))
                await asyncio.to_thread(
                    db.insert, "gnss_live",
                    [[run.run_id, run.scenario_id, ts, db.now_utc(), obs["avg_cn0"],
                      obs["min_cn0"], obs["cn0_std"], obs["sat_count"],
                      obs["no_obs"], obs["gap"]]],
                    ["run_id", "scenario_id", "ts", "wall_ts", "avg_cn0", "min_cn0", "cn0_std",
                     "sat_count", "no_obs", "gap"])
                run.cutoff, run.latest_obs = ts, obs
                bus.publish("telemetry", {"run_id": run.run_id, **obs})

                drift_ts = run.drift_start or run.window_start
                if (not run.disturbance_started and drift_ts and ts >= drift_ts):
                    run.disturbance_started = True
                    res = await drone.disturbance(True, run.run_id, run.scenario_id)
                    await asyncio.to_thread(
                        db.log_event, run.run_id, "", "disturbance_started", "system", res, recorded_ts=ts
                    )
                    bus.publish("disturbance", {"run_id": run.run_id, "ts": ts, **res})

                for ev in run.monitor.on_observation(ts, obs["avg_cn0"], obs["sat_count"], obs["no_obs"]):
                    self._on_alert_event(run, ev)

                if i % step == 0 and not self._forecast_busy:
                    asyncio.create_task(self._forecast_step(run, ts))
            run.status = "finished"
            await self.stop("finished")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("replay loop failed")
            run.status = "error"
            bus.publish("run", run.summary())

    # ---------------------------------------------------------------- forecast step
    async def _forecast_step(self, run: Run, cutoff: datetime):
        self._forecast_busy = True
        try:
            ctx_s, hz = self.s.forecast_context_s, self.s.forecast_horizon_s
            w0 = max(cutoff - timedelta(seconds=ctx_s - 1), run.replay_start)
            rows = await asyncio.to_thread(
                db.query,
                "SELECT ts, avg_cn0 FROM gnss_live WHERE run_id = {r:String}"
                " AND ts >= {a:DateTime64(3)} AND ts <= {c:DateTime64(3)} ORDER BY ts",
                {"r": run.run_id, "a": w0.replace(tzinfo=None), "c": cutoff.replace(tzinfo=None)})
            n = int((cutoff - w0).total_seconds()) + 1
            ctx = np.full(n, np.nan, dtype=np.float32)
            for r in rows:
                k = int((_utc(r["ts"]) - w0).total_seconds())
                if 0 <= k < n and r["avg_cn0"] is not None:
                    ctx[k] = r["avg_cn0"]
            missing = float(np.isnan(ctx).mean())
            if n < self.s.min_context_s or missing > self.s.max_missing_fraction:
                run.forecasts_skipped += 1
                bus.publish("forecast", {"run_id": run.run_id, "cutoff": cutoff, "skipped": True,
                                         "missing": missing})
                return
            loop = asyncio.get_running_loop()
            q, ms = await loop.run_in_executor(
                self._forecast_executor, forecast, self.s.timestral_model, ctx, hz
            )
            if self.run is not run or run.status != "running":
                return
            run.forecasts_made += 1
            targets = [cutoff + timedelta(seconds=i + 1) for i in range(hz)]
            await asyncio.to_thread(
                db.insert, "forecasts",
                [[run.run_id, run.scenario_id, cutoff, i + 1, targets[i],
                  float(q[0.1][i]), float(q[0.5][i]), float(q[0.9][i]),
                  self.s.timestral_model, ctx_s, ms] for i in range(hz)],
                ["run_id", "scenario_id", "cutoff_ts", "step", "target_ts", "q10", "q50", "q90",
                 "model", "context_s", "latency_ms"])
            rec = {"run_id": run.run_id, "forecast_id": f"{run.run_id}@{cutoff.isoformat()}",
                   "cutoff": cutoff, "skipped": False, "missing": missing, "latency_ms": ms,
                   "threshold": self.s.review_threshold_dbhz, "horizon_s": hz,
                   "q10_min": float(np.nanmin(q[0.1])), "q50_last": float(q[0.5][-1]),
                   "targets": targets, "q10": q[0.1].tolist(), "q50": q[0.5].tolist(),
                   "q90": q[0.9].tolist()}
            run.latest_forecast = {k: v for k, v in rec.items() if k not in ("targets", "q10", "q50", "q90")}
            bus.publish("forecast", rec)
            was_active = run.monitor.active
            breach = rec["q10_min"] < self.s.review_threshold_dbhz
            events = run.monitor.on_forecast(cutoff, rec["q10_min"])
            for ev in events:
                self._on_alert_event(run, ev)
            early_on = bool(
                getattr(
                    self.s,
                    "early_draft_enabled",
                    str(getattr(self.s, "agent_early_draft", "off")).strip().lower() not in ("off", "0", "false", "no"),
                )
            )
            if early_on and not was_active and not run.monitor.active:
                if breach and run._draft_task is None:
                    self._start_early_draft(run, cutoff)
                elif not breach and run._draft_task is not None:
                    self._discard_early_draft(run, reason="next_forecast_did_not_confirm")
        except Exception:
            log.exception("forecast step failed")
        finally:
            self._forecast_busy = False

    # ---------------------------------------------------------------- alerts -> agent
    def _on_alert_event(self, run: Run, ev: dict):
        db.log_event(run.run_id, "", ev["kind"], "system", ev, recorded_ts=ev.get("ts"))
        bus.publish("alert", {"run_id": run.run_id, **ev})
        if ev["kind"] == "alert_raised":
            asyncio.create_task(self._propose(run, ev))

    def _evidence(self, run: Run, ev: dict) -> dict:
        cutoff = run.cutoff
        stats = db.query(
            "SELECT avg(avg_cn0) AS cn0_mean_60s, avg(cn0_std) AS cn0_std_mean_60s,"
            " min(sat_count) AS sats_min_60s, sum(no_obs) AS no_obs_s_60s"
            " FROM gnss_live WHERE run_id = {r:String} AND ts > {a:DateTime64(3)} AND ts <= {c:DateTime64(3)}",
            {"r": run.run_id, "a": (cutoff - timedelta(seconds=60)).replace(tzinfo=None),
             "c": cutoff.replace(tzinfo=None)})[0]
        m = run.monitor
        return {"run_id": run.run_id, "scenario_id": run.scenario_id, "episode": ev["episode"],
                "trigger": ev["reason"], "evidence_cutoff": cutoff,
                "forecast": run.latest_forecast, "latest_observation": run.latest_obs,
                "last_60s": {k: (None if v is None else float(v)) for k, v in stats.items()},
                "baseline": {"cn0": m.baseline_cn0, "sats": m.baseline_sats},
                "capture_suspected": m.capture, "threshold_dbhz": self.s.review_threshold_dbhz}

    def _start_early_draft(self, run: Run, cutoff: datetime):
        next_ep = (run.monitor.episode if run.monitor else 0) + 1
        draft_ev = {"kind": "pre_alert_draft", "reason": "forecast", "episode": next_ep, "ts": cutoff}
        draft_evidence = self._evidence(run, draft_ev)
        run._draft_cutoff = cutoff
        run._draft_episode = next_ep
        run._draft_task = asyncio.create_task(
            asyncio.to_thread(self._propose_traced, run.run_id, draft_evidence)
        )

    def _discard_early_draft(self, run: Run, reason: str):
        task = run._draft_task
        draft_cutoff = run._draft_cutoff
        run._draft_task = None
        run._draft_cutoff = None
        run._draft_episode = 0
        if task and not task.done():
            task.cancel()
        self._record_draft_discarded(run.run_id, run.scenario_id, draft_cutoff, reason)

    @observe(name="draft_discarded")
    def _record_draft_discarded(self, run_id: str, scenario_id: str, draft_cutoff: datetime | None, reason: str):
        langfuse.update_current_span(
            output={"discarded": True, "reason": reason},
            metadata={"run_id": run_id, "scenario_id": scenario_id,
                      "draft_cutoff": draft_cutoff.isoformat() if draft_cutoff else None},
        )

    async def _propose(self, run: Run, ev: dict):
        evidence = await asyncio.to_thread(self._evidence, run, ev)
        early_draft_used = False
        draft_task = getattr(run, "_draft_task", None)
        draft_ep = getattr(run, "_draft_episode", 0)
        draft_cutoff = getattr(run, "_draft_cutoff", None)
        if draft_task is not None and ev.get("reason") == "forecast" and draft_ep == ev.get("episode"):
            run._draft_task = None
            run._draft_cutoff = None
            run._draft_episode = 0
            early_draft_used = True
            evidence["early_draft_used"] = True
            if draft_cutoff is not None:
                evidence["early_draft_cutoff"] = draft_cutoff
            result = await draft_task
        else:
            if draft_task is not None:
                self._discard_early_draft(run, reason="superseded_by_other_trigger")
            result = await asyncio.to_thread(self._propose_traced, run.run_id, evidence)
        decision, error, trace_id, meta = result
        if self.run is not run or run.status != "running":
            return
        if decision is None:
            db.log_event(run.run_id, "", "agent_error", "agent", {"error": error}, trace_id=trace_id)
            bus.publish("agent", {"run_id": run.run_id, "error": error, "trace_id": trace_id})
            return
        if decision.action == "NONE":
            db.log_event(run.run_id, "", "agent_no_action", "agent", decision.model_dump(), trace_id=trace_id)
            bus.publish("agent", {"run_id": run.run_id, "decision": decision.model_dump(), "trace_id": trace_id})
            return
        p = self.store.create(run_id=run.run_id, vehicle_id=self.s.vehicle_id, episode=ev["episode"],
                              action=decision.action, ttl_s=self.s.proposal_ttl_s, evidence=evidence,
                              rationale=decision.rationale, suggested_type=decision.suggested_type,
                              type_confidence=decision.type_confidence, trace_id=trace_id)
        await asyncio.to_thread(
            db.log_event, run.run_id, p["id"], "proposed", "agent",
            {"action": p["action"], "suggested_type": p["suggested_type"],
             "early_draft_used": early_draft_used,
             "hedge_fired": bool(meta.get("hedge_fired")),
             "hedge_winner": meta.get("winner"),
             "prompt_tokens": meta.get("prompt_tokens"),
             "output_tokens": meta.get("output_tokens")},
            recorded_ts=evidence["evidence_cutoff"], trace_id=trace_id)
        bus.publish("proposal", p)

    @observe(name="forecast-breach-run")
    def _propose_traced(self, run_id: str, evidence: dict):
        langfuse.update_current_trace(session_id=run_id, tags=["forewarn", evidence["trigger"]],
                                      metadata={"scenario_id": evidence["scenario_id"]})
        trace_id = langfuse.get_current_trace_id() or ""
        decision, error, meta = decide_with_meta(evidence, self.s.agent_mode)
        return decision, error, trace_id, meta
