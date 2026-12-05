# telemetry-store

Persists drone telemetry and anomalies in ClickHouse, and reads them back for anomaly detection.
Without ClickHouse it falls back to an in-memory store with the same interface.

## Connect ClickHouse Cloud

1. `cp .env.example .env` (in `sim/`; `.env` is git-ignored, never commit it).
2. In ClickHouse Cloud open your service, click Connect, choose HTTPS. Put the host in
   `CLICKHOUSE_HOST`, and the password in `CLICKHOUSE_PASSWORD` (port 8443 and user `default`
   are the defaults).
3. `uv run sim-db check` prints the host, database and user (never the password), connects and
   runs `SELECT version()`.
4. `uv run sim-db init` creates the three tables (also done automatically when a run starts).
5. After a run, `uv run sim-db tail [--run RUN_ID] [--limit N]` shows what was stored.

`uv run sim-db schema` prints the DDL. Store selection: `auto` uses ClickHouse when
`CLICKHOUSE_HOST` is set, else memory; `SIM_FORCE_MEMORY_STORE=1` forces memory.

## Schema

Defined in `src/telemetry_store/schema.py`, mirrored in `schema.sql` (a test keeps them equal).

- `drone_telemetry`: one row per drone per message. `ts` is the wall-clock time
  (`run.start_time + sim_ts`), `x`/`y` the drone's estimated position in metres, `lat`/`lon` the
  same converted from the run origin, plus `fix_valid`, `mode`, C/N0 aggregates, `sat_count`.
  `ORDER BY (run_id, drone_id, ts)`.
- `drone_sat_obs`: one row per satellite per message (`sat_id`, `system`, `band`, `cn0_dbhz`,
  `tracked`). `ORDER BY (run_id, drone_id, ts, sat_id)`.
- `drone_anomalies`: detector output (`signal`, `kind`, `score`, `observed`, `predicted`, `lo`,
  `hi`, `message`). `ORDER BY (run_id, drone_id, ts)`.

## Example queries

Latest position per drone of a run:

```sql
SELECT drone_id, argMax(lat, ts) AS lat, argMax(lon, ts) AS lon, max(ts) AS last_seen
FROM drone_telemetry WHERE run_id = '<run>' GROUP BY drone_id;
```

Anomalies of a run:

```sql
SELECT ts, drone_id, kind, signal, score, observed, predicted, message
FROM drone_anomalies WHERE run_id = '<run>' ORDER BY ts;
```

Mean C/N0 over time for one drone, in 10 s buckets:

```sql
SELECT toStartOfInterval(ts, INTERVAL 10 SECOND) AS t, avg(avg_cn0) AS cn0
FROM drone_telemetry WHERE run_id = '<run>' AND drone_id = 'd1' GROUP BY t ORDER BY t;
```

Weakest satellites of a drone:

```sql
SELECT sat_id, band, avg(cn0_dbhz) AS cn0, countIf(NOT tracked) AS lost
FROM drone_sat_obs WHERE run_id = '<run>' AND drone_id = 'd1'
GROUP BY sat_id, band ORDER BY cn0 LIMIT 10;
```

## Tests

`uv run pytest packages/telemetry-store`. The live ClickHouse test only runs when
`CLICKHOUSE_TEST_HOST` is set (with `CLICKHOUSE_TEST_PASSWORD`, and optionally
`CLICKHOUSE_TEST_USER`, `CLICKHOUSE_TEST_PORT`, `CLICKHOUSE_TEST_DATABASE`); it writes rows under a
unique run id and drops nothing.
