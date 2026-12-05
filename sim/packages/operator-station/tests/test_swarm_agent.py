"""Tests for StubAgent.analyze_swarm, mocked MistralAgent.analyze_swarm, and station fallback."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest
from operator_station import (
    AgentError,
    MistralAgent,
    OperatorStation,
    StubAgent,
    SwarmDecisionContext,
    compute_bypass_waypoints,
    compute_fallback_waypoints,
    compute_ml_transit_info,
    compute_probe_waypoints,
    compute_retarget_waypoints,
    render_operator_map_png,
)
from sim_core import (
    EmitterEstimate,
    InProcessBus,
    OperatorConfig,
    RunInfo,
    Telemetry,
    Topics,
)


def _sample_ctx(confidence: float = 0.50, include_image: bool = False) -> SwarmDecisionContext:
    em = EmitterEstimate(
        emitter_id="EST-JAM-1",
        kind="jammer",
        x=3020.0,
        y=2070.0,
        estimated_deny_radius_m=520.0,
        estimated_degrade_radius_m=1200.0,
        confidence=confidence,
        uncertainty_radius_m=320.0 if confidence < 0.7 else 140.0,
        ellipse_major_m=320.0 if confidence < 0.7 else 140.0,
        ellipse_minor_m=120.0,
        ellipse_angle_rad=0.1,
        contributing_drones=["s1-1", "s1-2", "s1-3"],
        sample_count=30,
        residual_db=0.45,
        geometry_quality="moderate" if confidence < 0.7 else "good",
        azimuth_span_deg=60.0 if confidence < 0.7 else 120.0,
        updated_ts=80.0,
    )
    drones = [
        {"drone_id": "s1-1", "mode": "HOLD", "nav_mode": "GNSS", "x": 1620.0, "y": 2120.0, "fix_valid": True, "avg_cn0": 35.1, "sat_count": 22},
        {"drone_id": "s1-2", "mode": "HOLD", "nav_mode": "GNSS", "x": 1640.0, "y": 1860.0, "fix_valid": True, "avg_cn0": 35.0, "sat_count": 22},
        {"drone_id": "s1-3", "mode": "MISSION", "nav_mode": "GNSS", "x": 1520.0, "y": 2440.0, "fix_valid": True, "avg_cn0": 36.2, "sat_count": 22},
    ]
    cand = {
        "fallback": compute_fallback_waypoints(drones, [em], 6000.0, 4000.0),
        "bypass": compute_bypass_waypoints(drones, [em], (5500.0, 2000.0), [], 6000.0, 4000.0),
        "retargets": {em.emitter_id: compute_retarget_waypoints(em, drones, 6000.0, 4000.0)},
        "ml_nav": compute_ml_transit_info(drones, [em], (5500.0, 2000.0)),
        "probe": compute_probe_waypoints(drones, em, 6000.0, 4000.0),
    }
    img = (
        render_operator_map_png(6000.0, 4000.0, drones, [em], [], 150.0, (5500.0, 2000.0))
        if include_image
        else None
    )
    return SwarmDecisionContext(
        swarm_id="swarm-1",
        ts=80.0,
        world_width_m=6000.0,
        world_height_m=4000.0,
        mission_target=(5500.0, 2000.0),
        drones=drones,
        emitters=[em],
        rf_map_summary={"total_mapped_cells": 20, "counts": {"clean": 12, "degraded": 8, "denied": 0, "spoofed": 0}},
        candidate_actions=cand,
        map_image_b64=img,
    )


def _mock_mistral(handler, **kw) -> MistralAgent:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return MistralAgent("sk-test", model="mistral-large-latest", client=client, **kw)


def test_stub_swarm_agent_proposes_all_core_options_deterministically():
    ctx_low = _sample_ctx(confidence=0.45)
    a = StubAgent().analyze_swarm(ctx_low)
    b = StubAgent().analyze_swarm(ctx_low)
    assert a == b
    kinds = {o.kind for o in a.options}
    assert kinds == {
        "FALLBACK",
        "REROUTE_BYPASS",
        "RETARGET_EMITTER",
        "PROCEED_ML_NAV",
        "PROBE_TRIANGULATE",
    }
    assert a.recommended_option_id == "opt-probe"
    # Every waypoint is inside world bounds
    for opt in a.options:
        for wx, wy in opt.waypoints or []:
            assert 0.0 <= wx <= 6000.0 and 0.0 <= wy <= 4000.0

    # High confidence omits probe and recommends bypass
    ctx_hi = _sample_ctx(confidence=0.82)
    ans_hi = StubAgent().analyze_swarm(ctx_hi)
    assert "PROBE_TRIANGULATE" not in {o.kind for o in ans_hi.options}
    assert ans_hi.recommended_option_id == "opt-bypass"


def test_mistral_swarm_sends_operator_only_json_and_sanitizes_response():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        reply = {
            "summary": "Central jammer localized; bypass north or push on ML-Nav",
            "analysis": "EST-JAM-1 confidence is 82% with 140m uncertainty.",
            "recommended_option_id": "opt-ml",
            "options": [
                {
                    "option_id": "opt-fb",
                    "kind": "FALLBACK",
                    "label": "Fall back west",
                    "rationale": "Withdraw cleanly.",
                    "risk": "low",
                    "drone_ids": ["s1-1", "s1-2", "s1-3"],
                    "waypoints": [[-500.0, 2000.0]],  # out-of-bounds: must be clamped!
                },
                {
                    "option_id": "opt-rt",
                    "kind": "RETARGET_EMITTER",
                    "label": "Retarget jammer",
                    "rationale": "Inspect EST-JAM-1.",
                    "risk": "medium",
                    "drone_ids": [],  # empty: must be hydrated from swarm drones
                    "target_emitter_id": "EST-JAM-1",
                },
                {
                    "option_id": "opt-ml",
                    "kind": "PROCEED_ML_NAV",
                    "label": "Push through with ML-Nav",
                    "rationale": "Low drift across denied zone.",
                    "risk": "medium",
                    "drone_ids": ["s1-1", "s1-2", "s1-3"],
                    "nav_mode": "ML_NAV",
                },
            ],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    agent = _mock_mistral(handler)
    ans = agent.analyze_swarm(_sample_ctx(confidence=0.82, include_image=False))
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"}
    user_content = body["messages"][1]["content"]
    assert isinstance(user_content, str)
    # Ground-truth isolation check: no ground-truth jammer config fields in payload
    assert "power_w" not in user_content
    assert "jammer_id" not in user_content
    assert "map_image_b64" not in user_content

    assert ans.recommended_option_id == "opt-ml"
    fb = next(o for o in ans.options if o.option_id == "opt-fb")
    assert fb.waypoints == [(0.0, 2000.0)]  # clamped to world bounds
    rt = next(o for o in ans.options if o.option_id == "opt-rt")
    assert rt.drone_ids == ["s1-1", "s1-2", "s1-3"]
    assert rt.nav_mode == "ML_NAV" and rt.waypoints is not None


def test_mistral_swarm_attaches_operator_png_when_enabled():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        reply = {
            "summary": "Visual check ok",
            "analysis": "Map confirms clear north flank.",
            "recommended_option_id": "opt-1",
            "options": [
                {
                    "option_id": "opt-1",
                    "kind": "FALLBACK",
                    "label": "Fallback",
                    "rationale": "Safe.",
                    "risk": "low",
                    "drone_ids": ["s1-1"],
                }
            ],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    agent = _mock_mistral(handler)
    agent.analyze_swarm(_sample_ctx(include_image=True))
    content = seen["body"]["messages"][1]["content"]
    assert isinstance(content, list) and len(content) == 2
    assert content[0]["type"] == "text"
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_mistral_swarm_errors_and_station_fallback():
    from .test_station import ListStore

    def timeout_handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AgentError, match="timed out"):
        _mock_mistral(timeout_handler, timeout_s=1).analyze_swarm(_sample_ctx())

    bus = InProcessBus()
    run = RunInfo(
        run_id="r-sw",
        scenario="sw",
        start_time=datetime(2026, 1, 1, tzinfo=UTC),
        origin_lat=69.0,
        origin_lon=15.0,
    )
    cfg = OperatorConfig(
        store="memory",
        mode="triangulate_map",
        immediate_edge_stop=True,
        edge_cn0_drop_db=3.5,
        edge_persist_s=2,
        decision_collect_s=1.0,
    )
    op = OperatorStation(
        bus,
        ListStore(),
        run,
        config=cfg,
        routes={"s1-1": [(500.0, 2000.0), (5000.0, 2000.0)]},
        agent=_mock_mistral(timeout_handler, timeout_s=1),
    )
    # 5 clean ticks, then 4 degraded ticks trigger rim-stop -> decision -> async Mistral timeout -> stub fallback
    for t in range(10):
        cn0 = 39.5 if t < 5 else 34.0
        mode = "HOLD" if t >= 7 else "MISSION"
        bus.publish(
            Topics.telemetry("s1-1"),
            Telemetry(
                ts=float(t),
                drone_id="s1-1",
                swarm_id="swarm-1",
                x=1000.0 + t * 15.0,
                y=2000.0,
                fix_valid=True,
                mode=mode,
                avg_cn0=cn0,
                sat_count=22,
            ),
        )
        op.tick(float(t))
    op.wait_agents(timeout=5)
    decs = op.swarm_decision_list()
    assert len(decs) == 1
    assert decs[0].status == "awaiting_decision"
    assert decs[0].agent.startswith("stub (mistral failed:")
    assert len(decs[0].options) >= 3


def test_mistral_custom_waypoints_and_secondary_emitter_are_preserved():
    ctx = _sample_ctx(confidence=0.82, include_image=False)
    em2 = ctx.emitters[0].model_copy(
        update={"emitter_id": "EST-JAM-2", "x": 4300.0, "y": 900.0}
    )
    ctx.emitters.append(em2)
    ctx.candidate_actions["retargets"]["EST-JAM-2"] = compute_retarget_waypoints(
        em2, ctx.drones, 6000.0, 4000.0
    )

    def handler(_request):
        reply = {
            "summary": "Custom fallback and secondary emitter retarget",
            "analysis": "EST-JAM-2 is a better target.",
            "recommended_option_id": "opt-rt2",
            "options": [
                {
                    "option_id": "opt-fb-custom",
                    "kind": "FALLBACK",
                    "label": "Custom north fallback",
                    "rationale": "Rally north.",
                    "risk": "low",
                    "drone_ids": ["s1-1", "s1-2", "s1-3"],
                    "waypoints": [[900.0, 3400.0]],
                },
                {
                    "option_id": "opt-rt2",
                    "kind": "RETARGET_EMITTER",
                    "label": "Retarget EST-JAM-2",
                    "rationale": "Inspect southern jammer.",
                    "risk": "medium",
                    "drone_ids": ["s1-1", "s1-2", "s1-3"],
                    "target_emitter_id": "EST-JAM-2",
                },
            ],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    ans = _mock_mistral(handler).analyze_swarm(ctx)
    fb = next(o for o in ans.options if o.option_id == "opt-fb-custom")
    assert fb.waypoints == [(900.0, 3400.0)]
    # Must NOT attach StubAgent's conflicting per_drone_waypoints over custom coordinates!
    assert fb.per_drone_waypoints is None

    rt2 = next(o for o in ans.options if o.option_id == "opt-rt2")
    assert rt2.target_emitter_id == "EST-JAM-2"
    assert rt2.waypoints == [(4300.0, 900.0)]
    assert rt2.per_drone_waypoints is not None
    for wps in rt2.per_drone_waypoints.values():
        assert abs(wps[0][0] - 4300.0) < 60.0 and abs(wps[0][1] - 900.0) < 60.0


def test_stale_async_agent_future_does_not_overwrite_dismissed_decision():
    import threading

    from .test_station import ListStore

    gate = threading.Event()

    def slow_handler(_request):
        gate.wait(timeout=5.0)
        reply = {
            "summary": "LATE ANSWER SHOULD BE IGNORED",
            "analysis": "Stale.",
            "recommended_option_id": "opt-1",
            "options": [
                {
                    "option_id": "opt-1",
                    "kind": "FALLBACK",
                    "label": "Fallback",
                    "rationale": "Stale.",
                    "risk": "low",
                    "drone_ids": ["s1-1"],
                }
            ],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    bus = InProcessBus()
    run = RunInfo(
        run_id="r-stale",
        scenario="sw",
        start_time=datetime(2026, 1, 1, tzinfo=UTC),
        origin_lat=69.0,
        origin_lon=15.0,
    )
    cfg = OperatorConfig(
        store="memory",
        mode="triangulate_map",
        immediate_edge_stop=True,
        edge_cn0_drop_db=3.5,
        edge_persist_s=2,
        decision_collect_s=1.0,
    )
    op = OperatorStation(
        bus,
        ListStore(),
        run,
        config=cfg,
        routes={"s1-1": [(500.0, 2000.0), (5000.0, 2000.0)]},
        agent=_mock_mistral(slow_handler, timeout_s=5),
    )
    for t in range(10):
        cn0 = 39.5 if t < 5 else 34.0
        mode = "HOLD" if t >= 7 else "MISSION"
        bus.publish(
            Topics.telemetry("s1-1"),
            Telemetry(
                ts=float(t),
                drone_id="s1-1",
                swarm_id="swarm-1",
                x=1000.0 + t * 15.0,
                y=2000.0,
                fix_valid=True,
                mode=mode,
                avg_cn0=cn0,
                sat_count=22,
            ),
        )
        op.tick(float(t))
    dec_id = op.swarm_decision_list()[0].decision_id
    assert op.swarm_decisions[dec_id].status == "analyzing"
    op.dismiss_swarm_decision(dec_id, ts=10.0, resume=True)
    gate.set()
    op.wait_agents(timeout=5.0)
    op.poll_agents()
    assert op.swarm_decisions[dec_id].status == "dismissed"
    assert op.swarm_decisions[dec_id].summary != "LATE ANSWER SHOULD BE IGNORED"
    op.close()
