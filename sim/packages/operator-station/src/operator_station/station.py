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
    ForecastBand,
    Incident,
    OperatorConfig,
    RunInfo,
    Scenario,
    Telemetry,
    Topics,
)
from telemetry_store import TelemetryStore

from .agent import (
    AgentAnswer,
    IncidentAgent,
    IncidentContext,
    StubAgent,
    make_agent,
    summarize_telemetry,
)

if TYPE_CHECKING:
    from detector import Detector

log = logging.getLogger("sim.operator")

MAX_PENDING_ROWS = 20_000  # telemetry kept while the store is unreachable
ALERT_LOG_SIZE = 50
HISTORY_MARGIN_S = 16.0
INCIDENTS_SHOWN = 20  # open incidents plus the most recent closed ones
OPEN_STATUSES = ("analyzing", "awaiting_route")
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
    ) -> None:
        """``routes``: the itinerary assigned to each drone. ``agent``: who explains incidents;
        by default what ``config.agent`` asks for, None for none."""
        self._bus = bus
        self.store = store
        self.run = run
        self.config = config or OperatorConfig()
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
        self._store_failed = False
        self._history_s = self._history_window()
        self.routes: dict[str, list[tuple[float, float]]] = {
            k: [(float(x), float(y)) for x, y in v] for k, v in (routes or {}).items()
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
        bus.subscribe(Topics.telemetry("*"), self._on_telemetry)

    # ---- inputs ----------------------------------------------------------
    def _on_telemetry(self, _topic: str, message) -> None:
        assert isinstance(message, Telemetry)
        self.latest[message.drone_id] = message
        self.received += 1
        self._pending.append(message)
        if len(self._pending) > MAX_PENDING_ROWS:
            del self._pending[: len(self._pending) - MAX_PENDING_ROWS]

    def send(self, drone_id: str, action: str, ts: float) -> Command:
        command = Command(ts=ts, drone_id=drone_id, action=action)  # type: ignore[arg-type]
        self._bus.publish(Topics.command(drone_id), command)
        return command

    def assign_route(self, drone_id: str, waypoints: list[tuple[float, float]]) -> None:
        """Record the itinerary a drone was given at launch (no command is sent)."""
        self.routes[drone_id] = [(float(x), float(y)) for x, y in waypoints]

    def forget(self, drone_id: str, ts: float) -> None:
        """A drone left the fleet: drop what is held about it and close its open incident."""
        incident_id = self._open.pop(drone_id, None)
        if incident_id is not None:
            self._close(incident_id, "dismissed", ts)
        for held in (self.latest, self.routes, self._active, self._forecasts):
            held.pop(drone_id, None)
        self._cleared.discard(drone_id)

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

    # ---- the loop --------------------------------------------------------
    def tick(self, ts: float) -> None:
        """Call once per simulated tick, after the drones have reported."""
        self.poll_agents()
        detect_due = self.detector is not None and _due(
            self._last_detect, ts, self.config.detect_every_s
        )
        if detect_due or _due(self._last_flush, ts, self.config.flush_every_s):
            self.flush(ts)
        if detect_due:
            self.detect(ts)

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
            if not result.anomalies:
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
        """Apply the agent answers that have landed. True if any incident changed."""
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
        return changed

    def wait_agents(self, timeout: float | None = None) -> bool:
        """Block until the pending agent calls finish (or ``timeout``), then apply them."""
        if self._jobs:
            wait_futures(list(self._jobs.values()), timeout=timeout)
        return self.poll_agents()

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
