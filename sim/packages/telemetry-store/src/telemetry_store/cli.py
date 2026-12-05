"""``sim-db``: check the connection, create the tables, look at what was stored."""

from __future__ import annotations

import argparse
import os
import sys

from . import schema
from .store import ClickHouseSettings, ClickHouseStore, load_env


def _settings_or_none() -> ClickHouseSettings | None:
    return ClickHouseSettings.from_env()


def _not_configured() -> int:
    print(
        "ClickHouse is not configured: CLICKHOUSE_HOST is empty.\n"
        "Copy sim/.env.example to sim/.env and fill in CLICKHOUSE_HOST and CLICKHOUSE_PASSWORD.\n"
        "Without it the simulation uses the in-memory store.",
        file=sys.stderr,
    )
    return 2


def _connect(settings: ClickHouseSettings) -> ClickHouseStore | None:
    try:
        return ClickHouseStore(settings)
    except ConnectionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return None


def _cmd_check(_args: argparse.Namespace) -> int:
    settings = _settings_or_none()
    if settings is None:
        print("store: memory (CLICKHOUSE_HOST not set)")
        return _not_configured()
    forced = os.environ.get("SIM_FORCE_MEMORY_STORE", "").strip() == "1"
    print(f"store: {'memory (SIM_FORCE_MEMORY_STORE=1)' if forced else 'clickhouse'}")
    print(f"host: {settings.host}:{settings.port}  secure: {settings.secure}")
    print(f"database: {settings.database}  user: {settings.username}")
    store = _connect(settings)
    if store is None:
        return 1
    try:
        version = store.command("SELECT version()")
    except Exception as exc:  # noqa: BLE001
        print(
            f"error: query failed on {settings.host}: {type(exc).__name__}: {exc}", file=sys.stderr
        )
        return 1
    finally:
        store.close()
    print(f"connected, ClickHouse version {version}")
    return 0


def _cmd_init(_args: argparse.Namespace) -> int:
    settings = _settings_or_none()
    if settings is None:
        return _not_configured()
    store = _connect(settings)
    if store is None:
        return 1
    try:
        store.init_schema()
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()
    print("tables ready in database", settings.database)
    for name in schema.TABLES:
        print(" ", name)
    return 0


def _cmd_schema(_args: argparse.Namespace) -> int:
    print(schema.schema_sql(), end="")
    return 0


def _cmd_tail(args: argparse.Namespace) -> int:
    settings = _settings_or_none()
    if settings is None:
        return _not_configured()
    store = _connect(settings)
    if store is None:
        return 1
    try:
        run_id = args.run
        if not run_id:
            rows = store.query_rows(
                f"SELECT run_id FROM {schema.TELEMETRY_TABLE} ORDER BY ts DESC LIMIT 1"
            )
            if not rows:
                print("no telemetry stored yet")
                return 0
            run_id = rows[0][0]
        print(f"run: {run_id}")
        tele = store.query_rows(
            "SELECT ts, drone_id, x, y, fix_valid, mode, avg_cn0, min_cn0, sat_count "
            f"FROM {schema.TELEMETRY_TABLE} WHERE run_id = {{run_id:String}} "
            "ORDER BY ts DESC LIMIT {limit:UInt32}",
            {"run_id": run_id, "limit": args.limit},
        )
        print("-- telemetry (latest first)")
        for r in tele:
            ts, drone, x, y, fix, mode, avg, mn, n = r
            print(
                f"{ts}  {drone:<10} x={x:9.1f} y={y:9.1f} fix={int(fix)} {mode:<8} "
                f"avg_cn0={avg} min_cn0={mn} sats={n}"
            )
        print("-- anomalies (oldest first)")
        for a in store.fetch_anomalies(run_id, args.limit):
            print(
                f"t={a.ts:8.1f}  {a.drone_id:<10} {a.kind:<18} {a.signal} "
                f"score={a.score:.2f} obs={a.observed} pred={a.predicted}  {a.message}"
            )
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sim-db", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="show the configuration and test the connection").set_defaults(
        func=_cmd_check
    )
    sub.add_parser("init", help="create the tables").set_defaults(func=_cmd_init)
    sub.add_parser("schema", help="print the DDL").set_defaults(func=_cmd_schema)
    tail = sub.add_parser("tail", help="latest telemetry and anomalies")
    tail.add_argument("--run", default=None, help="run id (default: the latest run)")
    tail.add_argument("--limit", type=int, default=20)
    tail.set_defaults(func=_cmd_tail)
    args = parser.parse_args(argv)
    load_env()
    raise SystemExit(args.func(args))
