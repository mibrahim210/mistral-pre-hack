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
from sim_core import (
    Anomaly,
    DecisionOption,
    EmitterEstimate,
    OperatorConfig,
    Telemetry,
)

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


class SwarmDecisionContext(BaseModel):
    """Operator-only tactical map handed to the decision model (never ground truth)."""

    swarm_id: str
    ts: float
    world_width_m: float
    world_height_m: float
    mission_target: tuple[float, float] | None = None
    drones: list[dict[str, Any]] = Field(default_factory=list)
    emitters: list[EmitterEstimate] = Field(default_factory=list)
    rf_map_summary: dict[str, Any] = Field(default_factory=dict)
    candidate_actions: dict[str, Any] = Field(default_factory=dict)
    # Optional operator-only map PNG (base64); excluded from JSON text dump and attached as vision block.
    map_image_b64: str | None = Field(default=None, exclude=True)


class SwarmAgentAnswer(BaseModel):
    summary: str = ""
    analysis: str = ""
    recommended_option_id: str | None = None
    options: list[DecisionOption] = Field(default_factory=list)


class IncidentAgent(Protocol):
    name: str  # recorded in Incident.agent, e.g. "stub" or "mistral:<model>"
    synchronous: bool  # True: cheap, called in the tick loop; False: run on a worker thread

    def analyze(self, ctx: IncidentContext) -> AgentAnswer:
        """Raise on failure; the station then falls back to the stub."""
        ...

    def analyze_swarm(self, ctx: SwarmDecisionContext) -> SwarmAgentAnswer:
        """Propose ranked tactical courses of action for a swarm in mapping mode."""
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

    def analyze_swarm(self, ctx: SwarmDecisionContext) -> SwarmAgentAnswer:
        """Deterministic tactical options grounded in the triangulated emitter map."""
        all_ids = [str(d["drone_id"]) for d in ctx.drones]
        halted_ids = [str(d["drone_id"]) for d in ctx.drones if d.get("mode") == "HOLD"]
        primary = ctx.emitters[0] if ctx.emitters else None
        cand = ctx.candidate_actions or {}

        options: list[DecisionOption] = []

        # 1. Fallback to safe rally point
        fb = cand.get("fallback") or {}
        fb_wps = _coerce_waypoints(fb.get("waypoints"))
        fb_per = _coerce_per_drone(fb.get("per_drone_waypoints"))
        options.append(
            DecisionOption(
                option_id="opt-fallback",
                kind="FALLBACK",
                label="Fall back to safe rally point",
                rationale=(
                    "[stub] Withdraw the swarm outside the estimated degraded zone plus "
                    "uncertainty margin to preserve full GNSS fixes and regroup."
                ),
                risk="low",
                drone_ids=all_ids,
                waypoints=fb_wps or None,
                per_drone_waypoints=fb_per or None,
                nav_mode="GNSS",
                confidence_note=(
                    f"Safe regardless of localization error (±{primary.uncertainty_radius_m:.0f} m)."
                    if primary
                    else "Safe withdrawal outside interference."
                ),
            )
        )

        # 2. Bypass / reroute around estimated zone
        bp = cand.get("bypass") or {}
        bp_wps = _coerce_waypoints(bp.get("waypoints"))
        bp_per = _coerce_per_drone(bp.get("per_drone_waypoints"))
        corridor = bp.get("corridor", "flank")
        if bp_wps:
            options.append(
                DecisionOption(
                    option_id="opt-bypass",
                    kind="REROUTE_BYPASS",
                    label=f"Bypass via {corridor} corridor (GNSS)",
                    rationale=(
                        f"[stub] Route the swarm around the {corridor} flank clearing the "
                        f"estimated zone ({bp.get('clearance_m', 0):.0f} m clearance) to reach "
                        "the mission objective while staying on GNSS."
                    ),
                    risk="low" if (primary and primary.confidence >= 0.55) else "medium",
                    drone_ids=all_ids,
                    waypoints=bp_wps,
                    per_drone_waypoints=bp_per or None,
                    nav_mode="GNSS",
                    confidence_note=(
                        f"Uses {corridor} corridor; confidence {primary.confidence:.0%}."
                        if primary
                        else ""
                    ),
                )
            )

        # 3. Retarget triangulated jamming emitter (potential target)
        retargets = cand.get("retargets") or {}
        if primary is not None:
            rt = retargets.get(primary.emitter_id) or {}
            rt_wps = _coerce_waypoints(rt.get("waypoints")) or [(primary.x, primary.y)]
            rt_per = _coerce_per_drone(rt.get("per_drone_waypoints"))
            rt_risk = "medium" if primary.confidence >= 0.65 else "high"
            options.append(
                DecisionOption(
                    option_id="opt-retarget",
                    kind="RETARGET_EMITTER",
                    label=f"Retarget {primary.emitter_id} (ML-Nav)",
                    rationale=(
                        f"[stub] Switch to ML non-GPS control and redirect swarm to inspect "
                        f"and confirm {primary.emitter_id} near ({primary.x:.0f}, {primary.y:.0f}) "
                        f"(confidence {primary.confidence:.0%}, ±{primary.uncertainty_radius_m:.0f} m)."
                    ),
                    risk=rt_risk,
                    drone_ids=all_ids,
                    waypoints=rt_wps,
                    per_drone_waypoints=rt_per or None,
                    target_emitter_id=primary.emitter_id,
                    nav_mode="ML_NAV",
                    confidence_note=(
                        f"{primary.geometry_quality} geometry ({primary.azimuth_span_deg:.0f}° span, "
                        f"{len(primary.contributing_drones)} drones)."
                    ),
                )
            )

        # 4. Proceed straight through jammed zone using ML non-GPS navigation
        ml = cand.get("ml_nav") or {}
        ml_drift = float(ml.get("estimated_ml_drift_m", 2.0))
        ml_dist = float(ml.get("transit_distance_m", 0.0))
        ml_tgt = ml.get("mission_target")
        ml_wps = (
            [(float(ml_tgt[0]), float(ml_tgt[1]))]
            if isinstance(ml_tgt, (list, tuple)) and len(ml_tgt) == 2
            else None
        )
        ml_per = _coerce_per_drone(ml.get("per_drone_waypoints"))
        options.append(
            DecisionOption(
                option_id="opt-ml-nav",
                kind="PROCEED_ML_NAV",
                label="Proceed on ML-Nav through jammed zone",
                rationale=(
                    f"[stub] Switch swarm to onboard ML/visual-inertial control (ignores GNSS "
                    f"jamming/spoofing) and push through toward the objective ({ml_dist:.0f} m, "
                    f"estimated odometry drift ~{ml_drift:.1f} m)."
                ),
                risk="medium",
                drone_ids=all_ids,
                waypoints=ml_wps,
                per_drone_waypoints=ml_per or None,
                nav_mode="ML_NAV",
                confidence_note=f"Bypasses GNSS dependence (~{ml_drift:.1f} m expected ML drift).",
            )
        )

        # 5. Deploy flanking probes when triangulation confidence is low
        probe = cand.get("probe")
        if primary is not None and primary.confidence < 0.72 and isinstance(probe, dict):
            pr_ids = [str(x) for x in probe.get("drone_ids") or []]
            pr_wps = _coerce_waypoints(probe.get("waypoints"))
            pr_per = _coerce_per_drone(probe.get("per_drone_waypoints"))
            if pr_ids and pr_per:
                options.append(
                    DecisionOption(
                        option_id="opt-probe",
                        kind="PROBE_TRIANGULATE",
                        label="Deploy flanking probes to tighten fix",
                        rationale=(
                            f"[stub] Triangulation confidence is {primary.confidence:.0%} "
                            f"(±{primary.uncertainty_radius_m:.0f} m, {primary.azimuth_span_deg:.0f}° span). "
                            f"Send {', '.join(pr_ids)} to flanking stand-off points at ±65° to improve GDOP."
                        ),
                        risk="low",
                        drone_ids=pr_ids,
                        waypoints=pr_wps or None,
                        per_drone_waypoints=pr_per,
                        target_emitter_id=primary.emitter_id,
                        nav_mode="GNSS",
                        confidence_note="Widens angular baseline before committing to retarget or bypass.",
                    )
                )

        # Pick recommended option
        option_ids = {o.option_id for o in options}
        if primary is not None and primary.confidence < 0.55 and "opt-probe" in option_ids:
            rec_id = "opt-probe"
        elif "opt-bypass" in option_ids:
            rec_id = "opt-bypass"
        else:
            rec_id = "opt-ml-nav"

        if primary is not None:
            summary = (
                f"{ctx.swarm_id}: {primary.emitter_id} estimated at "
                f"({primary.x:.0f}, {primary.y:.0f}) ({primary.confidence:.0%} conf)"
            )
            analysis = (
                f"[stub] {len(halted_ids)}/{len(all_ids)} swarm drones halted at the jamming rim. "
                f"Triangulated {len(ctx.emitters)} emitter(s); primary {primary.emitter_id} at "
                f"({primary.x:.0f}, {primary.y:.0f}) with est. deny radius "
                f"{primary.estimated_deny_radius_m:.0f} m, confidence {primary.confidence:.0%}, "
                f"uncertainty ±{primary.uncertainty_radius_m:.0f} m ({primary.geometry_quality} "
                f"geometry from {len(primary.contributing_drones)} drones). "
                "Select an option below to execute."
            )
        else:
            summary = f"{ctx.swarm_id}: interference rim contact ({len(halted_ids)} halted)"
            analysis = (
                f"[stub] {len(halted_ids)}/{len(all_ids)} swarm drones halted on signal "
                "degradation. Insufficient multi-drone readings for a tight emitter fix yet."
            )

        return SwarmAgentAnswer(
            summary=summary,
            analysis=analysis,
            recommended_option_id=rec_id,
            options=options,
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


SWARM_SYSTEM = """You are the tactical decision advisor for a small autonomous drone swarm
operating in GNSS jamming/spoofing triangulation & mapping mode on a flat 2D map (x east, y north,
metres). Drones halt immediately on zone edge contact so they preserve valid fixes and continuous
C/N0 readings for multi-drone RF triangulation.

You are given ONLY operator-known evidence: reported drone telemetry, the RF interference map
summary, triangulated emitter estimates (each with calibrated confidence 0..1, 95% uncertainty
radius, and angular span), and pre-computed in-bounds geometric candidate_actions.

Weigh:
1. Triangulation confidence & uncertainty radius (low confidence / narrow azimuth span means
   retargeting the emitter is high-risk, and flanking probes or safe fallback/bypass are safer).
2. Jamming emitter as a potential tactical target (RETARGET_EMITTER using ML_NAV to inspect and
   confirm the emitter).
3. ML non-GPS navigation (PROCEED_ML_NAV) tradeoff: ignores GNSS jamming/spoofing completely,
   travels slightly slower, and incurs small visual-inertial odometry drift (see candidate_actions).
4. Bypass corridor clearance vs fallback safety.

Return ONE JSON object and nothing else with this exact shape:
{
  "summary": "one concise tactical headline (<= 16 words)",
  "analysis": "2-4 sentences weighing emitter confidence, uncertainty, and option tradeoffs",
  "recommended_option_id": "id of one option in options",
  "options": [
    {
      "option_id": "opt-fallback",
      "kind": "FALLBACK" | "REROUTE_BYPASS" | "RETARGET_EMITTER" | "PROCEED_ML_NAV" | "PROBE_TRIANGULATE",
      "label": "short action button label",
      "rationale": "1-2 sentences citing coordinates, confidence, uncertainty, or ML drift",
      "risk": "low" | "medium" | "high",
      "drone_ids": ["..."],
      "waypoints": [[x, y], ...],
      "target_emitter_id": "EST-JAM-1" or null,
      "nav_mode": "GNSS" | "ML_NAV",
      "confidence_note": "short note on confidence impact"
    }
  ]
}
Include at least FALLBACK, RETARGET_EMITTER (if any emitter is estimated), PROCEED_ML_NAV, and
REROUTE_BYPASS (and PROBE_TRIANGULATE if confidence < 0.70 and probe candidate is provided).
Use coordinates within [0, world_width_m] x [0, world_height_m], grounded in candidate_actions."""


def _coerce_waypoints(raw: Any) -> list[tuple[float, float]]:
    if not isinstance(raw, list):
        return []
    out: list[tuple[float, float]] = []
    for item in raw:
        if (
            isinstance(item, (list, tuple))
            and len(item) == 2
            and isinstance(item[0], (int, float))
            and isinstance(item[1], (int, float))
            and math.isfinite(item[0])
            and math.isfinite(item[1])
        ):
            out.append((float(item[0]), float(item[1])))
    return out


def _coerce_per_drone(raw: Any) -> dict[str, list[tuple[float, float]]]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[tuple[float, float]]] = {}
    for k, v in raw.items():
        wps = _coerce_waypoints(v)
        if wps:
            out[str(k)] = wps
    return out


def _waypoints_close(
    a: list[tuple[float, float]] | None,
    b: list[tuple[float, float]] | None,
    tol_m: float = 50.0,
) -> bool:
    if not a or not b or len(a) != len(b):
        return False
    return all(math.hypot(pa[0] - pb[0], pa[1] - pb[1]) <= tol_m for pa, pb in zip(a, b, strict=True))


def _sanitize_swarm_answer(answer: SwarmAgentAnswer, ctx: SwarmDecisionContext) -> SwarmAgentAnswer:
    """Ensure every option has valid in-bounds waypoints, drone_ids, and a valid recommendation."""
    stub = StubAgent().analyze_swarm(ctx)
    stub_by_kind = {o.kind: o for o in stub.options}
    retargets = (ctx.candidate_actions or {}).get("retargets") or {}
    all_ids = [str(d["drone_id"]) for d in ctx.drones]
    w, h = ctx.world_width_m, ctx.world_height_m

    def clamp_wps(wps: list[tuple[float, float]] | None) -> list[tuple[float, float]] | None:
        if not wps:
            return None
        return [
            (round(min(max(x, 0.0), w), 1), round(min(max(y, 0.0), h), 1))
            for x, y in wps
            if math.isfinite(x) and math.isfinite(y)
        ] or None

    cleaned: list[DecisionOption] = []
    seen_ids: set[str] = set()
    for idx, opt in enumerate(answer.options):
        oid = opt.option_id.strip() if opt.option_id else f"opt-{idx + 1}"
        if oid in seen_ids:
            oid = f"{oid}-{idx + 1}"
        seen_ids.add(oid)
        ref = stub_by_kind.get(opt.kind)
        drone_ids = [d for d in opt.drone_ids if d in all_ids] or (
            ref.drone_ids if ref else all_ids
        )
        target_eid = opt.target_emitter_id or (ref.target_emitter_id if ref else None)
        ref_wps = ref.waypoints if ref else None
        ref_per = ref.per_drone_waypoints if ref else None
        if opt.kind == "RETARGET_EMITTER" and target_eid and target_eid in retargets:
            rt_cand = retargets[target_eid] or {}
            ref_wps = _coerce_waypoints(rt_cand.get("waypoints")) or ref_wps
            ref_per = _coerce_per_drone(rt_cand.get("per_drone_waypoints")) or ref_per

        custom_wps = clamp_wps(opt.waypoints)
        wps = custom_wps or ref_wps
        if opt.per_drone_waypoints:
            per_drone = opt.per_drone_waypoints
        elif custom_wps is None or _waypoints_close(custom_wps, ref_wps):
            # Hydrate formation-offset per-drone routes when model used the candidate template
            # (or omitted waypoints), without overriding custom coordinates chosen by the model.
            per_drone = ref_per
        else:
            per_drone = None
        if per_drone:
            per_drone = {
                did: clamped
                for did, dwps in per_drone.items()
                if did in all_ids and (clamped := clamp_wps(dwps))
            } or None
        nav_mode = opt.nav_mode or (
            "ML_NAV" if opt.kind in ("RETARGET_EMITTER", "PROCEED_ML_NAV") else "GNSS"
        )
        cleaned.append(
            opt.model_copy(
                update={
                    "option_id": oid,
                    "drone_ids": drone_ids,
                    "waypoints": wps,
                    "per_drone_waypoints": per_drone,
                    "nav_mode": nav_mode,
                    "target_emitter_id": target_eid,
                }
            )
        )

    if not cleaned:
        return stub

    rec = answer.recommended_option_id
    if rec not in {o.option_id for o in cleaned}:
        rec = cleaned[0].option_id
    return answer.model_copy(
        update={
            "summary": answer.summary or stub.summary,
            "analysis": answer.analysis or stub.analysis,
            "recommended_option_id": rec,
            "options": cleaned,
        }
    )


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

    def analyze_swarm(self, ctx: SwarmDecisionContext) -> SwarmAgentAnswer:
        payload = ctx.model_dump(mode="json")
        text_msg = "Tactical Map Evidence: " + json.dumps(payload)
        user_content: Any
        if ctx.map_image_b64:
            user_content = [
                {"type": "text", "text": text_msg},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{ctx.map_image_b64}"},
                },
            ]
        else:
            user_content = text_msg
        body = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SWARM_SYSTEM},
                {"role": "user", "content": user_content},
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
            answer = SwarmAgentAnswer.model_validate(json.loads(text))
        except (ValueError, KeyError, IndexError, TypeError, ValidationError) as exc:
            raise AgentError(f"malformed swarm answer: {str(exc)[:200]}") from None
        return _sanitize_swarm_answer(answer, ctx)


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
