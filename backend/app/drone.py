"""Drone client. 'fake' simulates acknowledgements for UI work; 'bridge' calls drone-bridge on the host.

drone-bridge HTTP contract (implemented in drone-bridge/, Windows host, Mode A):
  POST /mode               {"mode": "ALT_HOLD"|"LAND", "proposal_id": str}
     -> {"sent": bool, "ack_result": int|null, "ack_ms": float|null,
         "observed_mode": str|null, "observed_ms": float|null, "error": str|null}
  POST /disturbance/start  {"run_id": str, "scenario_id": str}   (fixed GPS-glitch ramp)
  POST /disturbance/stop   {}
  GET  /state              -> {"mode", "armed", "true_ned", "reported_ned", "separation_m"}
"""
import asyncio
import random

import httpx

from .config import get_settings


class DroneError(Exception):
    """Raised when the request may not have reached the autopilot (before sending)."""


async def set_mode(mode: str, proposal_id: str) -> dict:
    s = get_settings()
    if s.drone_mode == "fake":
        await asyncio.sleep(0.05)
        ack = round(random.uniform(10, 60), 1)
        await asyncio.sleep(0.02)
        return {"sent": True, "ack_result": 0, "ack_ms": ack, "observed_mode": mode,
                "observed_ms": ack + 1.0, "error": None, "simulated": True}
    try:
        async with httpx.AsyncClient(timeout=s.drone_timeout_s) as c:
            r = await c.post(f"{s.drone_bridge_url}/mode", json={"mode": mode, "proposal_id": proposal_id},
                             headers={"X-Bridge-Token": s.bridge_token})
            if r.status_code >= 400:
                error = f"bridge HTTP {r.status_code}"
                if r.status_code in (400, 401, 503):
                    raise DroneError(error)  # bridge guarantees these precede dispatch
                return {"sent": False, "ack_result": None, "ack_ms": None, "observed_mode": None,
                        "observed_ms": None, "error": error}
            return r.json()
    except httpx.ConnectError as exc:          # never reached the bridge: nothing was sent
        raise DroneError(str(exc)) from exc
    except httpx.TimeoutException:              # may have been sent: outcome unknown
        return {"sent": True, "ack_result": None, "ack_ms": None, "observed_mode": None,
                "observed_ms": None, "error": "timeout"}


async def disturbance(start: bool, run_id: str = "", scenario_id: str = "") -> dict:
    s = get_settings()
    if s.drone_mode == "fake":
        return {"ok": True, "simulated": True}
    path = "/disturbance/start" if start else "/disturbance/stop"
    try:
        async with httpx.AsyncClient(timeout=s.drone_timeout_s) as c:
            r = await c.post(f"{s.drone_bridge_url}{path}",
                             headers={"X-Bridge-Token": s.bridge_token},
                             json={"run_id": run_id, "scenario_id": scenario_id})
            return r.json()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def state() -> dict:
    s = get_settings()
    if s.drone_mode == "fake":
        return {"mode": "LOITER", "armed": True, "separation_m": 0.0, "simulated": True}
    try:
        async with httpx.AsyncClient(timeout=2.0) as c:
            return (await c.get(f"{s.drone_bridge_url}/state",
                                headers={"X-Bridge-Token": s.bridge_token})).json()
    except Exception as exc:
        return {"error": str(exc)}
