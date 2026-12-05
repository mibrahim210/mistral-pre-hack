"""The station with a hand-made store and detector, so it is tested on its own."""

import threading
from datetime import UTC, datetime

import pytest
from operator_station import AgentAnswer, OperatorStation, StubAgent, make_run_info
from sim_core import (
    Anomaly,
    ForecastBand,
    InProcessBus,
    OperatorConfig,
    RunInfo,
    SafeZoneConfig,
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


# ---- auto-hold, incidents, reroute, dismiss ---------------------------------
ROUTE = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0)]


class GatedAgent:
    """Answers from a worker thread once the test opens the gate."""

    name = "fake:gated"
    synchronous = False

    def __init__(self, fail=False, answer=None):
        self.gate = threading.Event()
        self.contexts = []
        self.fail = fail
        self.answer = answer

    def analyze(self, ctx):
        self.contexts.append(ctx)
        assert self.gate.wait(5)
        if self.fail:
            raise RuntimeError("boom")
        if self.answer is not None:
            return self.answer
        return AgentAnswer(
            summary="jammer ahead",
            explanation="near waypoint 1",
            request="go around",
            avoid_x=50,
            avoid_y=10,
            avoid_radius_m=80,
        )


def hold_station(agent_obj=None, routes=None, station_kw=None, **cfg):
    bus, store = InProcessBus(), ListStore()
    config = OperatorConfig(store="memory", detect_every_s=5, flush_every_s=5, **cfg)
    op = OperatorStation(
        bus, store, RUN, config=config, detector=ScriptedDetector(),
        routes={"a": ROUTE} if routes is None else routes, agent=agent_obj,
        **(station_kw or {}),
    )  # fmt: skip
    commands = []
    bus.subscribe(Topics.command("*"), lambda _t, m: commands.append(m))
    return bus, op, commands


def feed_mode(bus, op, ts, cn0=39.5, mode="MISSION", drone_id="a"):
    bus.publish(
        Topics.telemetry(drone_id),
        Telemetry(ts=ts, drone_id=drone_id, x=ts * 2, y=0, fix_valid=cn0 > 25, mode=mode,
                  avg_cn0=cn0, sat_count=22 if cn0 > 25 else 3, target_index=1),
    )  # fmt: skip
    op.tick(ts)


def jam(bus, op, start=0, end=21, drop_at=12, **kw):
    for ts in range(start, end):
        feed_mode(bus, op, float(ts), cn0=39.5 if ts < drop_at else 20.0, **kw)


def test_fresh_anomaly_holds_the_drone_and_the_agent_answers_off_thread():
    agent = GatedAgent()
    bus, op, commands = hold_station(agent)
    jam(bus, op)
    assert [(c.action, c.ts) for c in commands] == [("HOLD", 15.0)]
    [inc] = op.incident_list()
    assert inc.status == "analyzing" and inc.drone_id == "a" and inc.opened_ts == 15.0
    assert (inc.hold_x, inc.hold_y) == (30.0, 0.0)  # reported position, from telemetry
    assert inc.route == ROUTE and inc.target_index == 1
    assert [a.kind for a in inc.anomalies] == ["jamming_suspected"]
    # the tick loop was not blocked: the agent is still waiting at its gate
    agent.gate.set()
    assert op.wait_agents(timeout=5)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route" and inc.agent == "fake:gated"
    assert inc.summary == "jammer ahead" and inc.avoid_radius_m == 80
    ctx = agent.contexts[0]
    assert ctx.route == ROUTE and ctx.target_index == 1 and ctx.hold_x == 30.0
    start = ctx.telemetry["degradation_start"]
    assert start["ts"] == 12.0 and start["x"] == 24.0  # where the readings went bad
    assert ctx.telemetry["baseline"]["avg_cn0"] == 39.5


def test_agent_failure_falls_back_to_the_stub():
    agent = GatedAgent(fail=True)
    agent.gate.set()
    bus, op, _ = hold_station(agent)
    jam(bus, op)
    op.wait_agents(timeout=5)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route"
    assert inc.agent == "stub (fake failed: boom)"
    assert inc.explanation.startswith("[stub]") and inc.avoid_radius_m is not None


def test_stub_agent_answers_at_once():
    bus, op, _ = hold_station(StubAgent())
    jam(bus, op)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route" and inc.agent == "stub"
    assert "waypoint 1 (100, 0)" in inc.explanation and "jamming" in inc.summary
    # degradation began at x=24 and the hold is at x=30: the zone lies ahead, on the route
    assert inc.avoid_x > 30 and inc.avoid_y == pytest.approx(0)
    assert inc.avoid_radius_m >= 250
    assert inc.action in ("reroute", "return_to_safe_zone", "hold") and "propose" in inc.request


def test_agent_from_config_stub_and_off():
    bus, store = InProcessBus(), ListStore()
    config = OperatorConfig(store="memory", detect_every_s=5, flush_every_s=5, agent="off")
    op = OperatorStation(bus, store, RUN, config=config, detector=ScriptedDetector())
    assert op.agent is None
    jam(bus, op)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route" and inc.agent == "off" and inc.explanation == ""
    # "auto" without MISTRAL_API_KEY (conftest empties it) is the stub
    bus2, store2 = InProcessBus(), ListStore()
    op2 = OperatorStation(bus2, store2, RUN, config=OperatorConfig(agent="auto"))
    assert isinstance(op2.agent, StubAgent)


def test_only_a_drone_on_its_mission_is_stopped():
    bus, op, commands = hold_station(StubAgent())
    jam(bus, op, mode="HOLD")
    assert op.alerts and not commands and not op.incident_list()
    bus, op, commands = hold_station(StubAgent(), auto_hold=False)
    jam(bus, op)
    assert op.alerts and not commands and not op.incident_list()


def test_one_open_incident_per_drone_and_later_anomalies_join_it():
    bus, op, commands = hold_station(StubAgent())
    levels = [39.5] * 12 + [20.0] * 8 + [39.5] * 10 + [20.0] * 10
    for ts, cn0 in enumerate(levels):
        feed_mode(bus, op, float(ts), cn0=cn0)
    [inc] = op.incident_list()
    assert [a.ts for a in inc.anomalies] == [15.0, 30.0]
    assert [c.action for c in commands] == ["HOLD"]


def test_new_route_resolves_the_incident():
    bus, op, commands = hold_station(StubAgent())
    jam(bus, op)
    [inc] = op.incident_list()
    new = [(30.0, 50.0), (100.0, 50.0)]
    op.set_route("a", new, ts=21.0)
    cmd = commands[-1]
    assert cmd.action == "REROUTE" and cmd.waypoints == new and cmd.ts == 21.0
    assert op.routes["a"] == new
    [inc] = op.incident_list()
    assert inc.status == "resolved" and inc.resolved_ts == 21.0 and inc.new_route == new
    assert inc.route == ROUTE  # the itinerary at the time of the incident is kept
    # the next anomaly opens a fresh incident, which knows the new route
    jam(bus, op, start=21, end=60, drop_at=40)
    incs = op.incident_list()
    assert [i.status for i in incs] == ["resolved", "awaiting_route"]
    assert incs[1].route == new and incs[1].incident_id != incs[0].incident_id


def test_route_is_refused_when_empty_or_landing():
    bus, op, _ = hold_station(StubAgent())
    with pytest.raises(ValueError):
        op.set_route("a", [], ts=0.0)
    feed_mode(bus, op, 0.0, mode="LANDING")
    with pytest.raises(ValueError):
        op.set_route("a", [(1.0, 1.0)], ts=1.0)


def test_dismiss_resumes_or_not():
    bus, op, commands = hold_station(StubAgent())
    jam(bus, op)
    [inc] = op.incident_list()
    op.dismiss_incident(inc.incident_id, ts=22.0)
    assert commands[-1].action == "RESUME"
    [inc] = op.incident_list()
    assert inc.status == "dismissed" and inc.resolved_ts == 22.0
    with pytest.raises(ValueError):
        op.dismiss_incident(inc.incident_id, ts=23.0)
    with pytest.raises(KeyError):
        op.dismiss_incident("nope", ts=23.0)
    # without resume, the drone stays held
    bus, op, commands = hold_station(StubAgent())
    jam(bus, op)
    op.dismiss_incident(op.incident_list()[0].incident_id, ts=22.0, resume=False)
    assert [c.action for c in commands] == ["HOLD"]


def test_incident_list_keeps_open_ones_and_the_latest_closed():
    bus, op, _ = hold_station(StubAgent(), routes={})
    for i in range(25):  # 25 drones, each stopped once
        for ts in range(21):
            feed_mode(bus, op, float(ts + 100 * i), cn0=39.5 if ts < 12 else 20.0, drone_id=f"d{i}")
    ids = [i.incident_id for i in op.incidents.values()]
    assert len(ids) == 25
    for n, incident_id in enumerate(ids[:24]):
        op.dismiss_incident(incident_id, ts=5000.0 + n)
    shown = op.incident_list()
    assert len(shown) == 20
    assert shown[-1].incident_id == ids[-1] and shown[-1].status == "awaiting_route"
    assert [i.incident_id for i in shown[:-1]] == ids[5:24]  # the most recently closed
    # the snapshot gets copies, not the live records
    shown[-1].summary = "edited"
    assert op.incidents[ids[-1]].summary != "edited"


class TwoStageDetector(ScriptedDetector):
    """Adds a second anomaly (signal loss) once ``avg_cn0`` falls below 15."""

    def check(self, histories, now_ts):
        out = super().check(histories, now_ts)
        for drone_id, rows in histories.items():
            if rows[-1].avg_cn0 is not None and rows[-1].avg_cn0 < 15:
                out[drone_id].anomalies.append(
                    Anomaly(ts=now_ts, drone_id=drone_id, signal="sat_count", kind="signal_loss",
                            score=9.0, message="lost")
                )  # fmt: skip
        return out


def test_rerouted_drone_is_not_stopped_again_until_it_is_clean():
    bus, op, commands = hold_station(StubAgent())
    op.detector = TwoStageDetector()
    jam(bus, op)
    op.set_route("a", [(30.0, 50.0)], ts=21.0)
    # still inside the disturbance on its way out: a new kind of anomaly must not stop it
    for ts in range(21, 40):
        feed_mode(bus, op, float(ts), cn0=10.0)
    assert [c.action for c in commands] == ["HOLD", "REROUTE"]
    assert [i.status for i in op.incident_list()] == ["resolved"]
    assert op.alerts_total == 2  # the alert itself is still raised
    # out and clean, then jammed again: auto-hold is armed again
    for ts in range(40, 60):
        feed_mode(bus, op, float(ts), cn0=39.5)
    for ts in range(60, 80):
        feed_mode(bus, op, float(ts), cn0=20.0)
    assert [c.action for c in commands] == ["HOLD", "REROUTE", "HOLD"]
    assert [i.status for i in op.incident_list()] == ["resolved", "awaiting_route"]


# ---- the agent's proposal: context, accept, execute ---------------------------
DETOUR = [(30.0, 60.0), (100.0, 60.0), (100.0, 100.0)]
REROUTE = AgentAnswer(summary="go around", action="reroute", waypoints=DETOUR)
GO_HOME = AgentAnswer(
    summary="go back", action="return_to_safe_zone", waypoints=[(0.0, 0.0)], safe_zone_id="launch-a"
)
STAY = AgentAnswer(summary="stay put", action="hold")


class FixedAgent:
    """Answers at once, in the tick loop, with the answer it was given."""

    name = "fake:fixed"
    synchronous = True

    def __init__(self, answer):
        self.answer = answer
        self.contexts = []

    def analyze(self, ctx):
        self.contexts.append(ctx)
        return self.answer


def test_agent_context_has_threat_bounds_and_safe_zones():
    agent = FixedAgent(STAY)
    zones = [SafeZoneConfig(id="base", x=500.0, y=400.0, radius_m=120.0)]
    bus, op, _ = hold_station(
        agent, station_kw={"safe_zones": zones, "world_width_m": 6000.0, "world_height_m": 4000.0}
    )
    jam(bus, op)
    [inc] = op.incident_list()
    assert inc.threat == "jamming"
    ctx = agent.contexts[0]
    assert ctx.threat == "jamming"
    assert (ctx.world_width_m, ctx.world_height_m) == (6000.0, 4000.0)
    assert [(z.zone_id, z.x, z.y, z.radius_m) for z in ctx.safe_zones] == [
        ("base", 500.0, 400.0, 120.0),
        ("launch-a", 0.0, 0.0, 150.0),
    ]
    # the station itself lists the configured zones only
    assert [z.zone_id for z in op.safe_zones] == ["base"]
    # a reroute changes the route, not where the drone was launched from
    op.set_route("a", [(30.0, 50.0), (100.0, 50.0)], ts=21.0)
    jam(bus, op, start=21, end=60, drop_at=40)
    ctx = agent.contexts[1]
    assert ctx.route == [(30.0, 50.0), (100.0, 50.0)]
    assert [(z.zone_id, z.x, z.y) for z in ctx.safe_zones][-1] == ("launch-a", 0.0, 0.0)


def test_context_defaults_and_launch_zone_bookkeeping():
    agent = FixedAgent(STAY)
    bus, op, _ = hold_station(agent, routes={})
    jam(bus, op)
    ctx = agent.contexts[0]
    assert ctx.safe_zones == [] and ctx.world_width_m is None and ctx.world_height_m is None
    # a drone added later is remembered by assign_route, and dropped by forget
    op.assign_route("b", [(7.0, 8.0), (9.0, 9.0)])
    assert [(z.zone_id, z.x, z.y) for z in op._safe_zones_for("b")] == [("launch-b", 7.0, 8.0)]
    op.forget("b", ts=30.0)
    assert op._safe_zones_for("b") == []


def test_spoofing_anomaly_sets_the_threat():
    agent = FixedAgent(STAY)
    bus, op, _ = hold_station(agent)

    class Spoofed(ScriptedDetector):
        def check(self, histories, now_ts):
            out = super().check(histories, now_ts)
            for result in out.values():
                for a in result.anomalies:
                    a.kind = "spoofing_suspected"
            return out

    op.detector = Spoofed()
    jam(bus, op)
    assert op.incident_list()[0].threat == "spoofing" and agent.contexts[0].threat == "spoofing"


def test_proposal_is_recorded_and_waits_for_the_operator():
    bus, op, commands = hold_station(FixedAgent(GO_HOME))
    jam(bus, op)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route" and inc.agent == "fake:fixed"
    assert inc.action == "return_to_safe_zone" and inc.proposed_route == [(0.0, 0.0)]
    assert inc.safe_zone_id == "launch-a"
    assert inc.applied_action is None and inc.new_route is None
    assert [c.action for c in commands] == ["HOLD"]  # "propose": nothing sent yet


def test_route_action_without_waypoints_is_recorded_as_hold():
    for waypoints in (None, [], [(float("nan"), 0.0)]):
        answer = AgentAnswer(action="reroute", waypoints=waypoints, safe_zone_id="base")
        bus, op, _ = hold_station(FixedAgent(answer))
        jam(bus, op)
        [inc] = op.incident_list()
        assert inc.status == "awaiting_route"
        assert inc.action == "hold" and inc.proposed_route is None and inc.safe_zone_id is None
    # and a hold never carries a route, whatever the answer holds
    bus, op, _ = hold_station(FixedAgent(AgentAnswer(action="hold", waypoints=DETOUR)))
    jam(bus, op)
    assert op.incident_list()[0].proposed_route is None


def test_accept_sends_the_proposed_route_and_resolves():
    bus, op, commands = hold_station(FixedAgent(REROUTE))
    op.detector = TwoStageDetector()
    jam(bus, op)
    [inc] = op.incident_list()
    returned = op.accept_proposal(inc.incident_id, ts=22.0)
    cmd = commands[-1]
    assert cmd.action == "REROUTE" and cmd.waypoints == DETOUR and cmd.ts == 22.0
    assert op.routes["a"] == DETOUR
    [inc] = op.incident_list()
    assert returned.incident_id == inc.incident_id and returned.status == "resolved"
    assert inc.status == "resolved" and inc.resolved_ts == 22.0
    assert inc.new_route == DETOUR and inc.applied_action == "reroute"
    assert inc.action == "reroute" and inc.proposed_route == DETOUR  # the proposal is kept
    # like a manual reroute, it is not stopped again on its way out of the disturbance
    for ts in range(22, 40):
        feed_mode(bus, op, float(ts), cn0=10.0)
    assert [c.action for c in commands] == ["HOLD", "REROUTE"]
    assert op.alerts_total == 2


def test_accept_errors():
    bus, op, commands = hold_station(FixedAgent(STAY))
    with pytest.raises(KeyError):
        op.accept_proposal("nope", ts=0.0)
    jam(bus, op)
    [inc] = op.incident_list()
    with pytest.raises(ValueError, match="no proposed route"):  # the agent said hold
        op.accept_proposal(inc.incident_id, ts=22.0)
    assert op.incident_list()[0].status == "awaiting_route"
    assert [c.action for c in commands] == ["HOLD"]

    # still analyzing: nothing to accept yet
    agent = GatedAgent(answer=REROUTE)
    bus, op, commands = hold_station(agent)
    jam(bus, op)
    [inc] = op.incident_list()
    with pytest.raises(ValueError, match="analyzing"):
        op.accept_proposal(inc.incident_id, ts=22.0)
    agent.gate.set()
    op.wait_agents(timeout=5)
    # the drone is landing: refused, and the incident stays open
    feed_mode(bus, op, 21.0, cn0=20.0, mode="LANDING")
    with pytest.raises(ValueError, match="landing"):
        op.accept_proposal(inc.incident_id, ts=22.0)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route" and inc.applied_action is None
    feed_mode(bus, op, 22.0, cn0=20.0, mode="HOLD")
    op.accept_proposal(inc.incident_id, ts=23.0)
    with pytest.raises(ValueError, match="resolved"):  # only once
        op.accept_proposal(inc.incident_id, ts=24.0)
    assert [c.action for c in commands] == ["HOLD", "REROUTE"]

    # no agent, no proposal
    bus, op, _ = hold_station(None)
    jam(bus, op)
    with pytest.raises(ValueError, match="no proposed route"):
        op.accept_proposal(op.incident_list()[0].incident_id, ts=22.0)


def test_manual_route_resolves_without_applied_action():
    bus, op, commands = hold_station(FixedAgent(REROUTE))
    jam(bus, op)
    manual = [(30.0, -50.0), (100.0, 100.0)]
    op.set_route("a", manual, ts=21.0)
    [inc] = op.incident_list()
    assert inc.status == "resolved" and inc.new_route == manual
    assert inc.applied_action is None and inc.proposed_route == DETOUR
    assert commands[-1].waypoints == manual


def test_execute_applies_a_synchronous_answer_at_once():
    bus, op, commands = hold_station(FixedAgent(GO_HOME), agent_autonomy="execute")
    jam(bus, op)
    assert [(c.action, c.ts) for c in commands] == [("HOLD", 15.0), ("REROUTE", 15.0)]
    assert commands[-1].waypoints == [(0.0, 0.0)]
    [inc] = op.incident_list()
    assert inc.status == "resolved" and inc.resolved_ts == 15.0
    assert inc.applied_action == "return_to_safe_zone" and inc.safe_zone_id == "launch-a"
    assert inc.new_route == [(0.0, 0.0)]
    assert [c.action for c in commands] == ["HOLD", "REROUTE"]  # and not stopped again


def test_execute_applies_an_asynchronous_answer_when_it_lands():
    # picked up by the next tick, at that tick's time
    agent = GatedAgent(answer=REROUTE)
    bus, op, commands = hold_station(agent, agent_autonomy="execute")
    jam(bus, op)
    assert [c.action for c in commands] == ["HOLD"]
    assert op.incident_list()[0].status == "analyzing"
    agent.gate.set()
    wait_futures_done(op)
    feed_mode(bus, op, 21.0, cn0=20.0, mode="HOLD")
    assert [(c.action, c.ts) for c in commands] == [("HOLD", 15.0), ("REROUTE", 21.0)]
    [inc] = op.incident_list()
    assert inc.status == "resolved" and inc.applied_action == "reroute"
    assert inc.resolved_ts == 21.0 and inc.new_route == DETOUR

    # polled while paused, without a time: the last tick's time is used
    agent = GatedAgent(answer=REROUTE)
    bus, op, commands = hold_station(agent, agent_autonomy="execute")
    jam(bus, op)
    agent.gate.set()
    wait_futures_done(op)
    assert op.poll_agents() is True
    assert [(c.action, c.ts) for c in commands] == [("HOLD", 15.0), ("REROUTE", 20.0)]
    assert op.poll_agents() is False

    # or with the time the caller gives
    agent = GatedAgent(answer=REROUTE)
    agent.gate.set()
    bus, op, commands = hold_station(agent, agent_autonomy="execute")
    jam(bus, op, end=16)  # the incident opens on the last tick, so no later tick polls
    assert op.wait_agents(timeout=5, ts=33.0)
    assert [(c.action, c.ts) for c in commands] == [("HOLD", 15.0), ("REROUTE", 33.0)]
    assert op.incident_list()[0].resolved_ts == 33.0


def wait_futures_done(op):
    """Let the worker threads finish without the station applying anything yet."""
    from concurrent.futures import wait

    wait(list(op._jobs.values()), timeout=5)


def test_hold_stays_open_in_both_modes():
    for autonomy in ("propose", "execute"):
        bus, op, commands = hold_station(FixedAgent(STAY), agent_autonomy=autonomy)
        jam(bus, op)
        [inc] = op.incident_list()
        assert inc.status == "awaiting_route" and inc.action == "hold"
        assert inc.proposed_route is None and inc.applied_action is None
        assert [c.action for c in commands] == ["HOLD"]
        # the operator can still route it by hand
        op.set_route("a", [(30.0, 50.0)], ts=21.0)
        assert op.incident_list()[0].status == "resolved"
        assert op.incident_list()[0].applied_action is None


def test_execute_leaves_the_incident_open_when_the_drone_cannot_take_a_route():
    agent = GatedAgent(answer=REROUTE)
    bus, op, commands = hold_station(agent, agent_autonomy="execute")
    jam(bus, op)
    feed_mode(bus, op, 21.0, cn0=20.0, mode="LANDING")  # the operator landed it meanwhile
    agent.gate.set()
    assert op.wait_agents(timeout=5)
    [inc] = op.incident_list()
    assert inc.status == "awaiting_route" and inc.action == "reroute"
    assert inc.proposed_route == DETOUR and inc.applied_action is None
    assert [c.action for c in commands] == ["HOLD"]


def test_execute_does_not_touch_an_incident_the_operator_already_closed():
    agent = GatedAgent(answer=REROUTE)
    bus, op, commands = hold_station(agent, agent_autonomy="execute")
    jam(bus, op)
    manual = [(30.0, -50.0)]
    op.set_route("a", manual, ts=21.0)
    agent.gate.set()
    op.wait_agents(timeout=5)
    [inc] = op.incident_list()
    assert inc.status == "resolved" and inc.new_route == manual and inc.applied_action is None
    assert [c.action for c in commands] == ["HOLD", "REROUTE"] and op.routes["a"] == manual
