import os
from datetime import UTC, datetime

import pytest
import telemetry_store.store as store_mod
from sim_core import Anomaly, RunInfo, SatObs, Telemetry
from telemetry_store import (
    ClickHouseSettings,
    ClickHouseStore,
    MemoryStore,
    load_env,
    make_store,
    xy_to_latlon,
)

RUN = RunInfo(
    run_id="r1",
    scenario="s",
    start_time=datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC),
    origin_lat=60.0,
    origin_lon=10.0,
)


def tele(ts, drone="d1", **kw):
    return Telemetry(ts=ts, drone_id=drone, x=ts, y=2 * ts, fix_valid=True, **kw)


def test_memory_round_trip_and_sats_dropped():
    s = MemoryStore()
    t = tele(1.0, avg_cn0=40.0, sat_count=1, sats=[SatObs(sat_id="G01", system="G", cn0_dbhz=40.0)])
    s.insert_telemetry(RUN, [t])
    out = s.fetch_telemetry("r1", 0, 10)
    assert list(out) == ["d1"]
    assert out["d1"][0].avg_cn0 == 40.0
    assert out["d1"][0].sats == []
    assert s.fetch_telemetry("other", 0, 10) == {}


def test_memory_window_filter_order():
    s = MemoryStore()
    s.insert_telemetry(RUN, [tele(5), tele(1), tele(3), tele(2, "d2"), tele(9)])
    out = s.fetch_telemetry("r1", 1, 5)
    assert [t.ts for t in out["d1"]] == [1, 3, 5]  # bounds inclusive, sorted
    assert [t.ts for t in out["d2"]] == [2]
    only = s.fetch_telemetry("r1", 0, 10, drone_ids=["d2"])
    assert list(only) == ["d2"]


def test_memory_anomalies_limit_order():
    s = MemoryStore()
    s.insert_anomalies(
        RUN,
        [
            Anomaly(ts=t, drone_id="d1", signal="avg_cn0", kind="anomaly", score=1)
            for t in (3, 1, 2, 4)
        ],
    )
    assert [a.ts for a in s.fetch_anomalies("r1", limit=3)] == [2, 3, 4]
    assert [a.ts for a in s.fetch_anomalies("r1")] == [1, 2, 3, 4]
    s.insert_anomalies(RUN, [])


def test_xy_to_latlon():
    lat, lon = xy_to_latlon(0, 0, 60.0, 10.0)
    assert (lat, lon) == (60.0, 10.0)
    lat, lon = xy_to_latlon(1000, 111_320, 60.0, 10.0)
    assert lat == pytest.approx(61.0)
    assert lon == pytest.approx(10.0 + 1000 / (111_320 * 0.5), rel=1e-6)


def test_load_env(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text(
        "# comment\n\nA=1\nexport B='two words'\nC=\"q\"\nD=keep # inline\nEXISTING=new\nnonsense\n"
    )
    monkeypatch.setenv("EXISTING", "old")
    for k in "ABCD":
        monkeypatch.delenv(k, raising=False)
    load_env(f)
    assert os.environ["A"] == "1"
    assert os.environ["B"] == "two words"
    assert os.environ["C"] == "q"
    assert os.environ["D"] == "keep"
    assert os.environ["EXISTING"] == "old"
    for k in "ABCD":
        monkeypatch.delenv(k, raising=False)


def test_load_env_walks_up_and_missing(tmp_path, monkeypatch):
    load_env()  # no file anywhere below tmp_path: nothing happens
    (tmp_path / ".env").write_text("WALKED_UP=yes\n")
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    monkeypatch.delenv("WALKED_UP", raising=False)
    load_env()
    assert os.environ["WALKED_UP"] == "yes"
    monkeypatch.delenv("WALKED_UP")


def test_settings_from_env(monkeypatch):
    assert ClickHouseSettings.from_env() is None
    monkeypatch.setenv("CLICKHOUSE_HOST", "abc.clickhouse.cloud")
    s = ClickHouseSettings.from_env()
    assert (s.port, s.username, s.database, s.secure) == (8443, "default", "default", True)
    monkeypatch.setenv("CLICKHOUSE_HOST", "https://abc.clickhouse.cloud:9440")
    monkeypatch.setenv("CLICKHOUSE_SECURE", "0")
    monkeypatch.setenv("CLICKHOUSE_PASSWORD", "pw")
    monkeypatch.setenv("CLICKHOUSE_USER", "u")
    monkeypatch.setenv("CLICKHOUSE_DATABASE", "db")
    s = ClickHouseSettings.from_env()
    assert (s.host, s.port, s.secure, s.password, s.username, s.database) == (
        "abc.clickhouse.cloud",
        9440,
        False,
        "pw",
        "u",
        "db",
    )
    monkeypatch.setenv("CLICKHOUSE_PORT", "8443")
    assert ClickHouseSettings.from_env().port == 8443
    monkeypatch.setenv("CLICKHOUSE_HOST", "  ")
    assert ClickHouseSettings.from_env() is None


def test_make_store(monkeypatch):
    assert make_store("auto").kind == "memory"
    assert make_store("memory").kind == "memory"
    with pytest.raises(RuntimeError, match="CLICKHOUSE_HOST"):
        make_store("clickhouse")
    monkeypatch.setenv("CLICKHOUSE_HOST", "h.example")
    monkeypatch.setenv("SIM_FORCE_MEMORY_STORE", "1")
    assert make_store("auto").kind == "memory"


# ---- ClickHouseStore against a fake client ----


class FakeResult:
    def __init__(self, rows):
        self.result_rows = rows


class FakeClient:
    def __init__(self, rows=None):
        self.commands, self.inserts, self.queries = [], [], []
        self.rows = rows or []

    def command(self, cmd, *a, **k):
        self.commands.append(cmd)

    def insert(self, table, data, column_names=None, **k):
        self.inserts.append((table, data, column_names))

    def query(self, sql, parameters=None, **k):
        self.queries.append((sql, parameters))
        return FakeResult(self.rows)

    def close(self):
        pass


@pytest.fixture
def fake(monkeypatch):
    import clickhouse_connect

    client = FakeClient()
    seen = {}

    def get_client(**kw):
        seen.update(kw)
        return client

    monkeypatch.setattr(clickhouse_connect, "get_client", get_client)
    client.seen = seen
    return client


def ch():
    return ClickHouseStore(ClickHouseSettings(host="h.example", password="secret"))


def test_ch_connect_args_and_error(fake, monkeypatch):
    ch()
    assert fake.seen["host"] == "h.example" and fake.seen["secure"] is True
    import clickhouse_connect

    def boom(**kw):
        raise OSError(f"bad {kw['password']}")

    monkeypatch.setattr(clickhouse_connect, "get_client", boom)
    with pytest.raises(ConnectionError) as e:
        ch()
    assert "h.example" in str(e.value) and "secret" not in str(e.value)


def test_ch_init_schema(fake):
    ch().init_schema()
    assert len(fake.commands) == 3
    assert all(c.startswith("CREATE TABLE IF NOT EXISTS") for c in fake.commands)


def test_ch_insert_telemetry(fake):
    s = ch()
    s.insert_telemetry(RUN, [])
    s.insert_anomalies(RUN, [])
    assert fake.inserts == []
    t = tele(
        2.5,
        avg_cn0=41.0,
        sat_count=2,
        sats=[
            SatObs(sat_id="G01", system="G", cn0_dbhz=40.0),
            SatObs(sat_id="E02", system="E", tracked=False),
        ],
    )
    s.insert_telemetry(RUN, [t])
    (tt, rows, cols), (st, srows, scols) = fake.inserts
    assert tt == "drone_telemetry" and st == "drone_sat_obs"
    row = dict(zip(cols, rows[0], strict=True))
    assert row["ts"] == datetime(2025, 1, 1, 12, 0, 2, 500000, tzinfo=UTC)
    assert (row["run_id"], row["scenario"], row["drone_id"], row["sim_ts"]) == (
        "r1",
        "s",
        "d1",
        2.5,
    )
    assert (row["x"], row["y"], row["fix_valid"], row["sat_count"]) == (2.5, 5.0, 1, 2)
    assert (row["lat"], row["lon"]) == xy_to_latlon(2.5, 5.0, 60.0, 10.0)
    assert row["min_cn0"] is None
    assert len(srows) == 2
    r0 = dict(zip(scols, srows[0], strict=True))
    assert r0["sat_id"] == "G01" and r0["cn0_dbhz"] == 40.0 and r0["tracked"] == 1
    assert dict(zip(scols, srows[1], strict=True))["tracked"] == 0
    # no sats: only the telemetry table
    fake.inserts.clear()
    s.insert_telemetry(RUN, [tele(1)])
    assert [i[0] for i in fake.inserts] == ["drone_telemetry"]


def test_ch_insert_anomalies(fake):
    ch().insert_anomalies(
        RUN,
        [
            Anomaly(
                ts=10, drone_id="d1", signal="avg_cn0", kind="signal_loss", score=2.0, observed=1.0
            )
        ],
    )
    table, rows, cols = fake.inserts[0]
    row = dict(zip(cols, rows[0], strict=True))
    assert table == "drone_anomalies"
    assert row["ts"] == datetime(2025, 1, 1, 12, 0, 10, tzinfo=UTC)
    assert row["kind"] == "signal_loss" and row["observed"] == 1.0 and row["lo"] is None


def test_ch_fetch_telemetry(fake):
    fake.rows = [
        ("d1", 1.0, 1.0, 2.0, 1, "MISSION", 40.0, 38.0, 1.0, 5),
        ("d1", 2.0, 1.0, 2.0, 0, "HOLD", None, None, None, 0),
        ("d2", 1.0, 3.0, 4.0, 1, "MISSION", 41.0, 39.0, 1.0, 6),
    ]
    out = ch().fetch_telemetry("r1'; DROP", 0, 10, ["d1", "d2"])
    sql, params = fake.queries[0]
    assert len(fake.queries) == 1
    assert "DROP" not in sql and "ORDER BY drone_id, ts" in sql
    assert params == {"run_id": "r1'; DROP", "since": 0, "until": 10, "drones": ["d1", "d2"]}
    assert [t.ts for t in out["d1"]] == [1.0, 2.0]
    assert out["d1"][1].avg_cn0 is None and out["d1"][1].fix_valid is False
    assert out["d1"][1].mode == "HOLD" and out["d1"][0].sats == []
    assert out["d2"][0].sat_count == 6
    fake.queries.clear()
    ch().fetch_telemetry("r1", 0, 1)
    assert "drone_id IN" not in fake.queries[0][0]
    assert ch().fetch_telemetry("r1", 0, 1, []) == {}


def test_ch_fetch_anomalies_oldest_first(fake):
    fake.rows = [  # as returned by ORDER BY ts DESC
        (9.0, "d1", "avg_cn0", "anomaly", 3.0, 1.0, 2.0, 0.0, 3.0, "m2"),
        (8.0, "d1", "avg_cn0", "anomaly", 2.0, None, None, None, None, "m1"),
    ]
    out = ch().fetch_anomalies("r1", limit=2)
    assert [a.ts for a in out] == [8.0, 9.0]
    assert fake.queries[0][1] == {"run_id": "r1", "limit": 2}
    assert out[0].observed is None and out[1].message == "m2"


def test_make_store_clickhouse_with_fake(fake, monkeypatch):
    monkeypatch.setenv("CLICKHOUSE_HOST", "h.example")
    s = make_store("auto")
    assert s.kind == "clickhouse" and len(fake.commands) == 3
    assert store_mod.ClickHouseStore is ClickHouseStore


@pytest.mark.skipif(
    not os.environ.get("CLICKHOUSE_TEST_HOST"), reason="CLICKHOUSE_TEST_HOST not set"
)
def test_live_clickhouse_round_trip():
    import uuid

    settings = ClickHouseSettings(
        host=os.environ["CLICKHOUSE_TEST_HOST"],
        port=int(os.environ.get("CLICKHOUSE_TEST_PORT", "8443")),
        username=os.environ.get("CLICKHOUSE_TEST_USER", "default"),
        password=os.environ.get("CLICKHOUSE_TEST_PASSWORD", ""),
        database=os.environ.get("CLICKHOUSE_TEST_DATABASE", "default"),
    )
    s = ClickHouseStore(settings)
    s.init_schema()
    run = RUN.model_copy(update={"run_id": f"test-{uuid.uuid4().hex}"})
    s.insert_telemetry(run, [tele(1.0, avg_cn0=40.0, sat_count=1), tele(2.0, avg_cn0=None)])
    s.insert_anomalies(
        run, [Anomaly(ts=2.0, drone_id="d1", signal="avg_cn0", kind="anomaly", score=1.5)]
    )
    out = s.fetch_telemetry(run.run_id, 0, 10)
    assert [t.ts for t in out["d1"]] == [1.0, 2.0]
    assert out["d1"][1].avg_cn0 is None
    assert s.fetch_anomalies(run.run_id)[0].score == pytest.approx(1.5)
    s.close()
