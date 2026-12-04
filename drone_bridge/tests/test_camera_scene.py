"""Tests for M8b Step 2: camera endpoints, rate-limit cache, X-Frame-Meta, scene markers, and yaw."""
import json
import struct
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from drone_bridge.bridge import create_app
from drone_bridge.mav import AirSimCamera, GLITCH, IdentityError


def _fake_png(width=960, height=540):
    # Minimal valid PNG signature + IHDR chunk with exact width/height
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00" + b"\x00\x00\x00\x00"


class FakeAirSimClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.image_calls = []
        self.client = SimpleNamespace(close=lambda: None)

    def simGetImage(self, cam_id, image_type, vehicle_name="Drone1", external=False):
        if self.fail:
            raise ConnectionError("AirSim unreachable")
        self.image_calls.append((cam_id, image_type, vehicle_name, external))
        return _fake_png(960, 540) if cam_id in ("chase", "overview") else _fake_png(640, 360)

    def simGetCameraInfo(self, cam_id, vehicle_name="Drone1", external=False):
        return SimpleNamespace(
            fov=72.0 if cam_id == "overview" else 90.0,
            pose=SimpleNamespace(
                position=SimpleNamespace(x_val=-50.0 if cam_id == "overview" else -12.0, y_val=26.0 if cam_id == "overview" else 0.0, z_val=-48.0 if cam_id == "overview" else -25.0),
                orientation=SimpleNamespace(w_val=0.954, x_val=-0.0405, y_val=-0.2556, z_val=-0.1511),
            ),
        )

    def simGetGroundTruthKinematics(self, vehicle_name="Drone1"):
        return SimpleNamespace(position=SimpleNamespace(x_val=0.0, y_val=0.0, z_val=-20.0))


class SceneFakeLink:
    def __init__(self):
        self.sitl = True
        self.armed = False
        self.mode = "STABILIZE"
        self.alt = 0.0
        self.hdg = 0.0
        self.events = []
        self.param_writes = []
        self.glitch = 0.0

    def start(self): pass
    def close(self): pass

    def verify_identity(self):
        if not self.sitl:
            raise IdentityError("non-SITL")

    def snapshot(self):
        return dict(
            sitl_ok=self.sitl, mode=self.mode, armed=self.armed,
            relative_alt_m=self.alt, heading_deg=self.hdg,
            rc3_override=False, last_statustext=[], telemetry_age_s=0.1,
        )

    def set_mode(self, mode, operation_id="operator"):
        self.verify_identity()
        self.mode = mode
        self.events.append(("mode", mode))
        if mode == "LAND":
            self.armed = False
            self.alt = 0.0
        return dict(sent=True, ack_result=0, ack_ms=1.0, observed_mode=mode, observed_ms=2.0, error=None)

    def arm(self):
        self.armed = True
        self.events.append(("arm",))
        return dict(sent=True, ack_result=0, ack_ms=1.0, observed_mode=None, observed_ms=None, error=None)

    def takeoff(self):
        self.alt = 20.0
        self.events.append(("takeoff",))
        return dict(sent=True, ack_result=0, ack_ms=1.0, observed_mode=None, observed_ms=None, error=None)

    def set_yaw(self, heading_deg):
        self.verify_identity()
        self.hdg = heading_deg % 360.0
        self.events.append(("yaw", self.mode, self.hdg))
        return dict(sent=True, ack_result=0, ack_ms=1.0, observed_mode=None, observed_ms=None, error=None)

    def set_rc3(self, enabled):
        self.events.append(("rc3", enabled))

    def get_param(self, name):
        assert name == GLITCH
        return self.glitch

    def set_param(self, name, value):
        assert name == GLITCH
        self.glitch = value
        self.param_writes.append((name, value))


class SceneFakeTruth:
    def __init__(self):
        self.calls = []
        self.corridor_a = None
        self.corridor_b = None
        self.ew_center = None
        self.ew_radius_m = None

    def start(self): pass
    def close(self): pass

    def flush(self):
        self.calls.append(("flush",))

    def snapshot(self):
        return dict(true_ned=[0.0, 0.0, -20.0], reported_ned=[5.0, 0.0, -20.0], separation_m=5.0)

    def scene_points(self):
        return dict(
            corridor_a=self.corridor_a, corridor_b=self.corridor_b,
            ew_center=self.ew_center, ew_radius_m=self.ew_radius_m,
        )

    def set_corridor(self, hover_ned, heading_deg):
        self.corridor_a = list(hover_ned)
        self.corridor_b = [hover_ned[0] + 150.0, hover_ned[1], hover_ned[2]]
        self.calls.append(("corridor", heading_deg))

    def set_ew_ring(self, hover_ned, heading_deg, radius_m=25.0, ahead_m=40.0):
        self.ew_center = [hover_ned[0] + ahead_m, hover_ned[1], 0.0]
        self.ew_radius_m = radius_m
        self.calls.append(("ew_ring", heading_deg))

    def clear_ew_ring(self):
        self.ew_center = None
        self.ew_radius_m = None
        self.calls.append(("clear_ew_ring",))

    def apply_scene_cosmetics(self, tod_on, fog, dust):
        self.calls.append(("cosmetics_on", tod_on, fog, dust))

    def reset_scene_cosmetics(self):
        self.corridor_a = self.corridor_b = None
        self.ew_center = self.ew_radius_m = None
        self.calls.append(("cosmetics_off",))


def test_camera_allowlist_auth_rate_limit_and_meta(tmp_path):
    fake_rpc = FakeAirSimClient()
    link = SceneFakeLink()
    truth = SceneFakeTruth()
    cam = AirSimCamera(client_factory=lambda: fake_rpc, min_interval_s=0.25)
    with TestClient(create_app(link, truth, "secret-tok", tmp_path, step_period=0.005, camera=cam,
                               scene_cfg={"yaw_deg": 120, "fog": 0.15, "dust": 0.10, "tod": "on"})) as c:
        # Token required on new endpoints
        assert c.get("/camera/chase").status_code == 401
        assert c.get("/camera/chase/frame").status_code == 401

        c.headers["X-Bridge-Token"] = "secret-tok"
        # Unknown camera -> 404
        assert c.get("/camera/rear").status_code == 404
        assert c.get("/camera/rear/frame").status_code == 404

        # Allowlisted chase and front ("0")
        r1 = c.get("/camera/chase/frame")
        assert r1.status_code == 200
        assert r1.headers["content-type"] == "image/png"
        assert r1.content.startswith(b"\x89PNG")
        meta_raw = r1.headers["x-frame-meta"]
        assert len(meta_raw.encode("utf-8")) < 2048
        meta = json.loads(meta_raw)
        assert meta["width"] == 960 and meta["height"] == 540 and meta["fov_deg"] == 90.0
        assert len(meta["camera"]["position"]) == 3
        assert len(meta["camera"]["orientation"]) == 4
        assert meta["points"]["true"] == [0.0, 0.0, -20.0]
        assert meta["points"]["reported"] == [5.0, 0.0, -20.0]
        assert meta["separation_m"] == 5.0
        assert meta["disturbance_active"] is False

        # Second immediate call hits <=4 fps cache (still 1 RPC call for chase)
        r2 = c.get("/camera/chase")
        assert r2.status_code == 200
        assert len(fake_rpc.image_calls) == 1

        # Front maps to camera "0"
        rf = c.get("/camera/front/frame")
        assert rf.status_code == 200
        assert fake_rpc.image_calls[-1][0] == "0"
        fmeta = json.loads(rf.headers["x-frame-meta"])
        assert fmeta["width"] == 640 and fmeta["height"] == 360


def test_camera_503_when_airsim_down(tmp_path):
    cam = AirSimCamera(client_factory=lambda: FakeAirSimClient(fail=True), min_interval_s=0.25)
    with TestClient(create_app(SceneFakeLink(), SceneFakeTruth(), "secret-tok", tmp_path, camera=cam)) as c:
        c.headers["X-Bridge-Token"] = "secret-tok"
        r = c.get("/camera/chase/frame")
        assert r.status_code == 503
        assert "secret-tok" not in r.text


def test_prepare_yaw_markers_disturbance_and_reset_no_extra_param_writes(tmp_path):
    link = SceneFakeLink()
    truth = SceneFakeTruth()
    cam = AirSimCamera(client_factory=lambda: FakeAirSimClient(), min_interval_s=0.0)
    with TestClient(create_app(link, truth, "secret-tok", tmp_path, step_period=0.01, camera=cam,
                               scene_cfg={"yaw_deg": 120, "fog": 0.15, "dust": 0.10, "tod": "on"})) as c:
        c.headers["X-Bridge-Token"] = "secret-tok"
        rp = c.post("/prepare")
        assert rp.status_code == 200
        # Yaw sent in GUIDED before LOITER
        yaw_idx = next(i for i, e in enumerate(link.events) if e[0] == "yaw")
        loiter_idx = next(i for i, e in enumerate(link.events) if e == ("mode", "LOITER"))
        assert link.events[yaw_idx] == ("yaw", "GUIDED", 120.0)
        assert yaw_idx < loiter_idx
        assert ("corridor", 120.0) in truth.calls
        assert ("cosmetics_on", True, 0.15, 0.10) in truth.calls
        assert link.param_writes == []

        # Disturbance start draws EW ring; frame meta exposes ew_center & corridor
        assert c.post("/disturbance/start", json={"run_id": "r1", "scenario_id": "2.1.2"}).status_code == 200
        assert ("ew_ring", 120.0) in truth.calls
        meta = json.loads(c.get("/camera/chase/frame").headers["x-frame-meta"])
        assert meta["disturbance_active"] is True
        assert meta["points"]["ew_center"] is not None
        assert meta["points"]["ew_radius_m"] == 25.0
        assert meta["points"]["corridor_a"] is not None and meta["points"]["corridor_b"] is not None

        # Disturbance stop removes EW ring
        assert c.post("/disturbance/stop").status_code == 200
        assert ("clear_ew_ring",) in truth.calls
        meta2 = json.loads(c.get("/camera/chase/frame").headers["x-frame-meta"])
        assert meta2["points"]["ew_center"] is None

        # Reset turns weather/tod off and clears markers
        assert c.post("/reset").status_code == 200
        assert ("cosmetics_off",) in truth.calls
        # Only SIM_GPS1_GLTCH_X was ever written
        assert all(name == GLITCH for name, _ in link.param_writes)


def test_corridor_drawn_at_ground_plus_30cm_and_trace_thickness_halved():
    from drone_bridge.mav import AirSimTruth
    t = AirSimTruth(SceneFakeLink())
    t.ground_z = 2.5
    t.set_corridor([0.0, 0.0, -17.5], 0.0)
    pts = t.scene_points()
    assert pts["corridor_a"][2] == pytest.approx(2.2)
    assert pts["corridor_b"][2] == pytest.approx(2.2)
    assert AirSimTruth.TRACE_THICKNESS == 10


def test_overview_camera_external_and_scene_in_state(tmp_path):
    fake_client = FakeAirSimClient()
    cam = AirSimCamera(client_factory=lambda: fake_client, min_interval_s=0.0)
    link = SceneFakeLink()
    truth = SceneFakeTruth()
    app = create_app(link=link, truth=truth, token="tok", log_dir=tmp_path, step_period=0.01, camera=cam)
    with TestClient(app, headers={"X-Bridge-Token": "tok"}) as c:
        r = c.get("/camera/overview/frame")
        assert r.status_code == 200
        assert r.content.startswith(b"\x89PNG")
        meta = json.loads(r.headers["x-frame-meta"])
        assert meta["width"] == 960 and meta["height"] == 540
        assert meta["fov_deg"] == 72.0
        assert meta["camera"]["position"] == [-50.0, 26.0, -48.0]
        assert ("overview", 0, "", True) in fake_client.image_calls
        st = c.get("/state").json()
        assert "scene" in st
        assert st["scene"]["first_boot_home_ned"] == [0.0, 0.0, -20.0]
