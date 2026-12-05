"""Minimal operator: keeps the latest telemetry per drone and can send commands."""

from __future__ import annotations

from collections.abc import Callable

from sim_core import Bus, Command, Telemetry, Topics

__all__ = ["OperatorStub"]


class OperatorStub:
    def __init__(self, bus: Bus, on_telemetry: Callable[[Telemetry], None] | None = None) -> None:
        self._bus = bus
        self._on_telemetry = on_telemetry
        self.latest: dict[str, Telemetry] = {}
        self.received = 0
        bus.subscribe(Topics.telemetry("*"), self._handle)

    def _handle(self, _topic: str, message) -> None:
        assert isinstance(message, Telemetry)
        self.latest[message.drone_id] = message
        self.received += 1
        if self._on_telemetry:
            self._on_telemetry(message)

    def send(self, drone_id: str, action: str, ts: float) -> Command:
        command = Command(ts=ts, drone_id=drone_id, action=action)  # type: ignore[arg-type]
        self._bus.publish(Topics.command(drone_id), command)
        return command
