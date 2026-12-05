"""Web UI API tests for swarm spawning, mode toggling, ML_NAV, and tactical decisions."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from runner import Simulation
from sim_core import WorldSnapshot, load_scenario
from webui.app import create_app
from webui.fake import FakeSimulation

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def _swarm_scenario():
    sc = load_scenario(SCENARIOS / "swarm_triangulate.toml")
    sc.operator.store = "memory"
    sc.operator.detect = False
    sc.operator.agent = "stub"
    return sc


def _snap(c) -> dict:
    return c.get("/api/snapshot").json()


def _step(c, n: int = 1) -> None:
    for _ in range(n):
        c.post("/api/control", json={"action": "step"})


def test_mode_swarm_and_nav_mode_endpoints_on_fake():
    app = create_app(lambda: FakeSimulation(_swarm_scenario()), autoplay=False)
    with TestClient(app) as c:
        data = _snap(c)["data"]
        ws = WorldSnapshot.model_validate(data)
        assert ws.mode == "triangulate_map" and len(ws.drones) == 6

        # Toggle mode
        assert c.post("/api/mode", json={"mode": "standard"}).status_code == 200
        assert _snap(c)["data"]["mode"] == "standard"
        assert c.post("/api/mode", json={"mode": "triangulate_map"}).status_code == 200
        assert c.post("/api/mode", json={"mode": "invalid"}).status_code == 422

        # Toggle single drone nav-mode
        r = c.post("/api/drones/s1-1/nav-mode", json={"nav_mode": "ML_NAV"})
        assert r.status_code == 200 and r.json() == {"drone_id": "s1-1", "nav_mode": "ML_NAV"}
        d1 = next(d for d in _snap(c)["data"]["drones"] if d["state"]["drone_id"] == "s1-1")
        assert d1["state"]["nav_mode"] == "ML_NAV"
        assert c.post("/api/drones/nope/nav-mode", json={"nav_mode": "ML_NAV"}).status_code == 404

        # Spawn a second swarm via API
        r = c.post(
            "/api/swarms",
            json={
                "origin": [500, 3500],
                "target": [5000, 3500],
                "count": 4,
                "formation": "ring",
                "spacing_m": 200,
            },
        )
        assert r.status_code == 201
        body = r.json()
        assert body["swarm_id"] == "swarm-2" and len(body["drone_ids"]) == 4
        assert len(_snap(c)["data"]["drones"]) == 10

        # Out-of-bounds swarm rejected
        assert (
            c.post("/api/swarms", json={"origin": [-10, 500], "target": [500, 500]}).status_code
            == 422
        )

        # Swarm commands
        assert (
            c.post(
                "/api/swarms/swarm-2/command",
                json={"action": "SET_NAV_MODE", "nav_mode": "ML_NAV"},
            ).status_code
            == 200
        )
        s2 = [d for d in _snap(c)["data"]["drones"] if d["state"]["swarm_id"] == "swarm-2"]
        assert all(d["state"]["nav_mode"] == "ML_NAV" for d in s2)
        assert (
            c.post("/api/swarms/swarm-2/command", json={"action": "SET_NAV_MODE"}).status_code
            == 422
        )
        assert c.post("/api/swarms/nope/command", json={"action": "HOLD"}).status_code == 404


def test_decision_endpoints_end_to_end_with_real_simulation():
    app = create_app(lambda: Simulation(_swarm_scenario()), autoplay=False)
    with TestClient(app) as c:
        dec = None
        for _ in range(130):
            _step(c)
            decs = _snap(c)["data"]["swarm_decisions"]
            if decs and decs[0]["status"] == "awaiting_decision":
                dec = decs[0]
                break
        assert dec is not None
        dec_id = dec["decision_id"]

        # Re-analyze endpoint works
        r = c.post(f"/api/decisions/{dec_id}/reanalyze")
        assert r.status_code == 200 and r.json()["status"] == "awaiting_decision"
        assert c.post("/api/decisions/nope/reanalyze").status_code == 404

        # Invalid option id -> 404
        assert (
            c.post(f"/api/decisions/{dec_id}/execute", json={"option_id": "nope"}).status_code
            == 404
        )

        # Execute ML-Nav option
        ml_opt = next(o for o in dec["options"] if o["kind"] == "PROCEED_ML_NAV")
        r = c.post(f"/api/decisions/{dec_id}/execute", json={"option_id": ml_opt["option_id"]})
        assert r.status_code == 200 and r.json()["status"] == "executed"

        # Executing again -> 409 conflict
        assert (
            c.post(
                f"/api/decisions/{dec_id}/execute", json={"option_id": ml_opt["option_id"]}
            ).status_code
            == 409
        )
        # Dismissing an executed decision -> 409 conflict
        assert c.post(f"/api/decisions/{dec_id}/dismiss").status_code == 409

        _step(c, 3)
        drones = _snap(c)["data"]["drones"]
        assert all(d["state"]["nav_mode"] == "ML_NAV" for d in drones)


def test_swarm_scenario_autoplays_when_planned():
    app = create_app(lambda: FakeSimulation(_swarm_scenario()), autoplay=None)
    with TestClient(app) as c:
        assert _snap(c)["status"]["playing"] is True


def test_webui_html_has_swarm_and_triangulation_controls():
    app = create_app(lambda: FakeSimulation(_swarm_scenario()), autoplay=False)
    with TestClient(app) as c:
        html = c.get("/").text
        for needle in (
            'id="op-mode"',
            'id="chk-hide-truth"',
            'id="btn-add-swarm"',
            'id="decisions-panel"',
            "Triangulate &amp; Map",
            "Operator View (Hide Truth)",
        ):
            assert needle in html


def test_fake_demo_spoofer_probe_wait_swarm_id_collision_and_websocket():
    from webui.fake import add_demo_spoofer

    # 1. add_demo_spoofer works on swarm-only scenarios (no IndexError)
    fsim = FakeSimulation(_swarm_scenario())
    add_demo_spoofer(fsim)
    assert len(fsim._spoofers) == 1

    # 2. FakeSimulation populates d.telemetry and waits for PROBE_TRIANGULATE probes to fly
    fsim2 = FakeSimulation(_swarm_scenario())
    fdec = None
    for _ in range(150):
        fsnap = fsim2.step()
        if fsnap.swarm_decisions and fsnap.swarm_decisions[0].status == "awaiting_decision":
            fdec = fsnap.swarm_decisions[0]
            break
    assert fdec is not None
    assert fsim2._drones["s1-1"].telemetry is not None
    fpr = next(o for o in fdec.options if o.kind == "PROBE_TRIANGULATE")
    fsim2.execute_decision(fdec.decision_id, fpr.option_id)
    assert fsim2.step().swarm_decisions[0].status == "mapping"

    # 3. /api/swarms auto-naming avoids drone ID collisions when a custom swarm used prefix s2
    app = create_app(lambda: FakeSimulation(_swarm_scenario()), autoplay=False)
    with TestClient(app) as c:
        r_custom = c.post(
            "/api/swarms",
            json={"id": "s2", "origin": [500, 3500], "target": [5000, 3500], "count": 4},
        )
        assert r_custom.status_code == 201
        r_auto = c.post(
            "/api/swarms",
            json={"origin": [500, 500], "target": [5000, 500], "count": 4},
        )
        assert r_auto.status_code == 201
        assert r_auto.json()["swarm_id"] == "swarm-3"

        # 4. WebSocket streams valid triangulation WorldSnapshot JSON
        with c.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "snapshot"
            snap = WorldSnapshot.model_validate(msg["data"])
            assert snap.mode == "triangulate_map"
            assert len(snap.drones) == 14
