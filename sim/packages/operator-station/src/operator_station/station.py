"""Operator station.

Per tick (see :meth:`OperatorStation.tick`):

1. Telemetry received from the drones is written to the store in batches.
2. Every ``detect_every_s`` the recent telemetry is read BACK from the store and handed to the
   detector, which compares a Timestral forecast with what was observed.
3. New anomalies are stored, logged and published on ``drone/<id>/alert``.
4. With ``auto_hold``, a fresh anomaly on a drone flying its mission stops it (HOLD) and opens
   an :class:`~sim_core.Incident`. The incident agent (see :mod:`operator_station.agent`)
   explains it, off the tick loop when it is slow; the operator then sends a new route
   (:meth:`OperatorStation.set_route`, which resolves it) or dismisses it.

The station only ever sees telemetry (what the drone believes), never the true state. It knows
each drone's itinerary because it assigned it.
"""

from __future__ import annotations

import logging
import math
import statistics
import uuid
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import wait as wait_futures
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sim_core import (
    Anomaly,
    Bus,
    Command,
    EmitterEstimate,
    ForecastBand,
    Incident,
    MapCell,
    NavMode,
    OperatorConfig,
    OperatorMode,
    RunInfo,
    Scenario,
    SwarmDecision,
    Telemetry,
    Topics,
)
from telemetry_store import TelemetryStore

from .agent import (
    AgentAnswer,
    IncidentAgent,
    IncidentContext,
    StubAgent,
    SwarmAgentAnswer,
    SwarmDecisionContext,
    make_agent,
    summarize_telemetry,
)
from .triangulator import (
    RFMapper,
    compute_bypass_waypoints,
    compute_fallback_waypoints,
    compute_ml_transit_info,
    compute_probe_waypoints,
    compute_retarget_waypoints,
    render_operator_map_png,
    sort_emitters_for_swarm,
    summarize_rf_map,
)

if TYPE_CHECKING:
    from detector import Detector

log = logging.getLogger("sim.operator")

MAX_PENDING_ROWS = 20_000  # telemetry kept while the store is unreachable
ALERT_LOG_SIZE = 50
HISTORY_MARGIN_S = 16.0
INCIDENTS_SHOWN = 20  # open incidents plus the most recent closed ones
DECISIONS_SHOWN = 10
OPEN_STATUSES = ("analyzing", "awaiting_route")
OPEN_DECISION_STATUSES = ("mapping", "analyzing", "awaiting_decision")
_FROM_CONFIG = object()


def make_run_info(scenario: Scenario) -> RunInfo:
    start = scenario.start_time or datetime.now(UTC)
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    run_id = f"{scenario.name}-{start:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    return RunInfo(
        run_id=run_id,
        scenario=scenario.name,
        start_time=start,
        origin_lat=scenario.world.origin_lat,
        origin_lon=scenario.world.origin_lon,
    )


class OperatorStation:
    def __init__(
        self,
        bus: Bus,
        store: TelemetryStore,
        run: RunInfo,
        config: OperatorConfig | None = None,
        detector: Detector | None = None,
        routes: dict[str, list[tuple[float, float]]] | None = None,
        agent: IncidentAgent | None | object = _FROM_CONFIG,
        world_width_m: float = 6000.0,
        world_height_m: float = 4000.0,
    ) -> None:
        """``routes``: the itinerary assigned to each drone. ``agent``: who explains incidents;
        by default what ``config.agent`` asks for, None for none."""
        self._bus = bus
        self.store = store
        self.run = run
        self.config = config or OperatorConfig()
        self.mode: OperatorMode = self.config.mode
        self.world_width_m = float(world_width_m)
        self.world_height_m = float(world_height_m)
        self.detector = detector
        self.latest: dict[str, Telemetry] = {}
        self.received = 0
        self.stored = 0
        self.alerts_total = 0
        self.alerts: deque[Anomaly] = deque(maxlen=ALERT_LOG_SIZE)
        self._pending: list[Telemetry] = []
        self._active: dict[str, list[Anomaly]] = {}
        self._forecasts: dict[str, list[ForecastBand]] = {}
        self._last_flush: float | None = None
        self._last_detect: float | None = None
        self._last_triangulate: float | None = None
        self._store_failed = False
        self._history_s = self._history_window()
        self.routes: dict[str, list[tuple[float, float]]] = {
            k: [(float(x), float(y)) for x, y in v] for k, v in (routes or {}).items()
        }
        self._original_routes: dict[str, list[tuple[float, float]]] = {
            k: list(v) for k, v in self.routes.items()
        }
        self.agent: IncidentAgent | None = (
            make_agent(self.config) if agent is _FROM_CONFIG else agent  # type: ignore[assignment]
        )
        self.incidents: dict[str, Incident] = {}  # by id, in opening order
        self._open: dict[str, str] = {}  # drone_id -> id of its open incident
        # Drones the operator sent on their way out of an incident. They are still inside the
        # disturbance, so further anomalies must not stop them again; auto-hold is re-armed
        # once a detection pass finds the drone clean.
        self._cleared: set[str] = set()
        self._histories: dict[str, list[Telemetry]] = {}  # last read back, per drone
        self._jobs: dict[str, Future[AgentAnswer]] = {}  # incident id -> agent call
        self._executor: ThreadPoolExecutor | None = None

        # Triangulation, RF mapping, and swarm decision state
        self.mapper = RFMapper(
            world_width_m=self.world_width_m,
            world_height_m=self.world_height_m,
            cell_size_m=self.config.rf_cell_size_m,
        )
        self.emitter_estimates: list[EmitterEstimate] = []
        self.rf_map: list[MapCell] = []
        self._tick_telemetry: dict[str, Telemetry] = {}
        self._prev_modes: dict[str, str] = {}
        self._edge_streak: dict[str, int] = {}
        self._edge_clean_streak: dict[str, int] = {}
        self._rim_halted: set[str] = set()
        self.swarm_decisions: dict[str, SwarmDecision] = {}
        self._open_decisions: dict[str, str] = {}  # swarm_id -> open decision_id
        self._decision_jobs: dict[str, Future[SwarmAgentAnswer]] = {}
        self._decision_analyzed_conf: dict[str, float] = {}
        self._decision_auto_refreshed: set[str] = set()
        self._retarget_assignments: dict[str, str] = {}  # drone_id -> emitter_id
        self._probe_drones: dict[str, set[str]] = {}  # decision_id -> probe drone_ids

        bus.subscribe(Topics.telemetry("*"), self._on_telemetry)

    # ---- inputs ----------------------------------------------------------
    def _on_telemetry(self, _topic: str, message) -> None:
        assert isinstance(message, Telemetry)
        self.latest[message.drone_id] = message
        self.received += 1
        self._pending.append(message)
        if len(self._pending) > MAX_PENDING_ROWS:
            del self._pending[: len(self._pending) - MAX_PENDING_ROWS]
        self.mapper.ingest_one(message)
        self._tick_telemetry[message.drone_id] = message

    def send(
        self,
        drone_id: str,
        action: str,
        ts: float,
        *,
        waypoints: list[tuple[float, float]] | None = None,
        nav_mode: NavMode | None = None,
    ) -> Command:
        if action == "LAND":
            self._retarget_assignments.pop(drone_id, None)
        command = Command(
            ts=ts,
            drone_id=drone_id,
            action=action,  # type: ignore[arg-type]
            waypoints=waypoints,
            nav_mode=nav_mode,
        )
        self._bus.publish(Topics.command(drone_id), command)
        return command

    def set_nav_mode(self, drone_id: str, nav_mode: NavMode, ts: float) -> Command:
        """Switch a drone between GNSS and ML_NAV."""
        if nav_mode == "ML_NAV":
            self._cleared.add(drone_id)
            self._edge_streak.pop(drone_id, None)
        return self.send(drone_id, "SET_NAV_MODE", ts, nav_mode=nav_mode)

    def set_mode(self, mode: OperatorMode, ts: float) -> None:
        """Switch operator mode between ``standard`` and ``triangulate_map``."""
        self.mode = mode
        self.config = self.config.model_copy(
            update={"mode": mode, "immediate_edge_stop": mode == "triangulate_map"}
        )
        if mode == "triangulate_map":
            self.triangulate(ts)
        else:
            self._edge_streak.clear()
            self._edge_clean_streak.clear()
            self._rim_halted.clear()

    def assign_route(self, drone_id: str, waypoints: list[tuple[float, float]]) -> None:
        """Record the itinerary a drone was given at launch (no command is sent)."""
        wps = [(float(x), float(y)) for x, y in waypoints]
        self.routes[drone_id] = wps
        self._original_routes.setdefault(drone_id, list(wps))

    def forget(self, drone_id: str, ts: float) -> None:
        """A drone left the fleet: drop what is held about it and close its open incident."""
        incident_id = self._open.pop(drone_id, None)
        if incident_id is not None:
            self._close(incident_id, "dismissed", ts)
        for held in (
            self.latest,
            self.routes,
            self._original_routes,
            self._active,
            self._forecasts,
            self._tick_telemetry,
            self._prev_modes,
            self._edge_streak,
            self._edge_clean_streak,
            self._retarget_assignments,
        ):
            held.pop(drone_id, None)
        self._cleared.discard(drone_id)
        self._rim_halted.discard(drone_id)

    def set_route(self, drone_id: str, waypoints: list[tuple[float, float]], ts: float) -> Command:
        """Send a drone a new itinerary (REROUTE). Resolves its open incident, if any.

        Raises ValueError for an empty route or a drone whose latest telemetry says it is
        landing or landed.
        """
        wps = [(float(x), float(y)) for x, y in waypoints]
        if not wps:
            raise ValueError("a route needs at least one waypoint")
        latest = self.latest.get(drone_id)
        if latest is not None and latest.mode in ("LANDING", "LANDED"):
            raise ValueError(f"{drone_id} is {latest.mode.lower()}: it cannot take a route")
        command = Command(ts=ts, drone_id=drone_id, action="REROUTE", waypoints=wps)
        self._bus.publish(Topics.command(drone_id), command)
        self.routes[drone_id] = wps
        self._retarget_assignments.pop(drone_id, None)
        incident_id = self._open.pop(drone_id, None)
        if incident_id is not None:
            self._close(incident_id, "resolved", ts, new_route=wps)
            self._cleared.add(drone_id)
            log.warning("incident %s resolved: new route for %s", incident_id, drone_id)
        return command

    def dismiss_incident(self, incident_id: str, ts: float, resume: bool = True) -> Incident:
        """A false alarm: close the incident and, with ``resume``, let the drone carry on with
        its route. KeyError for an unknown incident, ValueError if it is already closed."""
        incident = self.incidents[incident_id]
        if incident.status not in OPEN_STATUSES:
            raise ValueError(f"incident {incident_id} is already {incident.status}")
        self._open.pop(incident.drone_id, None)
        self._close(incident_id, "dismissed", ts)
        if resume:
            self._cleared.add(incident.drone_id)
            self.send(incident.drone_id, "RESUME", ts)
        return self.incidents[incident_id]

    # ---- outputs ---------------------------------------------------------
    def anomalies(self, drone_id: str) -> list[Anomaly]:
        """Anomalies currently raised for a drone."""
        return list(self._active.get(drone_id, []))

    def forecasts(self, drone_id: str) -> list[ForecastBand]:
        return list(self._forecasts.get(drone_id, []))

    def incident_list(self) -> list[Incident]:
        """Every open incident and the most recent closed ones (``INCIDENTS_SHOWN`` in all),
        oldest first."""
        items = list(self.incidents.values())
        open_ = [i for i in items if i.status in OPEN_STATUSES]
        closed = [i for i in items if i.status not in OPEN_STATUSES]
        room = max(0, INCIDENTS_SHOWN - len(open_))
        closed.sort(key=lambda i: i.resolved_ts if i.resolved_ts is not None else i.opened_ts)
        keep = {i.incident_id for i in open_}
        if room:
            keep |= {i.incident_id for i in closed[-room:]}
        return [i.model_copy(deep=True) for i in items if i.incident_id in keep]

    def swarm_decision_list(self) -> list[SwarmDecision]:
        """Every open swarm decision and the most recent closed ones, oldest first."""
        items = list(self.swarm_decisions.values())
        open_ = [d for d in items if d.status in OPEN_DECISION_STATUSES]
        closed = [d for d in items if d.status not in OPEN_DECISION_STATUSES]
        room = max(0, DECISIONS_SHOWN - len(open_))
        closed.sort(key=lambda d: d.resolved_ts if d.resolved_ts is not None else d.opened_ts)
        keep = {d.decision_id for d in open_}
        if room:
            keep |= {d.decision_id for d in closed[-room:]}
        return [d.model_copy(deep=True) for d in items if d.decision_id in keep]

    def triangulate(self, ts: float) -> list[EmitterEstimate]:
        """Recompute RF map and emitter estimates from ingested telemetry."""
        self._last_triangulate = ts
        self.emitter_estimates = self.mapper.triangulate(ts)
        self.rf_map = self.mapper.rf_map()
        return [e.model_copy(deep=True) for e in self.emitter_estimates]

    # ---- the loop --------------------------------------------------------
    def tick(self, ts: float) -> None:
        """Call once per simulated tick, after the drones have reported."""
        self.poll_agents()
        batch = self._tick_telemetry
        self._tick_telemetry = {}
        if batch:
            self._check_retarget_confirmations(batch, ts)
            if self.mode == "triangulate_map" or self.config.immediate_edge_stop:
                self._check_fast_edge_stops(batch, ts)
        if self.mode == "triangulate_map":
            if _due(self._last_triangulate, ts, self.config.triangulate_every_s):
                self.triangulate(ts)
            self._tick_swarm_decisions(ts)
        detect_due = self.detector is not None and _due(
            self._last_detect, ts, self.config.detect_every_s
        )
        if detect_due or _due(self._last_flush, ts, self.config.flush_every_s):
            self.flush(ts)
        if detect_due:
            self.detect(ts)
        for did, tel in batch.items():
            self._prev_modes[did] = tel.mode

    def flush(self, ts: float | None = None) -> None:
        """Write the telemetry received so far to the store."""
        if ts is not None:
            self._last_flush = ts
        if not self._pending:
            return
        rows = self._pending
        try:
            self.store.insert_telemetry(self.run, rows)
        except Exception as exc:  # noqa: BLE001 - a remote store may fail in many ways
            self._report_store_failure("write telemetry", exc)
            return
        self._pending = []
        self.stored += len(rows)
        self._store_failed = False

    def detect(self, ts: float) -> None:
        """Read recent telemetry back from the store and judge it against the forecast."""
        assert self.detector is not None
        self._last_detect = ts
        try:
            histories = self.store.fetch_telemetry(self.run.run_id, ts - self._history_s, ts)
        except Exception as exc:  # noqa: BLE001 - see flush
            self._report_store_failure("read telemetry", exc)
            return
        if not histories:
            return
        self._histories = histories
        results = self.detector.check(histories, ts)
        fresh: list[Anomaly] = []
        for drone_id, result in results.items():
            before = {(a.signal, a.kind) for a in self._active.get(drone_id, [])}
            fresh.extend(a for a in result.anomalies if (a.signal, a.kind) not in before)
            self._active[drone_id] = list(result.anomalies)
            if (
                not result.anomalies
                and self.mode != "triangulate_map"
                and not self.config.immediate_edge_stop
            ):
                self._cleared.discard(drone_id)  # clean again: auto-hold is re-armed
            if result.forecasts:
                self._forecasts[drone_id] = list(result.forecasts)
        if not fresh:
            return
        for anomaly in fresh:
            self.alerts.append(anomaly)
            self.alerts_total += 1
            self._bus.publish(Topics.alert(anomaly.drone_id), anomaly)
            log.warning("ALERT t=%.0fs %s %s: %s", anomaly.ts, anomaly.drone_id, anomaly.kind,
                        anomaly.message)  # fmt: skip
        if self.mode == "triangulate_map":
            for anomaly in fresh:
                if anomaly.kind == "spoofing_suspected":
                    latest = self.latest.get(anomaly.drone_id)
                    # Ignore speed/position spoofing alerts on ML_NAV drones: ML_NAV
                    # intentionally slows the drone and does not steer from GNSS position.
                    if (
                        latest is not None
                        and latest.nav_mode == "ML_NAV"
                        and anomaly.signal not in ("avg_cn0", "cn0_std")
                    ):
                        continue
                    self.mapper.mark_spoofed(anomaly.drone_id, ts)
                    if (
                        latest is not None
                        and latest.nav_mode == "GNSS"
                        and anomaly.drone_id not in self._cleared
                    ):
                        if latest.mode == "MISSION":
                            self.send(anomaly.drone_id, "HOLD", ts)
                        self._rim_halted.add(anomaly.drone_id)
                        self._on_rim_contact(latest, ts)
        else:
            self._handle_incidents(fresh, ts)
        try:
            self.store.insert_anomalies(self.run, fresh)
        except Exception as exc:  # noqa: BLE001 - see flush
            self._report_store_failure("write anomalies", exc)

    def close(self) -> None:
        self.flush()
        self.store.close()
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._executor = None

    # ---- incidents -----------------------------------------------------------
    def _handle_incidents(self, fresh: list[Anomaly], ts: float) -> None:
        by_drone: dict[str, list[Anomaly]] = {}
        for anomaly in fresh:
            by_drone.setdefault(anomaly.drone_id, []).append(anomaly)
        for drone_id, anomalies in by_drone.items():
            incident_id = self._open.get(drone_id)
            if incident_id is not None:
                incident = self.incidents[incident_id]
                incident.anomalies = [*incident.anomalies, *anomalies]
                continue
            latest = self.latest.get(drone_id)
            if not self.config.auto_hold or latest is None or latest.mode != "MISSION":
                continue
            if drone_id in self._cleared:
                continue  # the operator already rerouted it out of this disturbance
            self.send(drone_id, "HOLD", ts)
            self._open_incident(drone_id, latest, anomalies, ts)

    def _open_incident(
        self, drone_id: str, latest: Telemetry, anomalies: list[Anomaly], ts: float
    ) -> None:
        incident_id = f"inc-{len(self.incidents) + 1}-{drone_id}"
        incident = Incident(
            incident_id=incident_id,
            drone_id=drone_id,
            opened_ts=ts,
            status="analyzing",
            anomalies=list(anomalies),
            hold_x=latest.x,
            hold_y=latest.y,
            route=list(self.routes.get(drone_id, [])),
            target_index=latest.target_index,
        )
        self.incidents[incident_id] = incident
        self._open[drone_id] = incident_id
        log.warning("HOLD t=%.0fs %s: incident %s opened", ts, drone_id, incident_id)
        agent = self.agent
        if agent is None:
            incident.status = "awaiting_route"
            incident.agent = "off"
            return
        ctx = IncidentContext(
            drone_id=drone_id,
            ts=ts,
            route=incident.route,
            target_index=incident.target_index,
            hold_x=incident.hold_x,
            hold_y=incident.hold_y,
            anomalies=incident.anomalies,
            telemetry=summarize_telemetry(self._histories.get(drone_id, [latest])),
        )
        if agent.synchronous:
            try:
                answer = agent.analyze(ctx)
            except Exception as exc:  # noqa: BLE001 - an agent must never stop the run
                self._apply(incident, StubAgent().analyze(ctx), _failed(agent.name, exc))
            else:
                self._apply(incident, answer, agent.name)
            return
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")
        future = self._executor.submit(agent.analyze, ctx)
        future.ctx = ctx  # type: ignore[attr-defined]  # kept for the stub fallback
        self._jobs[incident_id] = future

    def poll_agents(self) -> bool:
        """Apply the agent answers that have landed. True if any incident or decision changed."""
        changed = False
        for incident_id, future in list(self._jobs.items()):
            if not future.done():
                continue
            del self._jobs[incident_id]
            incident = self.incidents[incident_id]
            agent = self.agent
            name = agent.name if agent is not None else "agent"
            try:
                answer = future.result()
            except Exception as exc:  # noqa: BLE001 - see _open_incident
                log.error("incident %s: %s failed (%s); using the stub", incident_id, name, exc)
                fallback = StubAgent().analyze(future.ctx)  # type: ignore[attr-defined]
                self._apply(incident, fallback, _failed(name, exc))
            else:
                self._apply(incident, answer, name)
            changed = True

        for decision_id, dfuture in list(self._decision_jobs.items()):
            if not dfuture.done():
                continue
            del self._decision_jobs[decision_id]
            decision = self.swarm_decisions[decision_id]
            if decision.status not in OPEN_DECISION_STATUSES:
                continue
            agent = self.agent
            name = agent.name if agent is not None else "agent"
            try:
                d_answer = dfuture.result()
            except Exception as exc:  # noqa: BLE001
                log.error("decision %s: %s failed (%s); using the stub", decision_id, name, exc)
                d_fallback = StubAgent().analyze_swarm(dfuture.ctx)  # type: ignore[attr-defined]
                self._apply_swarm_answer(decision, d_fallback, _failed(name, exc))
            else:
                self._apply_swarm_answer(decision, d_answer, name)
            changed = True
        return changed

    def wait_agents(self, timeout: float | None = None) -> bool:
        """Block until the pending agent calls finish (or ``timeout``), then apply them."""
        all_futures = [*self._jobs.values(), *self._decision_jobs.values()]
        if all_futures:
            wait_futures(all_futures, timeout=timeout)
        return self.poll_agents()

    # ---- triangulation & swarm decisions ------------------------------------
    def _swarm_members(self, swarm_id: str) -> list[str]:
        if swarm_id == "fleet":
            return sorted(did for did, tel in self.latest.items() if tel.swarm_id is None)
        return sorted(did for did, tel in self.latest.items() if tel.swarm_id == swarm_id)

    def _ordered_emitters_for_swarm(
        self, swarm_id: str, affected_drones: list[str]
    ) -> list[EmitterEstimate]:
        members = self._swarm_members(swarm_id) or list(affected_drones)
        drones_xy = [
            {"drone_id": did, "mode": tel.mode, "x": tel.x, "y": tel.y}
            for did in members
            if (tel := self.latest.get(did)) is not None
        ]
        ordered = sort_emitters_for_swarm(self.emitter_estimates, drones_xy)
        return [e.model_copy(deep=True) for e in ordered]

    def _check_fast_edge_stops(self, batch: dict[str, Telemetry], ts: float) -> None:
        drop_thresh = self.config.edge_cn0_drop_db
        persist = self.config.edge_persist_s
        for drone_id, tel in batch.items():
            if tel.nav_mode == "ML_NAV" or tel.mode in ("LANDING", "LANDED", "ARRIVED"):
                self._edge_streak[drone_id] = 0
                continue
            baseline = self.mapper.drone_baseline(drone_id)
            degraded = (
                (not tel.fix_valid)
                or (tel.avg_cn0 is None)
                or (tel.avg_cn0 < baseline - drop_thresh)
            )
            spoofed = (
                tel.fix_valid
                and tel.avg_cn0 is not None
                and tel.cn0_std is not None
                and tel.cn0_std < 0.65
                and tel.avg_cn0 > baseline + 1.5
            )
            anomalous = degraded or spoofed
            if drone_id in self._cleared:
                if (
                    not anomalous
                    and tel.avg_cn0 is not None
                    and tel.avg_cn0 >= baseline - drop_thresh * 0.5
                    and not self._active.get(drone_id)
                ):
                    self._edge_clean_streak[drone_id] = self._edge_clean_streak.get(drone_id, 0) + 1
                    if self._edge_clean_streak[drone_id] >= 3:
                        self._cleared.discard(drone_id)
                        self._rim_halted.discard(drone_id)
                        self._edge_clean_streak[drone_id] = 0
                else:
                    self._edge_clean_streak[drone_id] = 0
                continue

            # Onboard edge guard may already have transitioned the drone to HOLD on this tick.
            if (
                tel.mode == "HOLD"
                and self._prev_modes.get(drone_id) == "MISSION"
                and anomalous
                and drone_id not in self._rim_halted
            ):
                self._rim_halted.add(drone_id)
                self._edge_streak[drone_id] = 0
                if self.mode == "triangulate_map":
                    self._on_rim_contact(tel, ts)
                continue

            if tel.mode != "MISSION":
                continue

            if anomalous:
                self._edge_streak[drone_id] = self._edge_streak.get(drone_id, 0) + 1
                if self._edge_streak[drone_id] >= persist:
                    self.send(drone_id, "HOLD", ts)
                    self._rim_halted.add(drone_id)
                    self._edge_streak[drone_id] = 0
                    log.warning(
                        "RIM-HOLD t=%.0fs %s: C/N0=%s (baseline=%.1f, spoof=%s)",
                        ts,
                        drone_id,
                        None if tel.avg_cn0 is None else round(tel.avg_cn0, 1),
                        baseline,
                        spoofed,
                    )
                    if self.mode == "triangulate_map":
                        self._on_rim_contact(tel, ts)
            else:
                self._edge_streak[drone_id] = 0

    def _check_retarget_confirmations(self, batch: dict[str, Telemetry], ts: float) -> None:
        if not self._retarget_assignments:
            return
        by_id = {e.emitter_id: e for e in self.emitter_estimates}
        for drone_id, emitter_id in list(self._retarget_assignments.items()):
            tel = batch.get(drone_id) or self.latest.get(drone_id)
            em = by_id.get(emitter_id)
            if tel is None or em is None:
                continue
            dist = math.hypot(tel.x - em.x, tel.y - em.y)
            near = dist <= 120.0 or (tel.mode == "ARRIVED" and dist <= 320.0)
            if not near:
                continue
            baseline = self.mapper.drone_baseline(drone_id)
            if em.kind == "spoofer":
                spoof_sig = (
                    tel.fix_valid
                    and tel.avg_cn0 is not None
                    and tel.cn0_std is not None
                    and tel.cn0_std < 0.65
                    and tel.avg_cn0 > baseline + 1.5
                )
                rf_spoof_alert = any(
                    a.kind == "spoofing_suspected" and a.signal in ("avg_cn0", "cn0_std")
                    for a in self.anomalies(drone_id)
                )
                confirmed = spoof_sig or rf_spoof_alert
            else:
                confirmed = (
                    (not tel.fix_valid)
                    or (tel.avg_cn0 is None)
                    or (tel.sat_count < 6)
                    or ((baseline - tel.avg_cn0) >= 8.0)
                )
            if confirmed:
                self.mapper.confirm_emitter(emitter_id)
                self.emitter_estimates = [
                    e.model_copy(update={"status": "confirmed"})
                    if e.emitter_id == emitter_id
                    else e
                    for e in self.emitter_estimates
                ]
                for dec in self.swarm_decisions.values():
                    dec.emitters = [
                        e.model_copy(update={"status": "confirmed"})
                        if e.emitter_id == emitter_id
                        else e
                        for e in dec.emitters
                    ]
                log.warning(
                    "EMITTER CONFIRMED t=%.0fs %s by %s at (%.0f, %.0f)",
                    ts,
                    emitter_id,
                    drone_id,
                    tel.x,
                    tel.y,
                )
            if tel.mode == "MISSION":
                self.send(drone_id, "HOLD", ts)
            del self._retarget_assignments[drone_id]

    def _on_rim_contact(self, tel: Telemetry, ts: float) -> None:
        swarm_id = tel.swarm_id or "fleet"
        open_id = self._open_decisions.get(swarm_id)
        if open_id is not None:
            dec = self.swarm_decisions[open_id]
            if tel.drone_id not in dec.affected_drones:
                dec.affected_drones = [*dec.affected_drones, tel.drone_id]
            dec.updated_ts = ts
            return
        self.triangulate(ts)
        dec_id = f"dec-{len(self.swarm_decisions) + 1}-{swarm_id}"
        dec = SwarmDecision(
            decision_id=dec_id,
            swarm_id=swarm_id,
            opened_ts=ts,
            updated_ts=ts,
            status="mapping",
            affected_drones=[tel.drone_id],
            emitters=self._ordered_emitters_for_swarm(swarm_id, [tel.drone_id]),
            summary=f"{swarm_id}: rim contact — collecting multi-drone triangulation readings",
        )
        self.swarm_decisions[dec_id] = dec
        self._open_decisions[swarm_id] = dec_id
        log.warning("SWARM DECISION %s opened at t=%.0fs by %s", dec_id, ts, tel.drone_id)

    def _tick_swarm_decisions(self, ts: float) -> None:
        for swarm_id, dec_id in list(self._open_decisions.items()):
            dec = self.swarm_decisions[dec_id]
            dec.emitters = self._ordered_emitters_for_swarm(swarm_id, dec.affected_drones)
            if dec.status == "mapping":
                members = self._swarm_members(swarm_id)
                probes = self._probe_drones.get(dec_id)
                if probes:
                    probes_done = all(
                        (t := self.latest.get(pid)) is None
                        or t.mode in ("HOLD", "ARRIVED", "LANDED")
                        for pid in probes
                    )
                    if probes_done or (ts - dec.updated_ts) >= 180.0:
                        self._probe_drones.pop(dec_id, None)
                        self._dispatch_swarm_agent(dec, ts)
                else:
                    elapsed = ts - dec.opened_ts
                    enough_drones = (
                        len(dec.affected_drones) >= min(3, max(1, len(members)))
                        and elapsed >= 2.0
                    )
                    all_stopped = bool(members) and all(
                        (t := self.latest.get(mid)) is not None
                        and t.mode in ("HOLD", "ARRIVED", "LANDED")
                        for mid in members
                    )
                    if elapsed >= self.config.decision_collect_s or enough_drones or all_stopped:
                        self._dispatch_swarm_agent(dec, ts)
            elif dec.status == "awaiting_decision":
                primary_conf = dec.emitters[0].confidence if dec.emitters else 0.0
                prev_conf = self._decision_analyzed_conf.get(dec_id, 0.0)
                if (
                    dec_id not in self._decision_auto_refreshed
                    and primary_conf - prev_conf >= 0.20
                ):
                    self._decision_auto_refreshed.add(dec_id)
                    self._dispatch_swarm_agent(dec, ts)

    def _build_swarm_context(self, dec: SwarmDecision, ts: float) -> SwarmDecisionContext:
        members = self._swarm_members(dec.swarm_id)
        if not members:
            members = list(dec.affected_drones)
        drones_summary: list[dict] = []
        finals: list[tuple[float, float]] = []
        ml_per_drone: dict[str, list[tuple[float, float]]] = {}
        for did in members:
            tel = self.latest.get(did)
            if tel is None:
                continue
            orig = self._original_routes.get(did) or self.routes.get(did) or []
            cur = self.routes.get(did) or orig
            if orig:
                finals.append(orig[-1])
            if (
                cur == orig
                and tel.target_index is not None
                and 0 <= tel.target_index < len(orig)
            ):
                rem = list(orig[tel.target_index :])
            else:
                rem = list(orig[-1:])
            if rem:
                ml_per_drone[did] = rem
            baseline = self.mapper.drone_baseline(did)
            drop = None if tel.avg_cn0 is None else round(max(0.0, baseline - tel.avg_cn0), 2)
            drones_summary.append(
                {
                    "drone_id": did,
                    "mode": tel.mode,
                    "nav_mode": tel.nav_mode,
                    "x": round(tel.x, 1),
                    "y": round(tel.y, 1),
                    "fix_valid": tel.fix_valid,
                    "avg_cn0": None if tel.avg_cn0 is None else round(tel.avg_cn0, 1),
                    "cn0_drop_db": drop,
                    "sat_count": tel.sat_count,
                    "ml_drift_est_m": tel.ml_drift_est_m,
                    "anomalies": [a.kind for a in self.anomalies(did)],
                    "remaining_waypoints": [[round(wx, 1), round(wy, 1)] for wx, wy in rem],
                }
            )
        mission_target = (
            (
                round(statistics.fmean(p[0] for p in finals), 1),
                round(statistics.fmean(p[1] for p in finals), 1),
            )
            if finals
            else None
        )
        emitters = [
            e.model_copy(deep=True)
            for e in sort_emitters_for_swarm(self.emitter_estimates, drones_summary)
        ]
        rf_summary = summarize_rf_map(
            self.rf_map, emitters, self.world_width_m, self.world_height_m
        )
        ml_info = compute_ml_transit_info(drones_summary, emitters, mission_target)
        if ml_per_drone:
            ml_info["per_drone_waypoints"] = ml_per_drone
        candidate_actions: dict = {
            "fallback": compute_fallback_waypoints(
                drones_summary, emitters, self.world_width_m, self.world_height_m
            ),
            "bypass": compute_bypass_waypoints(
                drones_summary,
                emitters,
                mission_target,
                self.rf_map,
                self.world_width_m,
                self.world_height_m,
            ),
            "retargets": {
                e.emitter_id: compute_retarget_waypoints(
                    e, drones_summary, self.world_width_m, self.world_height_m
                )
                for e in emitters
            },
            "ml_nav": ml_info,
            "probe": (
                compute_probe_waypoints(
                    drones_summary, emitters[0], self.world_width_m, self.world_height_m
                )
                if emitters
                else None
            ),
        }
        map_b64 = (
            render_operator_map_png(
                self.world_width_m,
                self.world_height_m,
                drones_summary,
                emitters,
                self.rf_map,
                self.config.rf_cell_size_m,
                mission_target=mission_target,
            )
            if self.config.include_map_image
            else None
        )
        return SwarmDecisionContext(
            swarm_id=dec.swarm_id,
            ts=ts,
            world_width_m=self.world_width_m,
            world_height_m=self.world_height_m,
            mission_target=mission_target,
            drones=drones_summary,
            emitters=emitters,
            rf_map_summary=rf_summary,
            candidate_actions=candidate_actions,
            map_image_b64=map_b64,
        )

    def _dispatch_swarm_agent(self, dec: SwarmDecision, ts: float) -> None:
        self.triangulate(ts)
        dec.emitters = self._ordered_emitters_for_swarm(dec.swarm_id, dec.affected_drones)
        dec.updated_ts = ts
        dec.status = "analyzing"
        self._decision_analyzed_conf[dec.decision_id] = (
            dec.emitters[0].confidence if dec.emitters else 0.0
        )
        ctx = self._build_swarm_context(dec, ts)
        agent = self.agent
        if agent is None:
            # Even with agent="off", provide deterministic geometric options so UI remains usable.
            self._apply_swarm_answer(dec, StubAgent().analyze_swarm(ctx), "off")
            return
        if agent.synchronous:
            try:
                ans = agent.analyze_swarm(ctx)
            except Exception as exc:  # noqa: BLE001
                self._apply_swarm_answer(
                    dec, StubAgent().analyze_swarm(ctx), _failed(agent.name, exc)
                )
            else:
                self._apply_swarm_answer(dec, ans, agent.name)
            return
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")
        future = self._executor.submit(agent.analyze_swarm, ctx)
        future.ctx = ctx  # type: ignore[attr-defined]
        self._decision_jobs[dec.decision_id] = future

    def _apply_swarm_answer(
        self, decision: SwarmDecision, answer: SwarmAgentAnswer, agent_name: str
    ) -> None:
        decision.agent = agent_name
        decision.summary = answer.summary
        decision.analysis = answer.analysis
        decision.recommended_option_id = answer.recommended_option_id
        decision.options = [o.model_copy(deep=True) for o in answer.options]
        if decision.status in ("mapping", "analyzing"):
            decision.status = "awaiting_decision"
        log.warning("decision %s [%s]: %s", decision.decision_id, agent_name, answer.summary)

    def reanalyze_swarm_decision(self, decision_id: str, ts: float) -> SwarmDecision:
        """Re-query the decision agent with the latest triangulation fix."""
        dec = self.swarm_decisions[decision_id]  # KeyError if unknown
        if dec.status not in OPEN_DECISION_STATUSES:
            raise ValueError(f"decision {decision_id} is already {dec.status}")
        self._dispatch_swarm_agent(dec, ts)
        return dec.model_copy(deep=True)

    def execute_swarm_option(
        self, decision_id: str, option_id: str, ts: float
    ) -> SwarmDecision:
        """Execute a human-approved tactical decision option."""
        dec = self.swarm_decisions[decision_id]  # KeyError if unknown
        if dec.status not in OPEN_DECISION_STATUSES:
            raise ValueError(f"decision {decision_id} is already {dec.status}")
        option = next((o for o in dec.options if o.option_id == option_id), None)
        if option is None:
            raise KeyError(f"unknown option: {option_id}")

        target_drones = list(option.drone_ids) or self._swarm_members(dec.swarm_id)
        per_drone = option.per_drone_waypoints or {}

        if option.kind in ("FALLBACK", "REROUTE_BYPASS"):
            for did in target_drones:
                wps = per_drone.get(did) or option.waypoints
                if wps:
                    self.send(did, "REROUTE", ts, waypoints=list(wps), nav_mode="GNSS")
                    self.routes[did] = list(wps)
                    self._cleared.add(did)
        elif option.kind == "RETARGET_EMITTER":
            emitter_id = option.target_emitter_id or (
                dec.emitters[0].emitter_id if dec.emitters else None
            )
            for did in target_drones:
                wps = per_drone.get(did) or option.waypoints
                if wps:
                    self.send(did, "REROUTE", ts, waypoints=list(wps), nav_mode="ML_NAV")
                    self.routes[did] = list(wps)
                    self._cleared.add(did)
                    if emitter_id is not None:
                        self._retarget_assignments[did] = emitter_id
        elif option.kind == "PROCEED_ML_NAV":
            for did in target_drones:
                self._cleared.add(did)
                wps = per_drone.get(did)
                if wps:
                    self.send(did, "REROUTE", ts, waypoints=list(wps), nav_mode="ML_NAV")
                    self.routes[did] = list(wps)
                else:
                    tel = self.latest.get(did)
                    orig = self._original_routes.get(did)
                    if tel is not None and (
                        tel.mode == "ARRIVED" or (orig and self.routes.get(did) != orig)
                    ):
                        fallback_wps = (orig[-1:] if orig else None) or option.waypoints
                        if fallback_wps:
                            self.send(
                                did, "REROUTE", ts, waypoints=list(fallback_wps), nav_mode="ML_NAV"
                            )
                            self.routes[did] = list(fallback_wps)
                            continue
                    self.send(did, "SET_NAV_MODE", ts, nav_mode="ML_NAV")
                    if tel is not None and tel.mode == "HOLD":
                        self.send(did, "RESUME", ts)
        elif option.kind == "PROBE_TRIANGULATE":
            launched: set[str] = set()
            for did in target_drones:
                wps = per_drone.get(did) or option.waypoints
                if wps:
                    self.send(did, "REROUTE", ts, waypoints=list(wps), nav_mode="GNSS")
                    self.routes[did] = list(wps)
                    # Clear while departing the current rim; auto-rearms once in clean air
                    # so the probe stops cleanly if it hits a deeper rim on its flanking leg.
                    self._cleared.add(did)
                    self._edge_clean_streak[did] = 0
                    self._rim_halted.discard(did)
                    launched.add(did)
            dec.chosen_option_id = option.option_id
            dec.updated_ts = ts
            dec.status = "mapping"
            dec.summary = f"{dec.swarm_id}: flanking probes ({', '.join(sorted(launched))}) deployed"
            self._probe_drones[dec.decision_id] = launched
            self._decision_auto_refreshed.discard(dec.decision_id)
            return dec.model_copy(deep=True)

        dec.chosen_option_id = option.option_id
        dec.status = "executed"
        dec.resolved_ts = ts
        dec.updated_ts = ts
        self._open_decisions.pop(dec.swarm_id, None)
        self._probe_drones.pop(dec.decision_id, None)
        self._decision_jobs.pop(dec.decision_id, None)
        log.warning(
            "SWARM DECISION %s executed option %s (%s)",
            dec.decision_id,
            option.option_id,
            option.kind,
        )
        return dec.model_copy(deep=True)

    def dismiss_swarm_decision(
        self, decision_id: str, ts: float, resume: bool = True
    ) -> SwarmDecision:
        dec = self.swarm_decisions[decision_id]  # KeyError if unknown
        if dec.status not in OPEN_DECISION_STATUSES:
            raise ValueError(f"decision {decision_id} is already {dec.status}")
        dec.status = "dismissed"
        dec.resolved_ts = ts
        dec.updated_ts = ts
        self._open_decisions.pop(dec.swarm_id, None)
        self._probe_drones.pop(dec.decision_id, None)
        self._decision_jobs.pop(dec.decision_id, None)
        if resume:
            for did in dec.affected_drones:
                self._cleared.add(did)
                tel = self.latest.get(did)
                if tel is not None and tel.mode == "HOLD":
                    self.send(did, "RESUME", ts)
        return dec.model_copy(deep=True)

    def _apply(self, incident: Incident, answer: AgentAnswer, agent_name: str) -> None:
        incident.agent = agent_name
        incident.summary = answer.summary
        incident.explanation = answer.explanation
        incident.request = answer.request
        incident.avoid_x = answer.avoid_x
        incident.avoid_y = answer.avoid_y
        incident.avoid_radius_m = answer.avoid_radius_m
        if incident.status == "analyzing":
            incident.status = "awaiting_route"
        log.warning("incident %s [%s]: %s", incident.incident_id, agent_name, answer.summary)

    def _close(
        self,
        incident_id: str,
        status: str,
        ts: float,
        new_route: list[tuple[float, float]] | None = None,
    ) -> None:
        incident = self.incidents[incident_id]
        incident.status = status  # type: ignore[assignment]
        incident.resolved_ts = ts
        incident.new_route = new_route

    # ---- helpers ---------------------------------------------------------
    def _history_window(self) -> float:
        if self.detector is None:
            return 0.0
        from detector import DetectorConfig

        cfg = getattr(self.detector, "config", None)
        if not isinstance(cfg, DetectorConfig):
            cfg = DetectorConfig.model_validate(self.config.detector)
        return float(cfg.context_s + cfg.horizon_s) + HISTORY_MARGIN_S

    def _report_store_failure(self, what: str, exc: Exception) -> None:
        if not self._store_failed:
            log.error("store (%s): could not %s: %s", self.store.kind, what, exc)
        self._store_failed = True


def _failed(agent_name: str, exc: Exception) -> str:
    """Incident.agent label when the stub stood in, e.g. ``stub (mistral failed: timeout)``."""
    return f"stub ({agent_name.split(':')[0]} failed: {str(exc)[:200]})"


def _due(last: float | None, now: float, every: float) -> bool:
    return last is None or now - last >= every - 1e-9
