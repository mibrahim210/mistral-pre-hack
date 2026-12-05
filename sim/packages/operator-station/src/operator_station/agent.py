"""The incident agent: explains why the operator stopped a drone and asks for a new itinerary.

Two implementations behind :class:`IncidentAgent`:

- :class:`MistralAgent` asks Mistral (chat completions, JSON mode) over plain HTTP. Slow, so the
  station runs it off the tick loop (``synchronous = False``).
- :class:`StubAgent` computes a deterministic answer locally from the anomalies, the itinerary
  and the telemetry summary. Used without an API key, in tests, and as the fallback when the
  Mistral call fails.

Every position handed to the agent is what the drone reported, never the truth.
"""

from __future__ import annotations

import json
import math
import os
import statistics
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError
from sim_core import Anomaly, OperatorConfig, Telemetry

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
DEFAULT_MODEL = "mistral-large-latest"
MIN_AVOID_RADIUS_M = 250.0
TREND_POINTS = 12  # samples of the telemetry trend given to the agent


class IncidentContext(BaseModel):
    """What the agent may know about one incident."""

    drone_id: str
    ts: float
    route: list[tuple[float, float]] = Field(default_factory=list)
    target_index: int | None = None
    hold_x: float
    hold_y: float
    anomalies: list[Anomaly] = Field(default_factory=list)
    telemetry: dict[str, Any] = Field(default_factory=dict)  # see summarize_telemetry


class AgentAnswer(BaseModel):
    summary: str = ""
    explanation: str = ""
    request: str = ""
    avoid_x: float | None = None
    avoid_y: float | None = None
    avoid_radius_m: float | None = None


class IncidentAgent(Protocol):
    name: str  # recorded in Incident.agent, e.g. "stub" or "mistral:<model>"
    synchronous: bool  # True: cheap, called in the tick loop; False: run on a worker thread

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        """Raise on failure; the station then falls back to the stub."""
        ...


class AgentError(RuntimeError):
    pass


# ---- telemetry summary ------------------------------------------------------
def _mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 2) if values else None


def summarize_telemetry(rows: list[Telemetry]) -> dict[str, Any]:
    """A compact picture of one drone's recent telemetry (oldest first) for the agent.

    ``baseline`` is the first third of the window, ``recent`` the last 10 rows, ``trend`` a few
    evenly spaced samples, and ``degradation_start`` the reported position where the current
    run of abnormal readings began (None if nothing looks abnormal).
    """
    if not rows:
        return {"rows": 0}

    def stats(part: list[Telemetry]) -> dict[str, Any]:
        cn0 = [r.avg_cn0 for r in part if r.avg_cn0 is not None]
        std = [r.cn0_std for r in part if r.cn0_std is not None]
        return {
            "avg_cn0": _mean(cn0),
            "cn0_std": _mean(std),
            "sat_count": _mean([float(r.sat_count) for r in part]),
            "fix_rate": round(sum(r.fix_valid for r in part) / len(part), 2),
        }

    base_rows = rows[: max(1, len(rows) // 3)]
    base = stats(base_rows)

    def abnormal(r: Telemetry) -> bool:
        if not r.fix_valid or r.sat_count == 0 or r.avg_cn0 is None:
            return True
        if base["avg_cn0"] is not None and abs(r.avg_cn0 - base["avg_cn0"]) > 3.0:
            return True
        if base["sat_count"] is not None and r.sat_count < base["sat_count"] - 3:
            return True
        b_std = base["cn0_std"]
        return b_std is not None and r.cn0_std is not None and r.cn0_std < 0.5 * b_std

    start = None
    normal_run = 0
    for i in range(len(rows) - 1, -1, -1):  # walk back through the current abnormal stretch
        if abnormal(rows[i]):
            start, normal_run = i, 0
        else:
            normal_run += 1
            if normal_run > 3:
                break
    step = max(1, len(rows) // TREND_POINTS)
    trend = [
        {
            "ts": r.ts,
            "x": round(r.x),
            "y": round(r.y),
            "avg_cn0": None if r.avg_cn0 is None else round(r.avg_cn0, 1),
            "sat_count": r.sat_count,
            "fix": r.fix_valid,
        }
        for r in rows[::step][-TREND_POINTS:]
    ]
    out: dict[str, Any] = {
        "rows": len(rows),
        "window": [rows[0].ts, rows[-1].ts],
        "baseline": base,
        "recent": stats(rows[-10:]),
        "trend": trend,
        "degradation_start": None,
    }
    if start is not None:
        r = rows[start]
        out["degradation_start"] = {"ts": r.ts, "x": round(r.x, 1), "y": round(r.y, 1)}
    return out


# ---- stub ---------------------------------------------------------------------
def _kind_words(anomalies: list[Anomaly]) -> tuple[str, str]:
    kinds = {a.kind for a in anomalies}
    if "spoofing_suspected" in kinds:
        return "spoofing", "the satellite signals look faked, so reported positions are suspect"
    if "signal_loss" in kinds:
        return "jamming", "the receiver lost every satellite"
    if "jamming_suspected" in kinds:
        return "jamming", "signal strength fell well below the forecast and satellites dropped"
    return "interference", "the signal left its forecast band"


class StubAgent:
    """Deterministic, local answer. Rough by design: it is clearly labelled as a stub."""

    name = "stub"
    synchronous = True

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        what, why = _kind_words(ctx.anomalies)
        hx, hy = ctx.hold_x, ctx.hold_y
        where = f"held at reported ({hx:.0f}, {hy:.0f})"
        if ctx.target_index is not None and 0 <= ctx.target_index < len(ctx.route):
            tx, ty = ctx.route[ctx.target_index]
            leg = (
                f"on the leg to waypoint {ctx.target_index} ({tx:.0f}, {ty:.0f})"
                if ctx.target_index > 0
                else f"heading to waypoint 0 ({tx:.0f}, {ty:.0f})"
            )
            where = f"{leg}, {where}"
        start = ctx.telemetry.get("degradation_start") if ctx.telemetry else None

        # Signal falls off with distance from the source, so the source is about as far ahead
        # of the hold point as the degradation started behind it.
        if start is not None:
            sx, sy = float(start["x"]), float(start["y"])
            d = math.hypot(hx - sx, hy - sy)
        else:
            sx, sy, d = hx, hy, 0.0
        if d > 1.0:
            ux, uy = (hx - sx) / d, (hy - sy) / d
        elif ctx.target_index is not None and 0 <= ctx.target_index < len(ctx.route):
            tx, ty = ctx.route[ctx.target_index]
            n = math.hypot(tx - hx, ty - hy)
            ux, uy = ((tx - hx) / n, (ty - hy) / n) if n > 1.0 else (0.0, 0.0)
        else:
            ux, uy = 0.0, 0.0
        # With every satellite gone the drone is already deep inside, so the source is closer.
        lost = any(a.kind == "signal_loss" for a in ctx.anomalies)
        ahead = d / 2 if lost else d
        if what == "spoofing":
            ax, ay, radius = hx, hy, max(2 * d, 2 * MIN_AVOID_RADIUS_M)
        else:
            ax, ay = hx + ux * ahead, hy + uy * ahead
            radius = max(d, MIN_AVOID_RADIUS_M)
        began = (
            f" Degradation began near reported ({sx:.0f}, {sy:.0f}) at t={start['ts']:.0f}s."
            if start is not None
            else ""
        )
        names = ", ".join(sorted({a.kind for a in ctx.anomalies})) or "anomaly"
        return AgentAnswer(
            summary=f"{ctx.drone_id} stopped: suspected {what} ({names})",
            explanation=(
                f"[stub] {ctx.drone_id} was stopped {where} because {why}.{began} "
                f"The source is probably within about {radius:.0f} m of ({ax:.0f}, {ay:.0f})."
            ),
            request=(
                f"Please send {ctx.drone_id} a new itinerary that stays clear of the circle of "
                f"{radius:.0f} m around ({ax:.0f}, {ay:.0f}), starting from its hold position."
            ),
            avoid_x=round(ax, 1),
            avoid_y=round(ay, 1),
            avoid_radius_m=round(radius, 1),
        )


# ---- Mistral ------------------------------------------------------------------
SYSTEM = """You are the incident analyst of a drone fleet operator. A drone flying a mission
on a flat 2D map (x east, y north, metres) was stopped (HOLD) because its GNSS telemetry left the
band a forecasting model predicted: jamming (signal strength and satellite count drop, fix lost)
or spoofing (signal unusually strong and uniform across satellites, reported position walks away).
All positions are what the drone REPORTED: without a fix they are dead reckoning, under spoofing
they may be wrong. Signal degrades with distance to a jammer, so its source usually lies ahead of
the hold point roughly as far as degradation started behind it.

Use only the evidence. Answer with ONE JSON object and nothing else:
{"summary": "one line, <= 12 words",
 "explanation": "2-4 sentences: what the problem is and where on the itinerary (which leg or
waypoint), citing key values",
 "request": "1-2 sentences asking the operator for a new itinerary, saying what to avoid",
 "avoid_x": number or null, "avoid_y": number or null, "avoid_radius_m": number or null}
Give the avoid zone (centre and radius in metres) only if the evidence supports an estimate;
otherwise null for all three."""


def _text_of(content: Any) -> str:
    """Answer text only, whether the API returns a string or a list of content chunks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            c.get("text", "")
            for c in content
            if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str)
        )
    return ""


class MistralAgent:
    """Mistral chat completions over HTTP, JSON mode. Pass ``client`` to stub the transport."""

    synchronous = False

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        timeout_s: float = 60.0,
        url: str = MISTRAL_URL,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.name = f"mistral:{model}"
        self._key = api_key
        self._url = url
        self._timeout = timeout_s
        self._client = client

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        evidence = ctx.model_dump(mode="json")
        body = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Evidence: " + json.dumps(evidence)},
            ],
        }
        headers = {"Authorization": f"Bearer {self._key}", "Accept": "application/json"}
        try:
            if self._client is not None:
                resp = self._client.post(self._url, json=body, headers=headers,
                                         timeout=self._timeout)  # fmt: skip
            else:
                resp = httpx.post(self._url, json=body, headers=headers, timeout=self._timeout)
        except httpx.TimeoutException:
            raise AgentError(f"timed out after {self._timeout:.0f}s") from None
        except httpx.HTTPError as exc:
            raise AgentError(f"request failed: {exc}") from None
        if resp.status_code != 200:
            raise AgentError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            text = _text_of(resp.json()["choices"][0]["message"]["content"])
            answer = AgentAnswer.model_validate(json.loads(text))
        except (ValueError, KeyError, IndexError, TypeError, ValidationError) as exc:
            raise AgentError(f"malformed answer: {str(exc)[:200]}") from None
        return _clean(answer)


def _clean(answer: AgentAnswer) -> AgentAnswer:
    """A zone needs all three numbers and a positive radius; otherwise there is none."""
    zone = (answer.avoid_x, answer.avoid_y, answer.avoid_radius_m)
    if any(v is None or not math.isfinite(v) for v in zone) or (answer.avoid_radius_m or 0) <= 0:
        return answer.model_copy(update={"avoid_x": None, "avoid_y": None, "avoid_radius_m": None})
    return answer


def make_agent(config: OperatorConfig) -> IncidentAgent | None:
    """The agent ``config.agent`` asks for; None for ``"off"``.

    ``auto`` and ``mistral`` read ``MISTRAL_API_KEY`` (and ``MISTRAL_MODEL`` when
    ``agent_model`` is not set) from the environment or ``sim/.env``. ``mistral`` without a key
    raises.
    """
    if config.agent == "off":
        return None
    if config.agent == "stub":
        return StubAgent()
    from telemetry_store import load_env

    load_env()
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if not key:
        if config.agent == "mistral":
            raise RuntimeError("agent = 'mistral' needs MISTRAL_API_KEY (in sim/.env or the env)")
        return StubAgent()
    model = config.agent_model or os.environ.get("MISTRAL_MODEL", "").strip() or DEFAULT_MODEL
    return MistralAgent(key, model=model, timeout_s=config.agent_timeout_s)
