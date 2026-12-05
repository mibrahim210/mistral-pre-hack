"""Store for drone telemetry and anomalies: ClickHouse, or in memory when not configured."""

from __future__ import annotations

import math
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlparse

from pydantic import BaseModel
from sim_core import Anomaly, RunInfo, Telemetry

from . import schema

_M_PER_DEG_LAT = 111_320.0


def xy_to_latlon(x: float, y: float, origin_lat: float, origin_lon: float) -> tuple[float, float]:
    """Flat-earth conversion of metres east/north of the origin to latitude/longitude."""
    lat = origin_lat + y / _M_PER_DEG_LAT
    lon = origin_lon + x / (_M_PER_DEG_LAT * math.cos(math.radians(origin_lat)))
    return lat, lon


def _find_env_file() -> Path | None:
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        candidate = d / ".env"
        if candidate.is_file():
            return candidate
    return None


def load_env(path: str | Path | None = None) -> None:
    """Load ``KEY=value`` lines from a ``.env`` file into ``os.environ`` without overriding
    variables that are already set. Default: the nearest ``.env`` walking up from the cwd."""
    env_file = Path(path) if path is not None else _find_env_file()
    if env_file is None or not env_file.is_file():
        return
    try:
        text = env_file.read_text(encoding="utf-8")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            # unquoted: an inline comment starts at " #"
            cut = value.find(" #")
            if cut != -1:
                value = value[:cut].rstrip()
        if key not in os.environ:
            os.environ[key] = value


def _parse_bool(value: str, default: bool) -> bool:
    v = value.strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    return default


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
        raw_host = os.environ.get("CLICKHOUSE_HOST", "").strip()
        if not raw_host:
            return None
        host = raw_host
        url_port: int | None = None
        if "://" in raw_host:
            parsed = urlparse(raw_host)
            host = parsed.hostname or ""
            url_port = parsed.port
        elif ":" in raw_host:
            h, _, p = raw_host.rpartition(":")
            if p.isdigit():
                host, url_port = h, int(p)
        host = host.strip().rstrip("/")
        if not host:
            return None
        port_env = os.environ.get("CLICKHOUSE_PORT", "").strip()
        port = int(port_env) if port_env else (url_port or 8443)
        return cls(
            host=host,
            port=port,
            username=os.environ.get("CLICKHOUSE_USER", "").strip() or "default",
            password=os.environ.get("CLICKHOUSE_PASSWORD", ""),
            database=os.environ.get("CLICKHOUSE_DATABASE", "").strip() or "default",
            secure=_parse_bool(os.environ.get("CLICKHOUSE_SECURE", ""), True),
        )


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


def _strip_sats(t: Telemetry) -> Telemetry:
    return t.model_copy(update={"sats": []})


class MemoryStore:
    kind = "memory"

    def __init__(self) -> None:
        self._telemetry: dict[str, list[Telemetry]] = {}  # run_id -> rows, insertion order
        self._anomalies: dict[str, list[Anomaly]] = {}

    def init_schema(self) -> None:
        return None

    def insert_telemetry(self, run: RunInfo, rows: list[Telemetry]) -> None:
        if not rows:
            return
        self._telemetry.setdefault(run.run_id, []).extend(_strip_sats(r) for r in rows)

    def insert_anomalies(self, run: RunInfo, rows: list[Anomaly]) -> None:
        if not rows:
            return
        self._anomalies.setdefault(run.run_id, []).extend(r.model_copy() for r in rows)

    def fetch_telemetry(
        self,
        run_id: str,
        since_ts: float,
        until_ts: float,
        drone_ids: list[str] | None = None,
    ) -> dict[str, list[Telemetry]]:
        wanted = set(drone_ids) if drone_ids is not None else None
        out: dict[str, list[Telemetry]] = {}
        for t in self._telemetry.get(run_id, []):
            if not since_ts <= t.ts <= until_ts:
                continue
            if wanted is not None and t.drone_id not in wanted:
                continue
            out.setdefault(t.drone_id, []).append(t.model_copy())
        for rows in out.values():
            rows.sort(key=lambda t: t.ts)  # stable
        return out

    def fetch_anomalies(self, run_id: str, limit: int = 100) -> list[Anomaly]:
        rows = sorted(self._anomalies.get(run_id, []), key=lambda a: a.ts)
        if limit <= 0:
            return []
        return [a.model_copy() for a in rows[-limit:]]

    def close(self) -> None:
        return None


def _abs_time(run: RunInfo, sim_ts: float) -> datetime:
    start = run.start_time
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    return start + timedelta(seconds=sim_ts)


_SQL_TELEMETRY = (
    "SELECT drone_id, sim_ts, x, y, fix_valid, mode, avg_cn0, min_cn0, cn0_std, sat_count "
    f"FROM {schema.TELEMETRY_TABLE} "
    "WHERE run_id = {run_id:String} AND sim_ts >= {since:Float64} AND sim_ts <= {until:Float64}"
)
_SQL_TELEMETRY_ORDER = " ORDER BY drone_id, ts, sim_ts"
_SQL_TELEMETRY_DRONES = " AND drone_id IN {drones:Array(String)}"
_SQL_ANOMALIES = (
    "SELECT sim_ts, drone_id, signal, kind, score, observed, predicted, lo, hi, message "
    f"FROM {schema.ANOMALIES_TABLE} WHERE run_id = {{run_id:String}} "
    "ORDER BY ts DESC, sim_ts DESC LIMIT {limit:UInt32}"
)


class ClickHouseStore:
    kind = "clickhouse"

    def __init__(self, settings: ClickHouseSettings) -> None:
        import clickhouse_connect

        self.settings = settings
        try:
            self._client = clickhouse_connect.get_client(
                host=settings.host,
                port=settings.port,
                username=settings.username,
                password=settings.password,
                database=settings.database,
                secure=settings.secure,
            )
        except Exception as exc:  # noqa: BLE001
            raise ConnectionError(
                f"cannot connect to ClickHouse at {settings.host}:{settings.port} "
                f"(user {settings.username!r}, database {settings.database!r}): "
                f"{type(exc).__name__}: {_scrub(str(exc), settings.password)}"
            ) from None

    def init_schema(self) -> None:
        for ddl in schema.DDL:
            self._client.command(ddl)

    def insert_telemetry(self, run: RunInfo, rows: list[Telemetry]) -> None:
        if not rows:
            return
        tele: list[list] = []
        sats: list[list] = []
        for t in rows:
            ts = _abs_time(run, t.ts)
            lat, lon = xy_to_latlon(t.x, t.y, run.origin_lat, run.origin_lon)
            tele.append(
                [
                    ts,
                    run.run_id,
                    run.scenario,
                    t.drone_id,
                    t.ts,
                    t.x,
                    t.y,
                    lat,
                    lon,
                    int(t.fix_valid),
                    t.mode,
                    t.avg_cn0,
                    t.min_cn0,
                    t.cn0_std,
                    t.sat_count,
                ]
            )
            for s in t.sats:
                sats.append(
                    [
                        ts,
                        run.run_id,
                        t.drone_id,
                        t.ts,
                        s.sat_id,
                        s.system,
                        s.band,
                        s.cn0_dbhz,
                        int(s.tracked),
                    ]
                )
        self._client.insert(
            schema.TELEMETRY_TABLE, tele, column_names=list(schema.TELEMETRY_COLUMNS)
        )
        if sats:
            self._client.insert(
                schema.SAT_OBS_TABLE, sats, column_names=list(schema.SAT_OBS_COLUMNS)
            )

    def insert_anomalies(self, run: RunInfo, rows: list[Anomaly]) -> None:
        if not rows:
            return
        data = [
            [
                _abs_time(run, a.ts),
                run.run_id,
                a.drone_id,
                a.ts,
                a.signal,
                a.kind,
                a.score,
                a.observed,
                a.predicted,
                a.lo,
                a.hi,
                a.message,
            ]
            for a in rows
        ]
        self._client.insert(schema.ANOMALIES_TABLE, data, column_names=list(schema.ANOMALY_COLUMNS))

    def fetch_telemetry(
        self,
        run_id: str,
        since_ts: float,
        until_ts: float,
        drone_ids: list[str] | None = None,
    ) -> dict[str, list[Telemetry]]:
        if drone_ids is not None and not drone_ids:
            return {}
        params: dict = {"run_id": run_id, "since": since_ts, "until": until_ts}
        sql = _SQL_TELEMETRY
        if drone_ids is not None:
            sql += _SQL_TELEMETRY_DRONES
            params["drones"] = list(drone_ids)
        result = self._client.query(sql + _SQL_TELEMETRY_ORDER, parameters=params)
        out: dict[str, list[Telemetry]] = {}
        for r in result.result_rows:
            drone_id, sim_ts, x, y, fix, mode, avg, mn, std, count = r
            out.setdefault(drone_id, []).append(
                Telemetry(
                    ts=sim_ts,
                    drone_id=drone_id,
                    x=x,
                    y=y,
                    fix_valid=bool(fix),
                    mode=mode,
                    avg_cn0=avg,
                    min_cn0=mn,
                    cn0_std=std,
                    sat_count=int(count),
                )
            )
        return out

    def fetch_anomalies(self, run_id: str, limit: int = 100) -> list[Anomaly]:
        if limit <= 0:
            return []
        result = self._client.query(_SQL_ANOMALIES, parameters={"run_id": run_id, "limit": limit})
        out = [
            Anomaly(
                ts=r[0],
                drone_id=r[1],
                signal=r[2],
                kind=r[3],
                score=r[4],
                observed=r[5],
                predicted=r[6],
                lo=r[7],
                hi=r[8],
                message=r[9],
            )
            for r in result.result_rows
        ]
        out.reverse()
        return out

    def command(self, sql: str):
        """Run a statement (used by ``sim-db check``)."""
        return self._client.command(sql)

    def query_rows(self, sql: str, parameters: dict | None = None) -> list[tuple]:
        """Run a read query and return its rows (used by ``sim-db tail`` and the README)."""
        return list(self._client.query(sql, parameters=parameters).result_rows)

    def close(self) -> None:
        self._client.close()


def _scrub(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


_MISSING_MSG = (
    "ClickHouse is not configured. Set these variables (in sim/.env or the environment): "
    "CLICKHOUSE_HOST (required), CLICKHOUSE_PORT (8443), CLICKHOUSE_USER (default), "
    "CLICKHOUSE_PASSWORD, CLICKHOUSE_DATABASE (default), CLICKHOUSE_SECURE (true). "
    "See sim/.env.example."
)


def make_store(kind: Literal["auto", "memory", "clickhouse"] = "auto") -> TelemetryStore:
    """``auto``: ClickHouse when configured, else memory. Calls ``load_env()`` first.
    ``SIM_FORCE_MEMORY_STORE=1`` in the environment forces memory for ``auto`` (tests)."""
    load_env()
    store: TelemetryStore
    if kind == "memory":
        store = MemoryStore()
    elif kind == "clickhouse":
        settings = ClickHouseSettings.from_env()
        if settings is None:
            raise RuntimeError(_MISSING_MSG)
        store = ClickHouseStore(settings)
    else:
        settings = ClickHouseSettings.from_env()
        if settings is None or os.environ.get("SIM_FORCE_MEMORY_STORE", "").strip() == "1":
            store = MemoryStore()
        else:
            store = ClickHouseStore(settings)
    store.init_schema()
    return store
