"""The incident agent: explains why the operator stopped a drone and decides what it should do
next: fly a new trajectory to its destination ("reroute"), fly back to the closest safe zone
("return_to_safe_zone") or stay stopped ("hold"). The operator accepts or overrides the proposal.

Two implementations behind :class:`IncidentAgent`:

- :class:`MistralAgent` asks Mistral (chat completions, JSON mode) over plain HTTP. Slow, so the
  station runs it off the tick loop (``synchronous = False``).
- :class:`StubAgent` computes a deterministic answer locally from the anomalies, the itinerary
  and the telemetry summary. Used without an API key, in tests, and as the fallback when the
  Mistral call fails.

Every position handed to the agent is what the drone reported, never the truth. A route the
model proposes is never trusted as is: :func:`settle_answer` checks it against the map and the
station's own avoid zone estimate (the model is told that zone, it does not estimate one) and
replaces it with the planner's when it does not hold up.
"""

from __future__ import annotations

import json
import math
import os
import statistics
from typing import Any, Protocol

import httpx
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, Field, ValidationError
from sim_core import AgentAction, Anomaly, OperatorConfig, SafeZoneInfo, Telemetry, Threat

from .planner import (
    Circle,
    Point,
    path_length,
    plan_detour,
    plan_return,
    route_is_clear,
)
from .tracing import (
    AGENT_NAME,
    agent_attributes,
    chat_attributes,
    record_chat_response,
    setup_tracing,
    tracer,
)

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
# Answers in seconds while the drone holds; reasoning models (mistral-large) take over a minute.
DEFAULT_MODEL = "mistral-medium-latest"
MIN_AVOID_RADIUS_M = 250.0
TREND_POINTS = 12  # samples of the telemetry trend given to the agent
MAX_WAYPOINTS = 12  # a proposed route longer than this is not a route an operator can review
ARRIVAL_TOLERANCE_M = 5.0  # a reroute must end this close to the mission's destination
# From a hold point at the zone's centre, a route may not start off this close to the direction
# the drone was flying: that is on into the interference, not out of it.
HEAD_ON_MAX_ANGLE_DEG = 60.0
# A proposed route longer than this many times the planner's route to the same place wanders:
# around the zone and back, or out and into the interference again.
LONG_ROUTE_FACTOR = 1.5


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
    threat: Threat = "interference"  # what the drone is caught in; see threat_of
    world_width_m: float | None = None  # map bounds a proposed route must stay within
    world_height_m: float | None = None
    # where the drone may be sent back to; includes its launch position
    safe_zones: list[SafeZoneInfo] = Field(default_factory=list)


class AgentAnswer(BaseModel):
    summary: str = ""
    explanation: str = ""
    request: str = ""
    avoid_x: float | None = None
    avoid_y: float | None = None
    avoid_radius_m: float | None = None
    action: AgentAction = "hold"  # see sim_core.AgentAction
    # "reroute" / "return_to_safe_zone": the trajectory from the hold position (not repeated)
    waypoints: list[tuple[float, float]] | None = None
    safe_zone_id: str | None = None  # "return_to_safe_zone": the zone the route ends in


class IncidentAgent(Protocol):
    name: str  # recorded in Incident.agent, e.g. "stub" or "mistral:<model>"
    synchronous: bool  # True: cheap, called in the tick loop; False: run on a worker thread

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        """Raise on failure; the station then falls back to the stub."""
        ...


class AgentError(RuntimeError):
    """``kind``: a short, low-cardinality cause, recorded as ``error.type`` on the trace."""

    def __init__(self, message: str, kind: str = "_OTHER") -> None:
        super().__init__(message)
        self.kind = kind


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


def threat_of(anomalies: list[Anomaly]) -> Threat:
    """What the anomalies say the drone is caught in."""
    kinds = {a.kind for a in anomalies}
    if "spoofing_suspected" in kinds:
        return "spoofing"
    if kinds & {"signal_loss", "jamming_suspected"}:
        return "jamming"
    return "interference"


# ---- shared: briefing, zone estimate, decision --------------------------------------
_THREAT_WORDS: dict[str, str] = {
    "jamming": "jamming",
    "spoofing": "spoofing",
    "interference": "GNSS interference of an unclear kind",
}
_ACTION_WORDS: dict[str, str] = {
    "reroute": "a new trajectory to the destination",
    "return_to_safe_zone": "a return to a safe zone",
    "hold": "holding position",
}


def _pt(p: Point) -> str:
    return f"({round(p[0])}, {round(p[1])})"  # round(): no "-0"


def _path(points: list[Point]) -> str:
    return " -> ".join(_pt(p) for p in points)


def _remaining(ctx: IncidentContext) -> list[Point]:
    """The mission waypoints still to fly, the destination last; empty when unknown."""
    if ctx.target_index is None or not 0 <= ctx.target_index < len(ctx.route):
        return []
    return list(ctx.route[ctx.target_index :])


def incident_message(ctx: IncidentContext, zone: Circle | None = None) -> str:
    """The user message for the model: a plain-language briefing, then the evidence as JSON.

    ``zone`` is the station's estimate (:func:`_estimate_zone`), computed when not given.
    """
    hold = (ctx.hold_x, ctx.hold_y)
    if zone is None:
        zone = _estimate_zone(ctx)
    parts = [
        f"Drone {ctx.drone_id} is caught in {_THREAT_WORDS[ctx.threat]}.",
        f"It is holding at reported position {_pt(hold)} at t={ctx.ts:.0f} s.",
    ]
    if ctx.route:
        old = " -> ".join(f"wp{i} {_pt(p)}" for i, p in enumerate(ctx.route))
        if _remaining(ctx):
            last = len(ctx.route) - 1
            heading = (
                f"it was heading to waypoint {ctx.target_index}; its destination is the last "
                f"waypoint, wp{last} {_pt(ctx.route[last])}"
            )
        else:
            heading = "it had no waypoint left to fly to"
        parts.append(f"Its old trajectory was: {old}; {heading}.")
    else:
        parts.append("Its old trajectory is unknown.")
    if ctx.safe_zones:
        zones = ", ".join(f"{z.zone_id} {_pt((z.x, z.y))}" for z in ctx.safe_zones)
        parts.append(f"Safe zones: {zones}.")
    else:
        parts.append("No safe zone is known.")
    if ctx.world_width_m is not None and ctx.world_height_m is not None:
        parts.append(f"Map: x 0..{ctx.world_width_m:.0f}, y 0..{ctx.world_height_m:.0f}.")
    else:
        parts.append("Map bounds are unknown.")
    parts.append(_zone_words(ctx, zone))
    parts.append(_options_words(ctx, zone))
    evidence = {
        "anomalies": [a.model_dump(mode="json") for a in ctx.anomalies],
        "telemetry": ctx.telemetry,
    }
    return " ".join(parts) + "\n\nEvidence: " + json.dumps(evidence)


def _kind_words(anomalies: list[Anomaly]) -> tuple[str, str]:
    kinds = {a.kind for a in anomalies}
    if "spoofing_suspected" in kinds:
        return "spoofing", "the satellite signals look faked, so reported positions are suspect"
    if "signal_loss" in kinds:
        return "jamming", "the receiver lost every satellite"
    if "jamming_suspected" in kinds:
        return "jamming", "signal strength fell well below the forecast and satellites dropped"
    return "interference", "the signal left its forecast band"


def _forward(ctx: IncidentContext) -> Point | None:
    """The unit direction the drone was flying when stopped: from where degradation began to
    the hold point, else towards its target waypoint; None when neither is known."""
    hx, hy = ctx.hold_x, ctx.hold_y
    start = ctx.telemetry.get("degradation_start") if ctx.telemetry else None
    if start is not None:
        sx, sy = float(start["x"]), float(start["y"])
        d = math.hypot(hx - sx, hy - sy)
        if d > 1.0:
            return (hx - sx) / d, (hy - sy) / d
    if ctx.target_index is not None and 0 <= ctx.target_index < len(ctx.route):
        tx, ty = ctx.route[ctx.target_index]
        n = math.hypot(tx - hx, ty - hy)
        if n > 1.0:
            return (tx - hx) / n, (ty - hy) / n
    return None


def _estimate_zone(ctx: IncidentContext) -> Circle:
    """The station's avoid zone, from where degradation began and where the drone was stopped.

    This is the zone every route is planned and checked against and the one drawn on the map,
    whichever agent answers.
    """
    what, _ = _kind_words(ctx.anomalies)
    hx, hy = ctx.hold_x, ctx.hold_y
    start = ctx.telemetry.get("degradation_start") if ctx.telemetry else None
    d = math.hypot(hx - float(start["x"]), hy - float(start["y"])) if start is not None else 0.0
    if what == "spoofing":
        # Spoofed positions cannot locate the source: a wide circle on the hold point.
        return hx, hy, max(2 * d, 2 * MIN_AVOID_RADIUS_M)
    radius = max(d, MIN_AVOID_RADIUS_M)
    forward = _forward(ctx)
    if forward is None:
        return hx, hy, radius
    # Signal falls off with distance from the source, so the source is about as far ahead
    # of the hold point as the degradation started behind it. With every satellite gone the
    # drone is already deep inside, so the source is closer.
    lost = any(a.kind == "signal_loss" for a in ctx.anomalies)
    ahead = d / 2 if lost else d
    # Never centred on the hold point itself: from the centre any direction leaves the
    # circle, straight on through the source included.
    ahead = max(ahead, radius / 2)
    return hx + forward[0] * ahead, hy + forward[1] * ahead, radius


def _zone_words(ctx: IncidentContext, zone: Circle) -> str:
    """The briefing's sentences on the station's zone estimate."""
    centre, radius = (zone[0], zone[1]), zone[2]
    hold = (ctx.hold_x, ctx.hold_y)
    where = math.dist(hold, centre)
    head = (
        f"The station estimates the interference zone as a circle of radius {radius:.0f} m "
        f"centred on {_pt(centre)}"
    )
    start = ctx.telemetry.get("degradation_start") if ctx.telemetry else None
    if where <= 1.0:
        why = (
            "under spoofing the reported positions cannot locate the source"
            if threat_of(ctx.anomalies) == "spoofing"
            else "the direction of the source is unknown"
        )
        text = f"{head}, on the hold position itself: {why}."
    else:
        began = (
            "from where degradation began and where the drone was stopped"
            if start is not None
            else "ahead of where the drone was stopped (where degradation began is unknown)"
        )
        side = "inside" if where < radius - 1.0 else "on the edge of"
        text = f"{head}, {began}. The hold position is {where:.0f} m from the centre, {side} it."
    text += " Plan every route around this circle."

    return text


def _options_words(ctx: IncidentContext, zone: Circle) -> str:
    """The briefing's sentence on the clear routes the station's planner finds for each option,
    shortest return first. Fast models are poor at geometry; this way their route is the
    planner's or one they adapted knowingly."""
    hold = (ctx.hold_x, ctx.hold_y)
    bounds = {"width": ctx.world_width_m, "height": ctx.world_height_m}
    found: list[str] = []
    missing: list[str] = []
    if threat_of(ctx.anomalies) != "spoofing" and _remaining(ctx):
        route = plan_detour(hold, _remaining(ctx), zone, **bounds)
        if route and not _heads_on(ctx, zone, route):
            found.append(
                f"reroute to the destination via {_path(route)} ({path_length(hold, route):.0f} m)"
            )
        else:
            missing.append("the destination")
    returns = []
    for safe in ctx.safe_zones:
        got = plan_return(hold, [safe], zone, **bounds)
        if got is None or _heads_on(ctx, zone, got[1]):
            missing.append(safe.zone_id)
        else:
            returns.append((path_length(hold, got[1]), safe.zone_id, got[1]))
    for length, zone_id, route in sorted(returns, key=lambda r: r[0]):
        found.append(f"return to {zone_id} via {_path(route)} ({length:.0f} m)")
    text = (
        "Clear routes the station's planner found from the hold position, 50 m outside the "
        "circle: " + "; ".join(found) + "."
        if found
        else "The station's planner found no clear route."
    )
    if missing:
        text += f" No clear route reaches {', '.join(missing)}."
    return text


def _heads_on(ctx: IncidentContext, zone: Circle, route: list[Point]) -> bool:
    """Whether a route from a hold point at the zone's centre starts off within
    ``HEAD_ON_MAX_ANGLE_DEG`` of the direction the drone was flying: further into the
    interference. (From the centre the planner lets a route leave in any direction.)"""
    hold = (ctx.hold_x, ctx.hold_y)
    forward = _forward(ctx)
    if forward is None or not route or math.dist(hold, (zone[0], zone[1])) > 1.0:
        return False
    leg = math.dist(hold, route[0])
    if leg <= 0.0:
        return False
    dot = (route[0][0] - hold[0]) * forward[0] + (route[0][1] - hold[1]) * forward[1]
    return dot > math.cos(math.radians(HEAD_ON_MAX_ANGLE_DEG)) * leg


def _decide(
    ctx: IncidentContext, zone: Circle, order: tuple[AgentAction, ...]
) -> tuple[AgentAction, list[Point] | None, str | None]:
    """The first action in ``order`` the planner has a route for, else "hold"."""
    hold = (ctx.hold_x, ctx.hold_y)
    bounds = {"width": ctx.world_width_m, "height": ctx.world_height_m}
    for action in order:
        if action == "reroute":
            route = plan_detour(hold, _remaining(ctx), zone, **bounds)
            if route and not _heads_on(ctx, zone, route):
                return "reroute", route, None
        elif action == "return_to_safe_zone":
            best: tuple[SafeZoneInfo, list[Point]] | None = None
            for safe in ctx.safe_zones:  # the closest one not reached by heading on
                found = plan_return(hold, [safe], zone, **bounds)
                if found is None or _heads_on(ctx, zone, found[1]):
                    continue
                if best is None or path_length(hold, found[1]) < path_length(hold, best[1]):
                    best = found
            if best is not None:
                return "return_to_safe_zone", best[1], best[0].zone_id
    return "hold", None, None


def _proposal(
    ctx: IncidentContext, action: AgentAction, route: list[Point] | None, zone_id: str | None
) -> str:
    """One sentence saying what is proposed, for ``AgentAnswer.request``."""
    if action == "reroute" and route:
        return (
            f"I propose rerouting {ctx.drone_id} to its destination {_pt(route[-1])} around "
            f"the zone, via {_path(route)}."
        )
    if action == "return_to_safe_zone" and route:
        return (
            f"I propose sending {ctx.drone_id} back to safe zone {zone_id} at "
            f"{_pt(route[-1])}, via {_path(route)}."
        )
    return (
        f"I propose keeping {ctx.drone_id} on hold: no route to its destination or to a safe "
        f"zone stays clear of the zone."
    )


# ---- stub ---------------------------------------------------------------------
class StubAgent:
    """Deterministic, local answer. Rough by design: it is clearly labelled as a stub.

    Spoofing: return to the closest safe zone (a drone that cannot trust its position should
    not continue its mission). Jamming or unclear interference: a detour to the destination
    when one clears the zone, else return to the closest safe zone. Nothing viable: hold.
    """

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
        began = (
            f" Degradation began near reported ({float(start['x']):.0f}, {float(start['y']):.0f})"
            f" at t={start['ts']:.0f}s."
            if start is not None
            else ""
        )
        ax, ay, radius = zone = _estimate_zone(ctx)
        order: tuple[AgentAction, ...] = (
            ("return_to_safe_zone",) if what == "spoofing" else ("reroute", "return_to_safe_zone")
        )
        action, route, zone_id = _decide(ctx, zone, order)
        if action == "reroute":
            reason = "The detour stays clear of the estimated zone."
        elif action == "return_to_safe_zone" and what == "spoofing":
            reason = "Under spoofing its reported positions cannot be trusted for the mission."
        elif action == "return_to_safe_zone":
            reason = "No detour to its destination clears the estimated zone."
        elif what == "spoofing":
            reason = "Under spoofing the mission should not continue on reported positions."
        else:
            reason = ""
        names = ", ".join(sorted({a.kind for a in ctx.anomalies})) or "anomaly"
        request = f"{_proposal(ctx, action, route, zone_id)} {reason}".strip()
        return AgentAnswer(
            summary=(
                f"{ctx.drone_id} stopped: suspected {what} ({names}); "
                f"proposing {_ACTION_WORDS[action]}"
            ),
            explanation=(
                f"[stub] {ctx.drone_id} was stopped {where} because {why}.{began} "
                f"The source is probably within about {radius:.0f} m of ({ax:.0f}, {ay:.0f})."
            ),
            request=f"{request} Accept this or send another route.",
            avoid_x=round(ax, 1),
            avoid_y=round(ay, 1),
            avoid_radius_m=round(radius, 1),
            action=action,
            waypoints=route,
            safe_zone_id=zone_id,
        )


# ---- Mistral ------------------------------------------------------------------
SYSTEM = """You are the incident officer of a drone fleet operator. A drone flying a mission on
a flat 2D map (x east, y north, metres) was stopped (HOLD) because its GNSS telemetry left the
band a forecasting model predicted. You explain what happened and decide what the drone does
next. The operator accepts or overrides your proposal, so it has to be concrete enough to fly.

Reading the evidence
- Jamming: signal strength (avg_cn0) and satellite count drop, then the fix is lost. Signal
  degrades with distance to a jammer, so its source usually lies ahead of the hold point, roughly
  as far as degradation started behind it.
- Spoofing: the signal is unusually strong and uniform across satellites (cn0_std collapses)
  while the reported position walks away from the real one.
- Every position is what the drone REPORTED. Without a fix it is dead reckoning; under spoofing
  it may be wrong by hundreds of metres.

The zone to avoid
- The briefing gives the station's estimate of the interference zone: a circle, centre and
  radius in metres. Plan around exactly that circle; do not estimate your own. The station
  checks your route against it and draws it on the operator's map.
- The hold position is normally inside the circle or on its edge, because the drone was only
  stopped after degradation had begun. Under jamming the centre lies ahead of the drone on its
  old trajectory, where the source most likely is, so flying straight on to the destination
  crosses the circle. Under spoofing the circle is centred on the hold position, because spoofed
  positions cannot locate the source.

The goal
- The mission's goal is its destination: the last waypoint of the old trajectory. Your first
  duty is to get the drone there. Always look for a way to the destination before anything
  else, and give it up only when no clear route reaches it. A longer detour that arrives is
  better than a short way back: a return or a hold abandons the mission.

Choose ONE action, in this order of preference
- "reroute": a new trajectory that ends exactly on the mission's destination. Choose it
  whenever a clear route to the destination exists, whether the briefing lists one or you can
  find one yourself around the circle and inside the map: the mission goes on and navigation
  recovers once the drone is out of the zone. The intermediate waypoints of the old trajectory
  do not matter, only the destination does: skip any that lie inside the zone or that the
  detour does not need. Only when the destination itself is inside the circle is there no
  detour. The one exception is spoofing: the station turns a reroute under spoofing into a
  return, so do not propose one.
- "return_to_safe_zone": a trajectory to the centre of one of the listed safe zones, normally
  the one with the shortest clear path; name it in "safe_zone_id". Only when the destination
  cannot be reached: no route to it clears the zone, or under spoofing, where a drone that
  cannot trust its own position should not carry on with a mission, so bring it back the way it
  came or off to the side, never on in the direction it was flying. Say in "request" why the
  destination was given up. A safe zone inside the circle is not safe.
- "hold": stay stopped. The last resort, only when neither the destination nor a safe zone can
  be reached without crossing the zone, or the evidence is too weak to act on.

Waypoints
- A list of [x, y] flown in order from the hold position. Do not repeat the hold position. Use
  as few points as the geometry needs, at most 8. For "hold" give null.
- When the drone starts inside the circle, the first leg leaves it by the short way out: away
  from the centre (within about 70 degrees of straight away from it), never through or across it.
  Going sideways from a hold point beside the centre is NOT a way out. From the centre itself
  (spoofing), leave the way it came or to the side.
- From there on every leg stays outside the circle with about 50 m to spare. Check whole legs,
  not just their end points: a straight leg between two points outside the circle can still cut
  through it. A point that is outside the circle in only one coordinate is not necessarily clear.
- The briefing lists the clear routes the station's planner found for each option, with their
  lengths. Use the one for the action you choose as it is, unless the evidence gives you a
  reason to change it; then keep to the rules above. Do not invent a different route only to
  differ: going all the way round the circle when the target is in clear sight is wrong.
- Keep the route short: one much longer than the shortest clear route is replaced.
- Every point lies inside the map bounds given in the briefing; the drone cannot leave the map.
  When the border blocks one side of the circle, go around the other side.
- The station checks your route geometrically and flies its own planner's route instead when
  yours fails, so a careful route is the one that gets flown.

Use only the evidence. Think it through in the explanation first, then decide. Answer with ONE
JSON object and nothing else:
{"summary": "one line, <= 12 words",
 "explanation": "2-4 sentences: what the problem is and where on the itinerary (which leg or
waypoint), citing key values",
 "request": "1-2 sentences: what you propose and why, for the operator to accept or override",
 "action": "reroute" | "return_to_safe_zone" | "hold",
 "waypoints": [[x, y], ...] or null,
 "safe_zone_id": "id of a listed safe zone" or null}"""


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


def _waypoints_of(raw: Any) -> list[Point] | None:
    """The model's waypoints as finite points, or None when they cannot be read as such. An
    unreadable route is repaired by the planner rather than failing the whole answer."""
    if not isinstance(raw, list):
        return None
    points: list[Point] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            return None
        try:
            x, y = float(item[0]), float(item[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        points.append((x, y))
    return points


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
        reasoning_effort: str | None = None,
    ) -> None:
        self.model = model
        # None: the field is not sent and the model uses its own default (high on Mistral Large 4).
        self.reasoning_effort = reasoning_effort
        self.name = f"mistral:{model}"
        self._key = api_key
        self._url = url
        self._timeout = timeout_s
        self._client = client

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        attributes = {
            **agent_attributes(self.model),
            "incident.drone_id": ctx.drone_id,
            "incident.sim_ts": ctx.ts,
            "incident.threat": ctx.threat,
            "incident.anomaly_count": len(ctx.anomalies),
        }
        with tracer.start_as_current_span(f"invoke_agent {AGENT_NAME}",
                                          attributes=attributes) as span:  # fmt: skip
            try:
                proposed, zone = self._ask(ctx)
            except AgentError as exc:
                span.set_attribute("error.type", exc.kind)
                raise
            answer = settle_answer(proposed, ctx, zone)
            # What the model asked for, what the station kept, and whether its route survived.
            span.set_attribute("incident.proposed_action", proposed.action)
            span.set_attribute("incident.action", answer.action)
            span.set_attribute("incident.route_replaced", _route_replaced(proposed, answer, ctx))
            return answer

    def _ask(self, ctx: IncidentContext) -> tuple[AgentAnswer, Circle]:
        """The model's own answer, before the station checks it, and the zone it was told."""
        zone = _estimate_zone(ctx)
        body = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": incident_message(ctx, zone)},
            ],
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        payload = self._chat(body)
        try:
            text = _text_of(payload["choices"][0]["message"]["content"])
            raw = json.loads(text)
            if not isinstance(raw, dict):
                raise TypeError("the answer is not a JSON object")
            raw = {k: v for k, v in raw.items() if k not in _ZONE_KEYS}  # the station's
            raw["waypoints"] = _waypoints_of(raw.get("waypoints"))
            answer = AgentAnswer.model_validate(raw)
        except (ValueError, KeyError, IndexError, TypeError, ValidationError) as exc:
            raise AgentError(f"malformed answer: {str(exc)[:200]}", "malformed_answer") from None
        return answer, zone

    def _chat(self, body: dict[str, Any]) -> Any:
        """One chat completion, traced as a GenAI ``chat`` span. Returns the decoded reply."""
        with tracer.start_as_current_span(f"chat {self.model}", kind=SpanKind.CLIENT,
                                          attributes=chat_attributes(body, self._url)) as span:  # fmt: skip
            try:
                payload = self._post(body)
            except AgentError as exc:
                span.set_attribute("error.type", exc.kind)
                raise
            record_chat_response(span, payload)
            return payload

    def _post(self, body: dict[str, Any]) -> Any:
        headers = {"Authorization": f"Bearer {self._key}", "Accept": "application/json"}
        try:
            if self._client is not None:
                resp = self._client.post(self._url, json=body, headers=headers,
                                         timeout=self._timeout)  # fmt: skip
            else:
                resp = httpx.post(self._url, json=body, headers=headers, timeout=self._timeout)
        except httpx.TimeoutException:
            raise AgentError(f"timed out after {self._timeout:.0f}s", "timeout") from None
        except httpx.HTTPError as exc:
            raise AgentError(f"request failed: {exc}", type(exc).__name__) from None
        if resp.status_code != 200:
            raise AgentError(f"HTTP {resp.status_code}: {resp.text[:200]}", str(resp.status_code))
        try:
            return resp.json()
        except ValueError as exc:
            raise AgentError(f"malformed answer: {str(exc)[:200]}", "malformed_answer") from None


def _route_replaced(proposed: AgentAnswer, settled: AgentAnswer, ctx: IncidentContext) -> bool:
    """Whether the route the drone would fly is the station's rather than the model's."""
    if not settled.waypoints:
        return False  # a hold: no route flown
    route = [tuple(p) for p in proposed.waypoints or []]
    if route and math.dist(route[0], (ctx.hold_x, ctx.hold_y)) < 1.0:
        route = route[1:]  # settle_answer drops a repeated hold position
    return settled.action != proposed.action or [tuple(p) for p in settled.waypoints] != route


_ZONE_KEYS = ("avoid_x", "avoid_y", "avoid_radius_m")


def _route_problem(
    ctx: IncidentContext,
    action: AgentAction,
    route: list[Point] | None,
    zone_id: str | None,
    zone: Circle,
) -> str | None:
    """Why a proposed route cannot be flown as is (a clause for the operator), or None."""
    if not route or not all(math.isfinite(v) for p in route for v in p):
        return "the route was missing or unreadable"
    if len(route) > MAX_WAYPOINTS:
        return f"the route had more than {MAX_WAYPOINTS} waypoints"
    hold = (ctx.hold_x, ctx.hold_y)
    if not route_is_clear(hold, route, None, width=ctx.world_width_m, height=ctx.world_height_m):
        return "the route left the map"
    if action == "reroute":
        remaining = _remaining(ctx)
        if not remaining:
            return "no mission destination is known"
        if math.dist(route[-1], remaining[-1]) > ARRIVAL_TOLERANCE_M:
            return "the route did not end at the mission's destination"
    else:
        target = next((z for z in ctx.safe_zones if z.zone_id == zone_id), None)
        if target is None:
            return "the safe zone was not a known one"
        if math.dist(route[-1], (target.x, target.y)) > target.radius_m:
            return f"the route did not end in safe zone {zone_id}"
    # No extra margin here: the station's circle is the limit, the planner adds its own.
    if not route_is_clear(hold, route, zone, margin_m=0.0):
        return "the route crossed the estimated interference zone"
    if _heads_on(ctx, zone, route):
        return "the route headed on in the direction the drone was flying, into the interference"
    bounds = {"width": ctx.world_width_m, "height": ctx.world_height_m}
    if action == "reroute":
        reference = plan_detour(hold, _remaining(ctx), zone, **bounds)
    else:
        found = plan_return(
            hold, [z for z in ctx.safe_zones if z.zone_id == zone_id], zone, **bounds
        )
        reference = found[1] if found is not None else None
    if reference:
        length, shortest = path_length(hold, route), path_length(hold, reference)
        if length > LONG_ROUTE_FACTOR * shortest:
            return f"the route was {length:.0f} m long where a clear one of {shortest:.0f} m exists"
    return None


def settle_answer(
    answer: AgentAnswer, ctx: IncidentContext, zone: Circle | None = None
) -> AgentAnswer:
    """Check a model's decision against ``ctx`` and repair its route with the planner.

    Geometry is the station's: every check and repair is against ``zone`` (the station's
    estimate, computed when not given), and the answer's ``avoid_*`` are set to it, so the zone
    on the operator's map is the one the route was checked against.

    A valid route is kept. An invalid one is replaced by the planner's route for the same
    action; failing that by the other route action; failing that the answer becomes "hold".
    Under spoofing a reroute is never kept: it becomes a return to a safe zone, or "hold".
    ``request`` then says why. On return, "hold" has no waypoints and a route action has a
    non-empty list.
    """
    if zone is None:
        zone = _estimate_zone(ctx)
    shown: dict[str, Any] = {
        "avoid_x": round(zone[0], 1),
        "avoid_y": round(zone[1], 1),
        "avoid_radius_m": round(zone[2], 1),
    }
    if answer.action == "hold":
        return answer.model_copy(update=shown | {"waypoints": None, "safe_zone_id": None})
    if answer.action == "reroute" and threat_of(ctx.anomalies) == "spoofing":
        action, route, zone_id = _decide(ctx, zone, ("return_to_safe_zone",))
        request = (
            f"The model proposed {_ACTION_WORDS['reroute']}, but under spoofing the drone's "
            f"reported positions cannot be trusted to carry on with the mission, and the zone "
            f"is centred on where it was stopped, so a way on may lead through the spoofer. "
            f"{_proposal(ctx, action, route, zone_id)}"
        )
        update = {"action": action, "waypoints": route, "safe_zone_id": zone_id}
        return answer.model_copy(update=shown | update | {"request": request})

    hold = (ctx.hold_x, ctx.hold_y)
    route = answer.waypoints
    if route and math.dist(route[0], hold) < 1.0:
        route = route[1:]  # the hold position was repeated
    zone_id = answer.safe_zone_id if answer.action == "return_to_safe_zone" else None
    problem = _route_problem(ctx, answer.action, route, zone_id, zone)
    if problem is None:
        return answer.model_copy(update=shown | {"waypoints": route, "safe_zone_id": zone_id})

    other: AgentAction = "reroute" if answer.action == "return_to_safe_zone" else (
        "return_to_safe_zone"
    )  # fmt: skip
    order = (answer.action,) if threat_of(ctx.anomalies) == "spoofing" else (answer.action, other)
    action, route, zone_id = _decide(ctx, zone, order)
    if action == answer.action:
        # The model's own request describes a route that is not flown: say what is.
        request = (
            f"{_proposal(ctx, action, route, zone_id)} (Route computed by the station's planner: "
            f"in the model's proposal {problem}.)"
        )
    else:
        request = (
            f"The model proposed {_ACTION_WORDS[answer.action]}, but {problem} and the "
            f"station's planner found no such route. {_proposal(ctx, action, route, zone_id)}"
        )
    update = {"action": action, "waypoints": route, "safe_zone_id": zone_id, "request": request}
    return answer.model_copy(update=shown | update)


def make_agent(config: OperatorConfig) -> IncidentAgent | None:
    """The agent ``config.agent`` asks for; None for ``"off"``.

    ``auto`` and ``mistral`` read ``MISTRAL_API_KEY`` (and ``MISTRAL_MODEL`` when
    ``agent_model`` is not set, ``MISTRAL_REASONING_EFFORT`` when ``agent_reasoning_effort`` is
    not set) from the environment or ``sim/.env``. ``mistral`` without a key raises.
    """
    if config.agent == "off":
        return None
    if config.agent == "stub":
        return StubAgent()
    from telemetry_store import load_env

    load_env()
    setup_tracing()  # after load_env: the OTEL_* settings may live in sim/.env
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if not key:
        if config.agent == "mistral":
            raise RuntimeError("agent = 'mistral' needs MISTRAL_API_KEY (in sim/.env or the env)")
        return StubAgent()
    model = config.agent_model or os.environ.get("MISTRAL_MODEL", "").strip() or DEFAULT_MODEL
    effort = (
        config.agent_reasoning_effort
        or os.environ.get("MISTRAL_REASONING_EFFORT", "").strip()
        or None
    )
    return MistralAgent(
        key, model=model, timeout_s=config.agent_timeout_s, reasoning_effort=effort
    )
