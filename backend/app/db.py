"""ClickHouse access: tables for live replay data, forecasts, runs and the append-only audit log."""
import json
import threading
from datetime import datetime, timezone

import clickhouse_connect

from .config import get_settings

_lock = threading.RLock()
_client = None

DDL = [
    """CREATE TABLE IF NOT EXISTS runs (
        run_id String, scenario_id LowCardinality(String), speed Float32,
        replay_start DateTime64(3, 'UTC'), replay_end DateTime64(3, 'UTC'),
        started_wall DateTime64(3, 'UTC'), settings String
    ) ENGINE = MergeTree ORDER BY (run_id)""",
    """CREATE TABLE IF NOT EXISTS gnss_live (
        run_id String, scenario_id LowCardinality(String),
        ts DateTime64(3, 'UTC') COMMENT 'recorded GPS time', wall_ts DateTime64(3, 'UTC'),
        avg_cn0 Nullable(Float32), min_cn0 Nullable(Float32), cn0_std Nullable(Float32),
        sat_count Nullable(Float32), no_obs UInt8, gap UInt8
    ) ENGINE = MergeTree ORDER BY (run_id, ts)""",
    """CREATE TABLE IF NOT EXISTS forecasts (
        run_id String, scenario_id LowCardinality(String),
        cutoff_ts DateTime64(3, 'UTC') COMMENT 'evidence cutoff, recorded GPS time',
        step UInt16, target_ts DateTime64(3, 'UTC'),
        q10 Nullable(Float32), q50 Nullable(Float32), q90 Nullable(Float32),
        model LowCardinality(String), context_s UInt16, latency_ms Float32
    ) ENGINE = MergeTree ORDER BY (scenario_id, run_id, cutoff_ts, step)""",
    """CREATE TABLE IF NOT EXISTS action_events (
        run_id String, proposal_id String, event LowCardinality(String),
        actor LowCardinality(String), wall_ts DateTime64(3, 'UTC'),
        recorded_ts Nullable(DateTime64(3, 'UTC')), trace_id String, detail String
    ) ENGINE = MergeTree ORDER BY (run_id, wall_ts)""",
]


def client():
    global _client
    with _lock:
        if _client is None:
            s = get_settings()
            _client = clickhouse_connect.get_client(
                host=s.clickhouse_host, port=s.clickhouse_port,
                username=s.clickhouse_user, password=s.clickhouse_password)
            for ddl in DDL:
                _client.command(ddl)
        return _client


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def query(sql: str, params: dict | None = None):
    with _lock:
        return list(client().query(sql, parameters=params or {}).named_results())


def insert(table: str, rows: list[list], columns: list[str]):
    if rows:
        with _lock:
            client().insert(table, rows, column_names=columns)


def log_event(run_id: str, proposal_id: str, event: str, actor: str,
              detail: dict | None = None, recorded_ts: datetime | None = None, trace_id: str = ""):
    """Append-only audit log. Never updated in place."""
    insert("action_events",
           [[run_id, proposal_id, event, actor, now_utc(), recorded_ts, trace_id,
             json.dumps(detail or {}, default=str)]],
           ["run_id", "proposal_id", "event", "actor", "wall_ts", "recorded_ts", "trace_id", "detail"])
