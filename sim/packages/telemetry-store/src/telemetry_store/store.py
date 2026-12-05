"""INTERFACE STUB - to be implemented. Keep the public names and signatures unchanged."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel
from sim_core import Anomaly, RunInfo, Telemetry


def xy_to_latlon(x: float, y: float, origin_lat: float, origin_lon: float) -> tuple[float, float]:
    """Flat-earth conversion of metres east/north of the origin to latitude/longitude."""
    raise NotImplementedError


def load_env(path: str | Path | None = None) -> None:
    """Load ``KEY=value`` lines from a ``.env`` file into ``os.environ`` without overriding
    variables that are already set. Default: the nearest ``.env`` walking up from the cwd."""
    raise NotImplementedError


class ClickHouseSettings(BaseModel):
    host: str
    port: int = 8443
    username: str = "default"
    password: str = ""
    database: str = "default"
    secure: bool = True

    @classmethod
    def from_env(cls) -> ClickHouseSettings | None:
        """From CLICKHOUSE_HOST/PORT/USER/PASSWORD/DATABASE/SECURE. None if no host is set."""
        raise NotImplementedError


class TelemetryStore(Protocol):
    kind: str  # "memory" or "clickhouse"

    def init_schema(self) -> None:
        """Create the tables if they do not exist. Safe to call repeatedly."""
        ...

    def insert_telemetry(self, run: RunInfo, rows: list[Telemetry]) -> None: ...

    def insert_anomalies(self, run: RunInfo, rows: list[Anomaly]) -> None: ...

    def fetch_telemetry(
        self,
        run_id: str,
        since_ts: float,
        until_ts: float,
        drone_ids: list[str] | None = None,
    ) -> dict[str, list[Telemetry]]:
        """Telemetry with ``since_ts <= ts <= until_ts`` per drone, oldest first.
        ``sats`` is left empty: the detector works on the aggregates."""
        ...

    def fetch_anomalies(self, run_id: str, limit: int = 100) -> list[Anomaly]:
        """Most recent anomalies of a run, oldest first."""
        ...

    def close(self) -> None: ...


class MemoryStore:
    kind = "memory"

    def __init__(self) -> None:
        raise NotImplementedError


class ClickHouseStore:
    kind = "clickhouse"

    def __init__(self, settings: ClickHouseSettings) -> None:
        raise NotImplementedError


def make_store(kind: Literal["auto", "memory", "clickhouse"] = "auto") -> TelemetryStore:
    """``auto``: ClickHouse when configured, else memory. Calls ``load_env()`` first.
    ``SIM_FORCE_MEMORY_STORE=1`` in the environment forces memory for ``auto`` (tests)."""
    raise NotImplementedError
