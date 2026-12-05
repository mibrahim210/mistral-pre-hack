"""Message bus. Components only ever talk through this interface.

v1 is in-process and synchronous: ``publish`` calls every matching handler before returning,
which keeps a run deterministic. A networked implementation can replace it later.
"""

from __future__ import annotations

from collections.abc import Callable
from fnmatch import fnmatchcase
from typing import Protocol

from pydantic import BaseModel

Handler = Callable[[str, BaseModel], None]


class Bus(Protocol):
    def publish(self, topic: str, message: BaseModel) -> None: ...

    def subscribe(self, pattern: str, handler: Handler) -> None:
        """``pattern`` may use ``*`` as a wildcard, e.g. ``drone/*/state``."""
        ...


class InProcessBus:
    def __init__(self) -> None:
        self._subs: list[tuple[str, Handler]] = []

    def publish(self, topic: str, message: BaseModel) -> None:
        for pattern, handler in list(self._subs):
            if pattern == topic or fnmatchcase(topic, pattern):
                handler(topic, message)

    def subscribe(self, pattern: str, handler: Handler) -> None:
        self._subs.append((pattern, handler))


class Topics:
    """Topic names. ``drone_id`` may be ``"*"`` when subscribing."""

    @staticmethod
    def state(drone_id: str) -> str:
        return f"drone/{drone_id}/state"

    @staticmethod
    def interference(drone_id: str) -> str:
        return f"drone/{drone_id}/interference"

    @staticmethod
    def gnss(drone_id: str) -> str:
        return f"drone/{drone_id}/gnss"

    @staticmethod
    def telemetry(drone_id: str) -> str:
        return f"drone/{drone_id}/telemetry"

    @staticmethod
    def command(drone_id: str) -> str:
        return f"drone/{drone_id}/command"

    @staticmethod
    def alert(drone_id: str) -> str:
        return f"drone/{drone_id}/alert"
