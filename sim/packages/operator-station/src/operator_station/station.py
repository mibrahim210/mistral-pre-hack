"""Operator station.

Per tick (see :meth:`OperatorStation.tick`):

1. Telemetry received from the drones is written to the store in batches.
2. Every ``detect_every_s`` the recent telemetry is read BACK from the store and handed to the
   detector, which compares a Timestral forecast with what was observed.
3. New anomalies are stored, logged and published on ``drone/<id>/alert``.
4. With ``auto_hold``, a fresh anomaly on a drone flying its mission stops it (HOLD) and opens
   an :class:`~sim_core.Incident`. The incident agent (see :mod:`operator_station.agent`)
   explains it, off the tick loop when it is slow, and recommends an action: a new route to
   the destination, a route back to a safe zone, or staying on hold. The operator accepts the
   proposed route (:meth:`OperatorStation.accept_proposal`), sends another one
   (:meth:`OperatorStation.set_route`) or dismisses the incident; with
   ``agent_autonomy = "execute"`` the station applies a proposed route itself as soon as the
   answer lands.

The station only ever sees telemetry (what the drone believes), never the true state. It knows
each drone's itinerary because it assigned it.
"""

from __future__ import annotations

import logging
import math
import uuid
from collections import deque
from collections.abc import Iterable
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
    SafeZoneConfig,
    SafeZoneInfo,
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
    threat_of,
)

if TYPE_CHECKING:
    from detector import Detector

log = logging.getLogger("sim.operator")

MAX_PENDING_ROWS = 20_000  # telemetry kept while the store is unreachable
ALERT_LOG_SIZE = 50
HISTORY_MARGIN_S = 16.0
INCIDENTS_SHOWN = 20  # open incidents plus the most recent closed ones
OPEN_STATUSES = ("analyzing", "awaiting_route")
ROUTE_ACTIONS = ("reroute", "return_to_safe_zone")  # agent actions that come with a route
LAUNCH_ZONE_PREFIX = "launch-"  # a drone's launch position as a safe zone: "launch-<drone_id>"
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
        *,
        safe_zones: Iterable[SafeZoneConfig | SafeZoneInfo] | None = None,
        world_width_m: float | None = None,
        world_height_m: float | None = None,
    ) -> None:
        """``routes``: the itinerary assigned to each drone. ``agent``: who explains incidents;
        by default what ``config.agent`` asks for, None for none. ``safe_zones``: the configured
        places a drone may be sent back to (each drone's launch position is added for the
        agent). ``world_width_m`` / ``world_height_m``: the map bounds a proposed route must
        stay within, None if unknown."""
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
        self.safe_zones: list[SafeZoneInfo] = [_zone_info(z) for z in safe_zones or ()]
        self.world_width_m = world_width_m
        self.world_height_m = world_height_m
        # Where each drone was launched from: the first waypoint of the route it was given at
        # launch. A later reroute does not move it.
        self._launch: dict[str, tuple[float, float]] = {
            k: v[0] for k, v in self.routes.items() if v
        }
        self._now: float | None = None  # time of the last tick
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
        """Record the itinerary a drone was given at launch (no command is sent). Its first
        waypoint is remembered as the drone's launch position."""
        self.routes[drone_id] = [(float(x), float(y)) for x, y in waypoints]
        if self.routes[drone_id]:
            self._launch[drone_id] = self.routes[drone_id][0]

    def forget(self, drone_id: str, ts: float) -> None:
        """A drone left the fleet: drop what is held about it and close its open incident."""
        incident_id = self._open.pop(drone_id, None)
        if incident_id is not None:
            self._close(incident_id, "dismissed", ts)
        for held in (self.latest, self.routes, self._launch, self._active, self._forecasts):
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

    def accept_proposal(self, incident_id: str, ts: float) -> Incident:
        """Apply the agent's proposal: send the drone the proposed route (REROUTE), which
        resolves the incident, and record the action in ``applied_action``.

        KeyError for an unknown incident. ValueError if the incident is not awaiting a route,
        if the agent proposed no route (it recommended a hold, or there is no agent), or if
        the drone can no longer take a route (landing or landed); the incident is then left
        as it was.
        """
        incident = self.incidents[incident_id]
        if incident.status != "awaiting_route":
            raise ValueError(
                f"incident {incident_id} is {incident.status}: there is no proposal to accept"
            )
        action, route = incident.action, incident.proposed_route
        if action not in ROUTE_ACTIONS or not route:
            raise ValueError(
                f"incident {incident_id} has no proposed route to accept"
                + (f" (the agent recommends {action})" if action else "")
            )
        self.set_route(incident.drone_id, route, ts)
        incident.applied_action = action
        log.warning("incident %s: %s applied for %s", incident_id, action, incident.drone_id)
        return incident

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
        self._now = ts
        self.poll_agents(ts)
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
            threat=threat_of(anomalies),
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
            threat=incident.threat or "interference",
            world_width_m=self.world_width_m,
            world_height_m=self.world_height_m,
            safe_zones=self._safe_zones_for(drone_id),
        )
        if agent.synchronous:
            try:
                answer = agent.analyze(ctx)
            except Exception as exc:  # noqa: BLE001 - an agent must never stop the run
                self._apply(incident, StubAgent().analyze(ctx), _failed(agent.name, exc))
            else:
                self._apply(incident, answer, agent.name)
            self._execute(incident, ts)
            return
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")
        future = self._executor.submit(agent.analyze, ctx)
        future.ctx = ctx  # type: ignore[attr-defined]  # kept for the stub fallback
        self._jobs[incident_id] = future

    def _safe_zones_for(self, drone_id: str) -> list[SafeZoneInfo]:
        """The configured safe zones plus the drone's launch position, if known."""
        zones = [z.model_copy() for z in self.safe_zones]
        launch = self._launch.get(drone_id)
        if launch is not None:
            zones.append(
                SafeZoneInfo(zone_id=f"{LAUNCH_ZONE_PREFIX}{drone_id}", x=launch[0], y=launch[1])
            )
        return zones

    def poll_agents(self, ts: float | None = None) -> bool:
        """Apply the agent answers that have landed. True if any incident changed.

        ``ts`` is the current simulated time, used when ``agent_autonomy = "execute"`` sends
        a proposed route; without it the time of the last tick is used.
        """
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
            self._execute(incident, ts)
            changed = True
        return changed

    def wait_agents(self, timeout: float | None = None, ts: float | None = None) -> bool:
        """Block until the pending agent calls finish (or ``timeout``), then apply them.
        ``ts``: see :meth:`poll_agents`."""
        if self._jobs:
            wait_futures(list(self._jobs.values()), timeout=timeout)
        return self.poll_agents(ts)

    def _execute(self, incident: Incident, ts: float | None) -> None:
        """With ``agent_autonomy = "execute"``, apply the route the agent just proposed, as an
        accept by the operator would. Nothing to do for a hold, or for an incident the operator
        closed while the agent was working."""
        if self.config.agent_autonomy != "execute":
            return
        if incident.status != "awaiting_route" or not incident.proposed_route:
            return
        if ts is None:
            ts = self._now if self._now is not None else incident.opened_ts
        try:
            self.accept_proposal(incident.incident_id, ts)
        except ValueError as exc:  # e.g. the drone is landing: left to the operator
            log.warning("incident %s: proposal not applied: %s", incident.incident_id, exc)

    def _apply(self, incident: Incident, answer: AgentAnswer, agent_name: str) -> None:
        incident.agent = agent_name
        incident.summary = answer.summary
        incident.explanation = answer.explanation
        incident.request = answer.request
        incident.avoid_x = answer.avoid_x
        incident.avoid_y = answer.avoid_y
        incident.avoid_radius_m = answer.avoid_radius_m
        route = _route_of(answer)
        if route is None:
            if answer.action in ROUTE_ACTIONS:
                log.warning("incident %s: %s proposed without a usable route; holding",
                            incident.incident_id, answer.action)  # fmt: skip
            incident.action = "hold"
            incident.proposed_route = None
            incident.safe_zone_id = None
        else:
            incident.action = answer.action
            incident.proposed_route = route
            incident.safe_zone_id = (
                answer.safe_zone_id if answer.action == "return_to_safe_zone" else None
            )
        if incident.status == "analyzing":
            incident.status = "awaiting_route"
        log.warning("incident %s [%s] %s: %s", incident.incident_id, agent_name, incident.action,
                    answer.summary)  # fmt: skip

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


def _zone_info(zone: SafeZoneConfig | SafeZoneInfo) -> SafeZoneInfo:
    if isinstance(zone, SafeZoneInfo):
        return zone.model_copy()
    return SafeZoneInfo(zone_id=zone.id, x=zone.x, y=zone.y, radius_m=zone.radius_m)


def _route_of(answer: AgentAnswer) -> list[tuple[float, float]] | None:
    """The route an answer proposes, or None when it has none worth sending: the action is a
    hold, or a route action came without waypoints or with coordinates that are not numbers."""
    if answer.action not in ROUTE_ACTIONS or not answer.waypoints:
        return None
    route = [(float(x), float(y)) for x, y in answer.waypoints]
    if not all(math.isfinite(v) for point in route for v in point):
        return None
    return route


def _failed(agent_name: str, exc: Exception) -> str:
    """Incident.agent label when the stub stood in, e.g. ``stub (mistral failed: timeout)``."""
    return f"stub ({agent_name.split(':')[0]} failed: {str(exc)[:200]})"


def _due(last: float | None, now: float, every: float) -> bool:
    return last is None or now - last >= every - 1e-9
