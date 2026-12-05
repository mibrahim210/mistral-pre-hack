from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sim_core import JammerConfig, Scenario, SpooferConfig, WorldSnapshot, load_scenario
from webui.app import create_app
from webui.fake import FakeSimulation

FLEET = Path(__file__).resolve().parents[3] / "scenarios" / "fleet.toml"


def scenario() -> Scenario:
    return load_scenario(FLEET)


@pytest.fixture
def client():
    app = create_app(lambda: FakeSimulation(scenario()), speed=5.0, autoplay=False)
    with TestClient(app) as c:
        yield c


def snap(c) -> dict:
    return c.get("/api/snapshot").json()


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "<canvas" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_snapshot_validates(client):
    body = snap(client)
    ws = WorldSnapshot.model_validate(body["data"])
    assert len(ws.drones) == 3 and len(ws.jammers) == 2
    assert body["status"]["name"] == "fleet"
    assert body["status"]["playing"] is False


def test_pause_and_step(client):
    t0 = snap(client)["data"]["ts"]
    assert client.post("/api/control", json={"action": "step"}).status_code == 200
    assert snap(client)["data"]["ts"] == t0 + 1.0
    client.post("/api/control", json={"action": "pause"})
    assert snap(client)["data"]["ts"] == t0 + 1.0


def test_reset_and_speed_clamp(client):
    for _ in range(3):
        client.post("/api/control", json={"action": "step"})
    assert snap(client)["data"]["ts"] == 3.0
    client.post("/api/control", json={"action": "reset"})
    assert snap(client)["data"]["ts"] == 0.0
    assert client.post("/api/control", json={"speed": 1000}).json()["speed"] == 50
    assert client.post("/api/control", json={"speed": 0.01}).json()["speed"] == 0.25
    assert client.post("/api/control", json={"action": "play"}).json()["playing"] is True


def test_invalid_control(client):
    assert client.post("/api/control", json={"action": "explode"}).status_code == 422


def test_drone_command(client):
    r = client.post("/api/drones/alpha/command", json={"action": "HOLD"})
    assert r.status_code == 200
    client.post("/api/control", json={"action": "step"})
    modes = {d["state"]["drone_id"]: d["state"]["mode"] for d in snap(client)["data"]["drones"]}
    assert modes["alpha"] == "HOLD" and modes["bravo"] == "MISSION"
    assert client.post("/api/drones/nope/command", json={"action": "HOLD"}).status_code == 404
    assert client.post("/api/drones/alpha/command", json={"action": "DANCE"}).status_code == 422


def test_jammer_lifecycle(client):
    cfg = {"id": "jam-new", "x": 100, "y": 100, "deny_radius_m": 200}
    assert client.post("/api/jammers", json=cfg).status_code == 201
    ids = [j["jammer_id"] for j in snap(client)["data"]["jammers"]]
    assert "jam-new" in ids
    assert client.post("/api/jammers", json=cfg).status_code == 409
    assert client.post("/api/jammers", json={"id": "bad", "x": 0, "y": 0}).status_code == 422
    assert client.delete("/api/jammers/jam-new").status_code == 200
    ids = [j["jammer_id"] for j in snap(client)["data"]["jammers"]]
    assert "jam-new" not in ids
    assert client.delete("/api/jammers/jam-new").status_code == 404


def test_websocket_snapshot(client):
    with client.websocket_connect("/ws") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "snapshot"
        WorldSnapshot.model_validate(msg["data"])
        assert "playing" in msg["status"]
        client.post("/api/control", json={"action": "step"})
        assert ws.receive_json()["data"]["ts"] == 1.0


def test_background_loop_advances():
    app = create_app(lambda: FakeSimulation(scenario()), speed=50.0, autoplay=True)
    with TestClient(app) as c, c.websocket_connect("/ws") as ws:
        first = ws.receive_json()["data"]["ts"]
        for _ in range(3):
            last = ws.receive_json()["data"]["ts"]
        assert last > first


# ---- FakeSimulation itself ------------------------------------------------
def test_fake_moves_along_waypoints():
    sim = FakeSimulation(scenario())
    s0 = sim.step()
    s1 = sim.step()
    a0 = next(d for d in s0.drones if d.state.drone_id == "alpha").state
    a1 = next(d for d in s1.drones if d.state.drone_id == "alpha").state
    assert (a0.x, a0.y) == (300, 2000)
    assert a1.x == pytest.approx(315) and a1.y == pytest.approx(2000)
    assert a1.heading_rad == pytest.approx(0)


def test_fake_jammer_degrades_and_drifts():
    sc = scenario()
    sc.drones = sc.drones[:1]
    sc.jammers = []
    sim = FakeSimulation(sc)
    sim.step()
    clean = sim.step().drones[0].telemetry
    assert clean.fix_valid and clean.avg_cn0 > 37
    # jammer right on the drone's route
    sim.add_jammer(JammerConfig(id="j", x=1000, y=2000, deny_radius_m=300))
    errs = []
    saw_nofix = False
    for _ in range(60):
        v = sim.step().drones[0]
        if not v.telemetry.fix_valid:
            saw_nofix = True
            errs.append(
                ((v.telemetry.x - v.state.x) ** 2 + (v.telemetry.y - v.state.y) ** 2) ** 0.5
            )
    assert saw_nofix
    assert errs[-1] > errs[0]  # drift grows without a fix
    sim.remove_jammer("j")
    with pytest.raises(KeyError):
        sim.remove_jammer("j")
    with pytest.raises(ValueError):
        sim.add_jammer(JammerConfig(id="j2", x=0, y=0, deny_radius_m=1))
        sim.add_jammer(JammerConfig(id="j2", x=0, y=0, deny_radius_m=1))


def test_fake_commands_and_finish():
    sim = FakeSimulation(scenario())
    sim.step()
    sim.send_command("alpha", "LAND")
    for _ in range(10):
        sim.step()
    modes = {d.state.drone_id: d.state.mode for d in sim.snapshot().drones}
    assert modes["alpha"] == "LANDED"
    with pytest.raises(KeyError):
        sim.send_command("zzz", "HOLD")
    assert not sim.finished


# ---- spoofers, forecasts, anomalies, alerts -------------------------------
def spoof_scenario() -> Scenario:
    sc = scenario()
    sc.drones = sc.drones[:1]  # alpha flies east along y=2000 at 15 m/s
    sc.spoofers = [SpooferConfig(id="sp", x=600, y=2000, radius_m=400, offset_y_m=300, drift_mps=6)]
    return sc


def test_spoofer_lifecycle(client):
    cfg = {"id": "sp-new", "x": 100, "y": 100, "radius_m": 250}
    assert client.post("/api/spoofers", json=cfg).status_code == 201
    got = snap(client)["data"]["spoofers"]
    assert [s["spoofer_id"] for s in got] == ["sp-new"] and got[0]["radius_m"] == 250
    assert client.post("/api/spoofers", json=cfg).status_code == 409
    assert client.post("/api/spoofers", json={"id": "bad"}).status_code == 422
    assert client.delete("/api/spoofers/sp-new").status_code == 200
    assert snap(client)["data"]["spoofers"] == []
    assert client.delete("/api/spoofers/sp-new").status_code == 404


def test_fake_spoofing_forecasts_anomalies_alerts():
    sim = FakeSimulation(spoof_scenario())
    last = None
    for _ in range(40):
        last = WorldSnapshot.model_validate(sim.step().model_dump(mode="json"))
    assert last.store == "memory"
    assert [s.spoofer_id for s in last.spoofers] == ["sp"]
    v = last.drones[0]
    t = v.telemetry
    # captured: the position walks away while the fix stays valid and the signal looks too clean
    assert v.interference.spoof is not None and v.interference.spoof.spoofer_id == "sp"
    assert t.fix_valid and t.cn0_std < 1.0 and t.avg_cn0 > 41
    assert ((t.x - v.state.x) ** 2 + (t.y - v.state.y) ** 2) ** 0.5 > 50
    assert {f.signal for f in v.forecasts} == {"avg_cn0", "cn0_std", "sat_count"}
    f = v.forecasts[0]
    assert len(f.median) == len(f.lo) == len(f.hi) > 5 and f.start_ts > f.issued_ts
    assert [a.kind for a in v.anomalies] == ["spoofing_suspected"]
    assert any(a.kind == "spoofing_suspected" and a.drone_id == "alpha" for a in last.alerts)


def test_fake_jamming_raises_alerts():
    sc = scenario()
    sc.drones = sc.drones[:1]
    sc.jammers = [JammerConfig(id="j", x=1000, y=2000, deny_radius_m=300)]
    sim = FakeSimulation(sc)
    kinds = set()
    for _ in range(70):
        s = sim.step()
        kinds |= {a.kind for a in s.drones[0].anomalies}
    assert "signal_loss" in kinds and "jamming_suspected" in kinds
    assert {a.kind for a in s.alerts} >= {"signal_loss", "jamming_suspected"}
    assert not FakeSimulation(scenario()).step().alerts


def test_page_has_new_elements(client):
    html = client.get("/").text
    for needle in (
        'id="alert-log"',
        'id="chart"',
        'id="store"',
        'id="chart-signal"',
        "Spoofer zone",
    ):
        assert needle in html
    js = client.get("/static/app.js").text
    assert "Waiting for a forecast" in js and "Jamming suspected" in js
