"""FastAPI app: steps a simulation in the background and streams snapshots to browsers."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from pathlib import Path
from typing import Literal, Protocol

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sim_core import JammerConfig, Scenario, SpooferConfig, WorldSnapshot

STATIC_DIR = Path(__file__).parent / "static"
MIN_SPEED, MAX_SPEED = 0.25, 50.0


class SimLike(Protocol):
    scenario: Scenario

    @property
    def finished(self) -> bool: ...
    def step(self) -> WorldSnapshot: ...
    def snapshot(self) -> WorldSnapshot: ...
    def send_command(self, drone_id: str, action: str) -> None: ...
    def add_jammer(self, config: JammerConfig) -> None: ...
    def remove_jammer(self, jammer_id: str) -> None: ...
    def add_spoofer(self, config: SpooferConfig) -> None: ...
    def remove_spoofer(self, spoofer_id: str) -> None: ...


class ControlBody(BaseModel):
    action: Literal["play", "pause", "reset", "step"] | None = None
    speed: float | None = None


class CommandBody(BaseModel):
    action: Literal["HOLD", "RESUME", "LAND"]


class _Runtime:
    def __init__(self, factory: Callable[[], SimLike], speed: float, autoplay: bool) -> None:
        self.factory = factory
        self.speed = min(max(speed, MIN_SPEED), MAX_SPEED)
        self.playing = autoplay
        self.clients: set[WebSocket] = set()
        self._new_sim()

    def close_sim(self) -> None:
        """Let the simulation write what it still holds (telemetry not yet stored)."""
        close = getattr(getattr(self, "sim", None), "close", None)
        if close is not None:
            close()

    def _new_sim(self) -> None:
        self.close_sim()
        self.sim = self.factory()
        self.latest = self.sim.step()  # tick 0, so the first frame already has drones

    def status(self) -> dict:
        return {
            "playing": self.playing,
            "speed": self.speed,
            "finished": self.sim.finished,
            "name": self.sim.scenario.name,
        }

    def message(self) -> dict:
        return {
            "type": "snapshot",
            "data": self.latest.model_dump(mode="json"),
            "status": self.status(),
        }

    async def broadcast(self) -> None:
        msg = self.message()
        for ws in list(self.clients):
            try:
                await ws.send_json(msg)
            except Exception:  # noqa: BLE001 - any send failure means the client is gone
                self.clients.discard(ws)

    def advance(self) -> None:
        self.latest = self.sim.step()

    async def run(self) -> None:
        while True:
            if self.playing and not self.sim.finished:
                self.advance()
                await self.broadcast()
                if self.sim.finished:
                    await self.broadcast()  # push the final status
                await asyncio.sleep(self.sim.scenario.dt / self.speed)
            else:
                await asyncio.sleep(0.05)


def create_app(
    sim_factory: Callable[[], SimLike], speed: float = 5.0, autoplay: bool = True
) -> FastAPI:
    rt = _Runtime(sim_factory, speed, autoplay)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(rt.run())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            rt.close_sim()

    app = FastAPI(title="GNSS jamming sim", lifespan=lifespan)
    app.state.runtime = rt

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/snapshot")
    def get_snapshot() -> dict:
        return {"data": rt.latest.model_dump(mode="json"), "status": rt.status()}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        rt.clients.add(ws)
        try:
            await ws.send_json(rt.message())
            while True:
                await ws.receive_text()  # ignore input; detects disconnects
        except WebSocketDisconnect:
            pass
        finally:
            rt.clients.discard(ws)

    @app.post("/api/control")
    async def control(body: ControlBody) -> dict:
        if body.speed is not None:
            rt.speed = min(max(body.speed, MIN_SPEED), MAX_SPEED)
        if body.action == "play":
            rt.playing = True
        elif body.action == "pause":
            rt.playing = False
        elif body.action == "reset":
            rt._new_sim()
        elif body.action == "step":
            rt.playing = False
            if not rt.sim.finished:
                rt.advance()
        await rt.broadcast()
        return rt.status()

    def _jammer_ids() -> set[str]:
        return {j.jammer_id for j in rt.sim.snapshot().jammers}

    @app.post("/api/drones/{drone_id}/command")
    async def command(drone_id: str, body: CommandBody) -> dict:
        if drone_id not in {d.state.drone_id for d in rt.latest.drones}:
            raise HTTPException(404, f"unknown drone: {drone_id}")
        try:
            rt.sim.send_command(drone_id, body.action)
        except KeyError:
            raise HTTPException(404, f"unknown drone: {drone_id}") from None
        return {"drone_id": drone_id, "action": body.action}

    async def _refresh() -> None:
        rt.latest = rt.sim.snapshot()
        await rt.broadcast()

    @app.post("/api/jammers", status_code=201)
    async def add_jammer(config: JammerConfig) -> dict:
        if config.id in _jammer_ids():
            raise HTTPException(409, f"jammer id already used: {config.id}")
        try:
            rt.sim.add_jammer(config)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return {"jammer_id": config.id}

    @app.delete("/api/jammers/{jammer_id}")
    async def remove_jammer(jammer_id: str) -> dict:
        if jammer_id not in _jammer_ids():
            raise HTTPException(404, f"unknown jammer: {jammer_id}")
        try:
            rt.sim.remove_jammer(jammer_id)
        except KeyError:
            raise HTTPException(404, f"unknown jammer: {jammer_id}") from None
        await _refresh()
        return {"jammer_id": jammer_id}

    def _spoofer_ids() -> set[str]:
        return {s.spoofer_id for s in rt.sim.snapshot().spoofers}

    @app.post("/api/spoofers", status_code=201)
    async def add_spoofer(config: SpooferConfig) -> dict:
        if config.id in _spoofer_ids():
            raise HTTPException(409, f"spoofer id already used: {config.id}")
        try:
            rt.sim.add_spoofer(config)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return {"spoofer_id": config.id}

    @app.delete("/api/spoofers/{spoofer_id}")
    async def remove_spoofer(spoofer_id: str) -> dict:
        if spoofer_id not in _spoofer_ids():
            raise HTTPException(404, f"unknown spoofer: {spoofer_id}")
        try:
            rt.sim.remove_spoofer(spoofer_id)
        except KeyError:
            raise HTTPException(404, f"unknown spoofer: {spoofer_id}") from None
        await _refresh()
        return {"spoofer_id": spoofer_id}

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
