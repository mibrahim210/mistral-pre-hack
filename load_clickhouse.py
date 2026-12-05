r"""
M2: load the M1 parquet files into ClickHouse.

Usage:
    .\.venv\Scripts\python.exe load_clickhouse.py
Reads connection settings from environment variables (or a .env file next to this script):
    CLICKHOUSE_HOST (default localhost), CLICKHOUSE_PORT (default 8123),
    CLICKHOUSE_USER (default default), CLICKHOUSE_PASSWORD (required)
Re-running is safe: both tables are dropped and recreated (development only).
"""
import os
from pathlib import Path

import pandas as pd
import clickhouse_connect

HERE = Path(__file__).parent
OUT = HERE / "m1_out"

# Scenario registry. Windows are GPS time (JSON local time - 2 h + 18 s), from docs/DATASET_NOTES.md.
SCENARIOS = [
    # id,     parquet stem,          attack,       split,     window start (GPS),     window end (GPS),       note
    ("2.1.1", "JT25_2.1.1_S_MF", "spoofing",  "tune",    "2025-09-17 07:00:18", "2025-09-17 07:40:18",
     "power ramp 5 dB / 3 min; degradation 07:00-07:21, capture 07:22-07:40"),
    ("1.8.1", "JT25_1.8.1_J_MF", "jamming",   "tune",    "2025-09-15 14:30:18", "2025-09-15 15:45:18",
     "pyramid of ~5 min step dips"),
    ("2.1.2", "JT25_2.1.2_J_L1", "spoofing",  "holdout", "2025-09-17 08:20:18", "2025-09-17 08:35:18",
     "L1 only; file name says J but it is spoofing"),
    ("3.3.1", "JT25_3.3.1_M_MF", "meaconing", "holdout", "2025-09-16 09:20:18", "2025-09-16 09:56:18",
     "ramped power; observed onset ~09:16, before JSON start; file ends ~09:51"),
]

# Recorded signal crossings (GPS) from m3_out/final.csv REVIEW rows (horizon 60).
DRIFT_STARTS = {
    "2.1.1": "2025-09-17 07:15:35",
    "1.8.1": "2025-09-15 14:55:25",
    "2.1.2": "2025-09-17 08:20:51",
    "3.3.1": "2025-09-16 09:33:56",
}

DDL_TELEMETRY = """
CREATE TABLE gnss_telemetry (
    ts          DateTime64(3, 'UTC') COMMENT 'recorded receiver time, GPS time scale (GPS = UTC + 18 s)',
    scenario_id LowCardinality(String),
    split       LowCardinality(String) COMMENT 'tune | holdout | final',
    avg_cn0     Nullable(Float32),
    min_cn0     Nullable(Float32),
    cn0_std     Nullable(Float32),
    sat_count   Nullable(Float32),
    no_obs      UInt8 COMMENT 'epoch present, no usable G/E S1C',
    gap         UInt8 COMMENT 'no epoch written in this second'
) ENGINE = MergeTree ORDER BY (scenario_id, ts)
"""

DDL_SCENARIOS = """
CREATE TABLE scenarios (
    scenario_id    LowCardinality(String),
    attack_type    LowCardinality(String),
    split          LowCardinality(String),
    window_start   DateTime64(3, 'UTC') COMMENT 'GPS time',
    window_end     DateTime64(3, 'UTC') COMMENT 'GPS time',
    note           String
) ENGINE = MergeTree ORDER BY scenario_id
"""


def load_env():
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    load_env()
    client = clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "localhost"),
        port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
        username=os.environ.get("CLICKHOUSE_USER", "default"),
        password=os.environ["CLICKHOUSE_PASSWORD"],
    )
    print("ClickHouse version:", client.server_version)

    client.command("DROP TABLE IF EXISTS gnss_telemetry")
    client.command("DROP TABLE IF EXISTS scenarios")
    client.command(DDL_TELEMETRY)
    client.command(DDL_SCENARIOS)

    expected = {}
    for sid, stem, attack, split, w0, w1, note in SCENARIOS:
        path = OUT / f"{stem}_m1.parquet"
        if not path.exists():
            raise SystemExit(f"STOP: missing {path}. Run m1_check.py for scenario {sid} first.")
        df = pd.read_parquet(path)
        df["ts"] = pd.to_datetime(df["ts"]).dt.tz_localize("UTC")  # GPS clock values, stored without shifting
        df["scenario_id"] = sid
        df["split"] = split
        cols = ["ts", "scenario_id", "split", "avg_cn0", "min_cn0", "cn0_std",
                "sat_count", "no_obs", "gap"]
        df = df[cols]
        rows = []
        for r in df.itertuples(index=False):
            rows.append([
                r.ts.to_pydatetime(), r.scenario_id, r.split,
                *[None if pd.isna(v) else float(v) for v in (r.avg_cn0, r.min_cn0, r.cn0_std, r.sat_count)],
                int(r.no_obs), int(r.gap),
            ])
        client.insert("gnss_telemetry", rows, column_names=cols)
        client.insert("scenarios",
                      [[sid, attack, split, pd.Timestamp(w0, tz="UTC").to_pydatetime(),
                        pd.Timestamp(w1, tz="UTC").to_pydatetime(), note]],
                      column_names=["scenario_id", "attack_type", "split",
                                    "window_start", "window_end", "note"])
        expected[sid] = (len(df), int(df["gap"].sum()), int(df["no_obs"].sum()),
                         str(df["ts"].min()), str(df["ts"].max()))
        print(f"loaded {sid}: {len(df)} rows from {path.name}")

    client.command("ALTER TABLE scenarios ADD COLUMN IF NOT EXISTS drift_start Nullable(DateTime64(3, 'UTC'))")
    for sid, ts in DRIFT_STARTS.items():
        client.command(
            f"ALTER TABLE scenarios UPDATE drift_start = toDateTime64('{ts}', 3, 'UTC') "
            f"WHERE scenario_id = '{sid}' SETTINGS mutations_sync = 1"
        )

    # Acceptance check: ClickHouse must match the parquet files exactly.
    res = client.query("""
        SELECT scenario_id, any(split), count(), sum(gap), sum(no_obs),
               countIf(avg_cn0 IS NULL), min(ts), max(ts)
        FROM gnss_telemetry GROUP BY scenario_id ORDER BY scenario_id
    """).result_rows
    ok = True
    print("\nscenario | split | rows | gap | no_obs | null_cn0 | first ts | last ts | check")
    for sid, split, n, gap, no_obs, null_cn0, t0, t1 in res:
        exp_n, exp_gap, exp_no, _, _ = expected[sid]
        good = (n == exp_n and gap == exp_gap and no_obs == exp_no and null_cn0 >= gap + no_obs)
        ok &= good
        print(f"{sid} | {split} | {n} | {gap} | {no_obs} | {null_cn0} | {t0} | {t1} | "
              f"{'OK' if good else 'MISMATCH'}")
    print("\nM2", "PASSED" if ok else "FAILED")


if __name__ == "__main__":
    main()
