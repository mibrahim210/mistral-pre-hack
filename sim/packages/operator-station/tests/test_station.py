"""The station with a hand-made store and detector, so it is tested on its own."""

from datetime import UTC, datetime

from operator_station import OperatorStation, make_run_info
from sim_core import (
    Anomaly,
    ForecastBand,
    InProcessBus,
    OperatorConfig,
    RunInfo,
    Scenario,
    Telemetry,
    Topics,
)


class ListStore:
    kind = "memory"

    def __init__(self):
        self.telemetry, self.anomalies, self.fail = [], [], False
        self.fetches = []

    def init_schema(self):
        pass

    def insert_telemetry(self, run, rows):
        if self.fail:
            raise ConnectionError("store down")
        self.telemetry.extend(rows)

    def insert_anomalies(self, run, rows):
        self.anomalies.extend(rows)

    def fetch_telemetry(self, run_id, since_ts, until_ts, drone_ids=None):
        self.fetches.append((since_ts, until_ts))
        out = {}
        for row in self.telemetry:
            if since_ts <= row.ts <= until_ts:
                out.setdefault(row.drone_id, []).append(row)
        return out

    def fetch_anomalies(self, run_id, limit=100):
        return self.anomalies[-limit:]

    def close(self):
        self.closed = True


class Result:
    def __init__(self, anomalies=(), forecasts=()):
        self.anomalies, self.forecasts = list(anomalies), list(forecasts)


class ScriptedDetector:
    """Raises a jamming anomaly for drone "a" while ``avg_cn0`` is below 30."""

    def __init__(self):
        self.calls = []

    def check(self, histories, now_ts):
        self.calls.append((now_ts, {k: len(v) for k, v in histories.items()}))
        out = {}
        for drone_id, rows in histories.items():
            last = rows[-1]
            band = ForecastBand(
                drone_id=drone_id, signal="avg_cn0", issued_ts=now_ts - 4, start_ts=now_ts - 3,
                step_s=1.0, median=[39.5] * 4, lo=[38.5] * 4, hi=[40.5] * 4,
            )  # fmt: skip
            anomalies = []
            if last.avg_cn0 is not None and last.avg_cn0 < 30:
                anomalies.append(
                    Anomaly(ts=now_ts, drone_id=drone_id, signal="avg_cn0",
                            kind="jamming_suspected", score=5.0, observed=last.avg_cn0,
                            predicted=39.5, lo=38.5, hi=40.5, message="low")
                )  # fmt: skip
            out[drone_id] = Result(anomalies, [band])
        return out


RUN = RunInfo(run_id="r1", scenario="s", start_time=datetime(2026, 1, 1, tzinfo=UTC),
              origin_lat=69.0, origin_lon=15.0)  # fmt: skip


def telemetry(ts, drone_id="a", cn0=39.5):
    return Telemetry(ts=ts, drone_id=drone_id, x=ts, y=0, fix_valid=True, avg_cn0=cn0, sat_count=22)


def station(detector=None, **cfg):
    bus, store = InProcessBus(), ListStore()
    config = OperatorConfig(store="memory", detector={"forecaster": "naive"}, **cfg)
    return bus, store, OperatorStation(bus, store, RUN, config=config, detector=detector)


def feed(bus, op, ts, **kw):
    bus.publish(Topics.telemetry(kw.get("drone_id", "a")), telemetry(ts, **kw))
    op.tick(ts)


def test_telemetry_is_stored_in_batches():
    bus, store, op = station(flush_every_s=5)
    for ts in range(12):
        feed(bus, op, float(ts))
    # flushed at t=0, 5 and 10; t=11 is still pending
    assert [r.ts for r in store.telemetry] == [float(t) for t in range(11)]
    assert op.received == 12 and op.stored == 11
    op.close()
    assert len(store.telemetry) == 12 and store.closed


def test_detector_reads_back_from_the_store_and_alert_is_raised_once():
    detector = ScriptedDetector()
    bus, store, op = station(detector, detect_every_s=5, flush_every_s=5)
    published = []
    bus.subscribe(Topics.alert("*"), lambda _t, m: published.append(m))
    for ts in range(31):
        feed(bus, op, float(ts), cn0=39.5 if ts < 12 else 20.0)
    # the detector saw only stored rows, including the one for "now"
    assert detector.calls[0] == (0.0, {"a": 1})
    assert detector.calls[1][1] == {"a": 6}
    assert all(until == now for (_since, until), (now, _n) in zip(store.fetches, detector.calls))
    # raised at the first check after the drop, then held without repeating
    assert [a.ts for a in op.alerts] == [15.0]
    assert len(published) == 1 and published[0].kind == "jamming_suspected"
    assert [a.ts for a in store.anomalies] == [15.0]
    assert op.anomalies("a") and op.anomalies("a")[0].ts == 30.0
    assert op.forecasts("a")[0].signal == "avg_cn0"


def test_alert_clears_and_can_be_raised_again():
    detector = ScriptedDetector()
    bus, _store, op = station(detector, detect_every_s=5, flush_every_s=5)
    levels = [39.5] * 6 + [20.0] * 10 + [39.5] * 10 + [20.0] * 10
    for ts, cn0 in enumerate(levels):
        feed(bus, op, float(ts), cn0=cn0)
    assert [a.ts for a in op.alerts] == [10.0, 30.0]
    assert op.alerts_total == 2


def test_each_drone_is_judged_separately():
    detector = ScriptedDetector()
    bus, _store, op = station(detector, detect_every_s=5, flush_every_s=5)
    for ts in range(11):
        bus.publish(Topics.telemetry("a"), telemetry(float(ts), "a", 20.0))
        bus.publish(Topics.telemetry("b"), telemetry(float(ts), "b", 39.5))
        op.tick(float(ts))
    assert op.anomalies("a") and not op.anomalies("b")
    assert {a.drone_id for a in op.alerts} == {"a"}


def test_store_outage_does_not_stop_the_run_and_rows_are_kept():
    bus, store, op = station(flush_every_s=1)
    store.fail = True
    for ts in range(5):
        feed(bus, op, float(ts))
    assert store.telemetry == [] and op.stored == 0
    store.fail = False
    feed(bus, op, 5.0)
    assert len(store.telemetry) == 6


def test_no_detector_means_store_only():
    bus, store, op = station(None, flush_every_s=1)
    for ts in range(3):
        feed(bus, op, float(ts))
    assert len(store.telemetry) == 3 and not op.alerts and store.fetches == []


def test_run_info_from_scenario():
    run = make_run_info(Scenario(name="demo", start_time=datetime(2026, 5, 1, 12, 0, 0)))
    assert run.run_id.startswith("demo-20260501T120000-")
    assert run.start_time.tzinfo is not None
    assert run.origin_lat == 69.2754
    assert (
        make_run_info(Scenario(name="demo")).run_id != make_run_info(Scenario(name="demo")).run_id
    )
