"""ClickHouse DDL for the three tables. ``schema.sql`` next to the package mirrors this file."""

from __future__ import annotations

TELEMETRY_TABLE = "drone_telemetry"
SAT_OBS_TABLE = "drone_sat_obs"
ANOMALIES_TABLE = "drone_anomalies"
TABLES = (TELEMETRY_TABLE, SAT_OBS_TABLE, ANOMALIES_TABLE)

TELEMETRY_COLUMNS = (
    "ts",
    "run_id",
    "scenario",
    "drone_id",
    "sim_ts",
    "x",
    "y",
    "lat",
    "lon",
    "fix_valid",
    "mode",
    "avg_cn0",
    "min_cn0",
    "cn0_std",
    "sat_count",
)
SAT_OBS_COLUMNS = (
    "ts",
    "run_id",
    "drone_id",
    "sim_ts",
    "sat_id",
    "system",
    "band",
    "cn0_dbhz",
    "tracked",
)
ANOMALY_COLUMNS = (
    "ts",
    "run_id",
    "drone_id",
    "sim_ts",
    "signal",
    "kind",
    "score",
    "observed",
    "predicted",
    "lo",
    "hi",
    "message",
)

CREATE_TELEMETRY = f"""CREATE TABLE IF NOT EXISTS {TELEMETRY_TABLE}
(
    ts         DateTime64(3, 'UTC')    COMMENT 'Wall-clock time: run start_time + sim_ts',
    run_id     String                  COMMENT 'One simulation run',
    scenario   LowCardinality(String)  COMMENT 'Scenario name',
    drone_id   LowCardinality(String),
    sim_ts     Float64                 COMMENT 'Simulated seconds since the start of the run',
    x          Float64                 COMMENT 'Estimated position, metres east of the origin',
    y          Float64                 COMMENT 'Estimated position, metres north of the origin',
    lat        Float64                 COMMENT 'Estimated latitude (flat-earth from the run origin)',
    lon        Float64                 COMMENT 'Estimated longitude (flat-earth from the run origin)',
    fix_valid  UInt8                   COMMENT '1 when the receiver had a position fix',
    mode       LowCardinality(String)  COMMENT 'MISSION, HOLD, LANDING, LANDED or ARRIVED',
    avg_cn0    Nullable(Float32)       COMMENT 'Mean C/N0 over tracked satellites, dB-Hz',
    min_cn0    Nullable(Float32)       COMMENT 'Weakest tracked satellite, dB-Hz',
    cn0_std    Nullable(Float32)       COMMENT 'Spread of C/N0 over tracked satellites, dB',
    sat_count  UInt16                  COMMENT 'Number of tracked satellites'
)
ENGINE = MergeTree
ORDER BY (run_id, drone_id, ts)
COMMENT 'One row per drone per telemetry message'"""

CREATE_SAT_OBS = f"""CREATE TABLE IF NOT EXISTS {SAT_OBS_TABLE}
(
    ts        DateTime64(3, 'UTC')    COMMENT 'Same as drone_telemetry.ts',
    run_id    String,
    drone_id  LowCardinality(String),
    sim_ts    Float64,
    sat_id    LowCardinality(String)  COMMENT 'e.g. G04, E11',
    system    LowCardinality(String)  COMMENT 'G GPS, E Galileo, ...',
    band      LowCardinality(String)  COMMENT 'e.g. L1, L5',
    cn0_dbhz  Nullable(Float32)       COMMENT 'NULL when the satellite is not tracked',
    tracked   UInt8
)
ENGINE = MergeTree
ORDER BY (run_id, drone_id, ts, sat_id)
COMMENT 'One row per satellite per telemetry message'"""

CREATE_ANOMALIES = f"""CREATE TABLE IF NOT EXISTS {ANOMALIES_TABLE}
(
    ts         DateTime64(3, 'UTC')    COMMENT 'Wall-clock time: run start_time + sim_ts',
    run_id     String,
    drone_id   LowCardinality(String),
    sim_ts     Float64,
    signal     LowCardinality(String)  COMMENT 'Series that was checked, e.g. avg_cn0',
    kind       LowCardinality(String)  COMMENT 'jamming_suspected, spoofing_suspected, signal_loss, anomaly',
    score      Float32                 COMMENT 'Distance outside the forecast band, in band widths',
    observed   Nullable(Float32),
    predicted  Nullable(Float32)       COMMENT 'Forecast median',
    lo         Nullable(Float32)       COMMENT 'Forecast band, lower edge',
    hi         Nullable(Float32)       COMMENT 'Forecast band, upper edge',
    message    String
)
ENGINE = MergeTree
ORDER BY (run_id, drone_id, ts)
COMMENT 'Anomalies raised by the operator detector'"""

DDL = (CREATE_TELEMETRY, CREATE_SAT_OBS, CREATE_ANOMALIES)


def schema_sql() -> str:
    """The exact content of ``schema.sql``."""
    return "\n\n".join(s + ";" for s in DDL) + "\n"
