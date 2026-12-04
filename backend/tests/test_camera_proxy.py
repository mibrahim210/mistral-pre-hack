"""Tests for M8b Step 3: backend /drone/camera/{name} and /drone/camera/{name}/frame proxy."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException


@pytest.fixture
def main_mod():
    from app import main
    from app.config import get_settings
    try:
        yield main
    finally:
        get_settings.cache_clear()


def test_camera_proxy_fake_mode_returns_404(monkeypatch, main_mod):
    main = main_mod
    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(
        drone_mode="fake", drone_bridge_url="http://bridge:8700", bridge_token="secret-bridge-tok"
    ))
    for fn in (main.drone_camera, main.drone_camera_frame):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(fn("chase"))
        assert exc.value.status_code == 404
        assert exc.value.detail == "no simulator in fake mode"


def test_camera_proxy_forwards_png_and_meta_header(monkeypatch, main_mod):
    main = main_mod
    captured = {}
    meta = json.dumps({"width": 960, "height": 540, "fov_deg": 90.0})
    png = b"\x89PNG\r\n\x1a\nfake-png-bytes"

    class FakeClient:
        def __init__(self, timeout):
            captured["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            captured["url"] = url
            captured["headers"] = headers
            return SimpleNamespace(
                status_code=200,
                content=png,
                headers={"x-frame-meta": meta} if url.endswith("/frame") else {},
            )

    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(
        drone_mode="bridge", drone_bridge_url="http://host.docker.internal:8700", bridge_token="secret-bridge-tok"
    ))
    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)

    r1 = asyncio.run(main.drone_camera("front"))
    assert r1.media_type == "image/png"
    assert r1.body == png
    assert r1.headers["cache-control"] == "no-store"
    assert captured["url"] == "http://host.docker.internal:8700/camera/front"
    assert captured["headers"] == {"X-Bridge-Token": "secret-bridge-tok"}
    assert captured["timeout"] == 2.0

    r2 = asyncio.run(main.drone_camera_frame("chase"))
    assert r2.media_type == "image/png"
    assert r2.body == png
    assert r2.headers["cache-control"] == "no-store"
    assert r2.headers["x-frame-meta"] == meta
    assert r2.headers["access-control-expose-headers"] == "X-Frame-Meta"

    r3 = asyncio.run(main.drone_camera_frame("overview"))
    assert r3.media_type == "image/png"
    assert r3.body == png
    assert captured["url"] == "http://host.docker.internal:8700/camera/overview/frame"
    assert r3.headers["x-frame-meta"] == meta


def test_camera_proxy_bridge_down_returns_503_without_token(monkeypatch, main_mod):
    main = main_mod
    class FailingClient:
        def __init__(self, timeout): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def get(self, url, headers=None):
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(
        drone_mode="bridge", drone_bridge_url="http://host.docker.internal:8700", bridge_token="secret-bridge-tok"
    ))
    monkeypatch.setattr(main.httpx, "AsyncClient", FailingClient)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(main.drone_camera_frame("chase"))
    assert exc.value.status_code == 503
    assert "secret-bridge-tok" not in str(exc.value.detail)
