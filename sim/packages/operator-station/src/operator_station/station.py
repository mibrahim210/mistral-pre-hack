"""Operator station.

Per tick (see :meth:`OperatorStation.tick`):

1. Telemetry received from the drones is written to the store in batches.
2. Every ``detect_every_s`` the recent telemetry is read BACK from the store and handed to the
   detector, which compares a Timestral forecast with what was observed.
3. New anomalies are stored, logged and published on ``drone/<id>/alert``.

The station only ever sees telemetry (what the drone believes), never the true state.
"""

from __future__ import annotations

import logging
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sim_core import (
    Anomaly,
    Bus,
    Command,
    ForecastBand,
    OperatorConfig,
    RunInfo,
    Scenario,
    Telemetry,
    Topics,
)
from telemetry_store import TelemetryStore

if TYPE_CHECKING:
    from detector import Detector

log = logging.getLogger("sim.operator")

MAX_PENDING_ROWS = 20_000  # telemetry kept while the store is unreachable
ALERT_LOG_SIZE = 50
HISTORY_MARGIN_S = 16.0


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
    ) -> None:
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

    # ---- outputs ---------------------------------------------------------
    def anomalies(self, drone_id: str) -> list[Anomaly]:
        """Anomalies currently raised for a drone."""
        return list(self._active.get(drone_id, []))

    def forecasts(self, drone_id: str) -> list[ForecastBand]:
        return list(self._forecasts.get(drone_id, []))

    # ---- the loop --------------------------------------------------------
    def tick(self, ts: float) -> None:
        """Call once per simulated tick, after the drones have reported."""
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
        results = self.detector.check(histories, ts)
        fresh: list[Anomaly] = []
        for drone_id, result in results.items():
            before = {(a.signal, a.kind) for a in self._active.get(drone_id, [])}
            fresh.extend(a for a in result.anomalies if (a.signal, a.kind) not in before)
            self._active[drone_id] = list(result.anomalies)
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
        try:
            self.store.insert_anomalies(self.run, fresh)
        except Exception as exc:  # noqa: BLE001 - see flush
            self._report_store_failure("write anomalies", exc)

    def close(self) -> None:
        self.flush()
        self.store.close()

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


def _due(last: float | None, now: float, every: float) -> bool:
    return last is None or now - last >= every - 1e-9
