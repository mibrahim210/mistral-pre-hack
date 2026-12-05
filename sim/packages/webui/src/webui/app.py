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
from pydantic import BaseModel, Field
from sim_core import (
    DroneConfig,
    JammerConfig,
    NavMode,
    OperatorMode,
    Scenario,
    SpooferConfig,
    SwarmConfig,
    SwarmDecision,
    SwarmFormation,
    WorldSnapshot,
    expand_swarms,
)

STATIC_DIR = Path(__file__).parent / "static"
MIN_SPEED, MAX_SPEED = 0.25, 50.0
DRONE_NAMES = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
               "india", "juliett", "kilo", "lima", "mike", "november", "oscar", "papa")  # fmt: skip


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
    def add_drone(self, config: DroneConfig) -> None: ...
    def remove_drone(self, drone_id: str) -> None: ...
    def set_route(self, drone_id: str, waypoints: list[tuple[float, float]]) -> None: ...
    def dismiss_incident(self, incident_id: str, resume: bool = True) -> None: ...
    def set_nav_mode(self, drone_id: str, nav_mode: NavMode) -> None: ...
    def add_swarm(self, config: SwarmConfig) -> list[str]: ...
    def send_swarm_command(
        self, swarm_id: str, action: str, nav_mode: NavMode | None = None
    ) -> list[str]: ...
    def set_mode(self, mode: OperatorMode) -> None: ...
    def execute_decision(self, decision_id: str, option_id: str) -> SwarmDecision: ...
    def reanalyze_decision(self, decision_id: str) -> SwarmDecision: ...
    def dismiss_decision(self, decision_id: str, resume: bool = True) -> SwarmDecision: ...

    # Optional: ``poll() -> bool`` applies work that finished in the background (agent answers);
    # called while paused, and a True result is broadcast.


class ControlBody(BaseModel):
    action: Literal["play", "pause", "reset", "step"] | None = None
    speed: float | None = None


class CommandBody(BaseModel):
    action: Literal["HOLD", "RESUME", "LAND"]


class NavModeBody(BaseModel):
    nav_mode: NavMode


class ModeBody(BaseModel):
    mode: OperatorMode


class SwarmBody(BaseModel):
    origin: tuple[float, float]
    target: tuple[float, float]
    count: int = Field(default=6, ge=2, le=16)
    formation: SwarmFormation = "wedge"
    spacing_m: float = Field(default=260.0, gt=20.0, le=1500.0)
    speed_mps: float = Field(default=15.0, gt=0.0, le=60.0)
    id: str | None = Field(default=None, min_length=1, max_length=24, pattern=r"^[\w-]+$")


class SwarmCommandBody(BaseModel):
    action: Literal["HOLD", "RESUME", "LAND", "SET_NAV_MODE"]
    nav_mode: NavMode | None = None


class ExecuteDecisionBody(BaseModel):
    option_id: str = Field(min_length=1)


class DroneBody(BaseModel):
    """A drone placed on the map: it waits at (x, y) until it is given an itinerary."""

    x: float
    y: float
    id: str | None = Field(default=None, min_length=1, max_length=24, pattern=r"^[\w-]+$")
    speed_mps: float = Field(default=15.0, gt=0, le=60)


class RouteBody(BaseModel):
    waypoints: list[tuple[float, float]] = Field(min_length=1)


class DismissBody(BaseModel):
    resume: bool = True


class _Runtime:
    def __init__(self, factory: Callable[[], SimLike], speed: float, autoplay: bool | None) -> None:
        self.factory = factory
        self.speed = min(max(speed, MIN_SPEED), MAX_SPEED)
        self.auto = autoplay is None  # start paused when the scenario still needs planning
        self.playing = bool(autoplay)
        self.clients: set[WebSocket] = set()
        self._new_sim()
        if self.auto:
            self.playing = self.planned()

    def planned(self) -> bool:
        """True when the scenario has drones (or swarms) and each already has somewhere to go."""
        drones = expand_swarms(self.sim.scenario)
        return bool(drones) and all(len(d.waypoints) > 1 for d in drones)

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
                poll = getattr(self.sim, "poll", None)
                if poll is not None and poll():
                    self.latest = self.sim.snapshot()
                    await self.broadcast()
                await asyncio.sleep(0.05)


def create_app(
    sim_factory: Callable[[], SimLike], speed: float = 5.0, autoplay: bool | None = True
) -> FastAPI:
    """``autoplay=None``: play at once only if every drone of the scenario has an itinerary;
    a scenario that still needs drones or itineraries starts paused, so they can be drawn."""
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
            if rt.auto and not rt.planned():
                rt.playing = False  # back to planning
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

    @app.post("/api/drones", status_code=201)
    async def add_drone(body: DroneBody) -> dict:
        world = rt.sim.scenario.world
        if not (0 <= body.x <= world.width_m and 0 <= body.y <= world.height_m):
            raise HTTPException(422, "the position is outside the map")
        used = {d.state.drone_id for d in rt.sim.snapshot().drones}
        drone_id = body.id or next(
            (n for n in DRONE_NAMES if n not in used), f"drone-{len(used) + 1}"
        )
        if drone_id in used:
            raise HTTPException(409, f"drone id already used: {drone_id}")
        config = DroneConfig(id=drone_id, waypoints=[(body.x, body.y)], speed_mps=body.speed_mps)
        try:
            rt.sim.add_drone(config)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return {"drone_id": drone_id}

    @app.delete("/api/drones/{drone_id}")
    async def remove_drone(drone_id: str) -> dict:
        try:
            rt.sim.remove_drone(drone_id)
        except KeyError:
            raise HTTPException(404, f"unknown drone: {drone_id}") from None
        await _refresh()
        return {"drone_id": drone_id}

    @app.post("/api/drones/{drone_id}/route")
    async def set_route(drone_id: str, body: RouteBody) -> dict:
        try:
            rt.sim.set_route(drone_id, list(body.waypoints))
        except KeyError:
            raise HTTPException(404, f"unknown drone: {drone_id}") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return {"drone_id": drone_id, "waypoints": [list(p) for p in body.waypoints]}

    @app.post("/api/incidents/{incident_id}/dismiss")
    async def dismiss_incident(incident_id: str, body: DismissBody | None = None) -> dict:
        resume = True if body is None else body.resume
        try:
            rt.sim.dismiss_incident(incident_id, resume=resume)
        except KeyError:
            raise HTTPException(404, f"unknown incident: {incident_id}") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        status = next(
            (i.status for i in rt.latest.incidents if i.incident_id == incident_id), "dismissed"
        )
        return {"incident_id": incident_id, "status": status}

    @app.post("/api/drones/{drone_id}/nav-mode")
    async def set_nav_mode(drone_id: str, body: NavModeBody) -> dict:
        try:
            rt.sim.set_nav_mode(drone_id, body.nav_mode)
        except KeyError:
            raise HTTPException(404, f"unknown drone: {drone_id}") from None
        await _refresh()
        return {"drone_id": drone_id, "nav_mode": body.nav_mode}

    @app.post("/api/mode")
    async def set_mode(body: ModeBody) -> dict:
        rt.sim.set_mode(body.mode)
        await _refresh()
        return {"mode": body.mode}

    @app.post("/api/swarms", status_code=201)
    async def add_swarm(body: SwarmBody) -> dict:
        world = rt.sim.scenario.world
        for pt in (body.origin, body.target):
            if not (0 <= pt[0] <= world.width_m and 0 <= pt[1] <= world.height_m):
                raise HTTPException(422, "swarm origin and target must be inside the map")
        snap_drones = rt.sim.snapshot().drones
        used_swarms = {d.state.swarm_id for d in snap_drones if d.state.swarm_id is not None}
        used_drones = {d.state.drone_id for d in snap_drones}
        idx = 1
        while f"swarm-{idx}" in used_swarms or any(
            f"s{idx}-{k}" in used_drones for k in range(1, body.count + 1)
        ):
            idx += 1
        swarm_id = body.id or f"swarm-{idx}"
        if swarm_id in used_swarms:
            raise HTTPException(409, f"swarm id already used: {swarm_id}")
        prefix = f"s{idx}" if body.id is None else swarm_id
        cfg = SwarmConfig(
            id=swarm_id,
            prefix=prefix,
            count=body.count,
            formation=body.formation,
            spacing_m=body.spacing_m,
            speed_mps=body.speed_mps,
            waypoints=[body.origin, body.target],
        )
        try:
            drone_ids = rt.sim.add_swarm(cfg)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return {"swarm_id": swarm_id, "drone_ids": drone_ids}

    @app.post("/api/swarms/{swarm_id}/command")
    async def swarm_command(swarm_id: str, body: SwarmCommandBody) -> dict:
        try:
            drone_ids = rt.sim.send_swarm_command(swarm_id, body.action, nav_mode=body.nav_mode)
        except KeyError:
            raise HTTPException(404, f"unknown swarm: {swarm_id}") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        await _refresh()
        return {"swarm_id": swarm_id, "action": body.action, "drone_ids": drone_ids}

    @app.post("/api/decisions/{decision_id}/execute")
    async def execute_decision(decision_id: str, body: ExecuteDecisionBody) -> dict:
        try:
            dec = rt.sim.execute_decision(decision_id, body.option_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return dec.model_dump(mode="json")

    @app.post("/api/decisions/{decision_id}/reanalyze")
    async def reanalyze_decision(decision_id: str) -> dict:
        try:
            dec = rt.sim.reanalyze_decision(decision_id)
        except KeyError:
            raise HTTPException(404, f"unknown decision: {decision_id}") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return dec.model_dump(mode="json")

    @app.post("/api/decisions/{decision_id}/dismiss")
    async def dismiss_decision(decision_id: str, body: DismissBody | None = None) -> dict:
        resume = True if body is None else body.resume
        try:
            dec = rt.sim.dismiss_decision(decision_id, resume=resume)
        except KeyError:
            raise HTTPException(404, f"unknown decision: {decision_id}") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await _refresh()
        return {"decision_id": decision_id, "status": dec.status}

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
