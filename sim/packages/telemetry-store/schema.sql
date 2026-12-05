CREATE TABLE IF NOT EXISTS drone_telemetry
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
COMMENT 'One row per drone per telemetry message';

CREATE TABLE IF NOT EXISTS drone_sat_obs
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
COMMENT 'One row per satellite per telemetry message';

CREATE TABLE IF NOT EXISTS drone_anomalies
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
COMMENT 'Anomalies raised by the operator detector';
