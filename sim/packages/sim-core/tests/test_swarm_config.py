"""Tests for SwarmConfig expansion, new triangulation/decision messages, and safe physics."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from sim_core import (
    Command,
    DecisionOption,
    EmitterEstimate,
    MapCell,
    OperatorConfig,
    Scenario,
    SwarmConfig,
    SwarmDecision,
    WorldConfig,
    WorldSnapshot,
    expand_swarm,
    expand_swarms,
    load_scenario,
    physics,
)

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


@pytest.mark.parametrize("formation", ["wedge", "line_abreast", "diamond", "ring"])
@pytest.mark.parametrize("count", [2, 5, 6, 8])
def test_swarm_formations_expand_deterministically(formation, count):
    world = WorldConfig(width_m=6000.0, height_m=4000.0)
    swarm = SwarmConfig(
        id="sw-1",
        prefix="uav",
        count=count,
        formation=formation,
        spacing_m=240.0,
        waypoints=[(1000.0, 2000.0), (5000.0, 2000.0)],
    )
    a = expand_swarm(swarm, world)
    b = expand_swarm(swarm, world)
    assert a == b
    assert len(a) == count
    assert len({d.id for d in a}) == count
    assert all(d.swarm_id == "sw-1" for d in a)
    assert all(len(d.waypoints) == 2 for d in a)
    # Every start point is distinct
    starts = {d.waypoints[0] for d in a}
    assert len(starts) == count


def test_swarm_expansion_clamps_to_world_bounds():
    world = WorldConfig(width_m=1000.0, height_m=800.0)
    swarm = SwarmConfig(
        id="edge",
        prefix="e",
        count=6,
        formation="line_abreast",
        spacing_m=300.0,
        waypoints=[(10.0, 10.0), (990.0, 790.0)],
    )
    members = expand_swarm(swarm, world)
    for d in members:
        for wx, wy in d.waypoints:
            assert 0.0 <= wx <= world.width_m
            assert 0.0 <= wy <= world.height_m


def test_swarm_heading_rotates_formation_northbound():
    world = WorldConfig(width_m=6000.0, height_m=4000.0)
    swarm = SwarmConfig(
        id="north",
        prefix="n",
        count=4,
        formation="line_abreast",
        spacing_m=200.0,
        waypoints=[(3000.0, 500.0), (3000.0, 3500.0)],
    )
    members = expand_swarm(swarm, world)
    # Traveling north (+y): line_abreast spreads along x while keeping y equal.
    ys = {d.waypoints[0][1] for d in members}
    xs = sorted(d.waypoints[0][0] for d in members)
    assert ys == {500.0}
    assert xs[-1] - xs[0] == pytest.approx(600.0)


def test_expand_swarms_inherits_triangulate_edge_stop():
    sc = Scenario(
        operator=OperatorConfig(mode="triangulate_map"),
        swarms=[SwarmConfig(id="s", prefix="d", count=4, waypoints=[(500, 500), (2000, 500)])],
    )
    drones = expand_swarms(sc)
    assert len(drones) == 4
    assert all(d.stop_on_zone_edge for d in drones)


def test_safe_j_s_for_cn0_edge_cases():
    assert physics.safe_j_s_for_cn0(39.5, 39.5) is None
    assert physics.safe_j_s_for_cn0(41.0, 39.5) is None
    assert physics.safe_j_s_for_cn0(39.2, 39.5, min_drop_db=0.5) is None
    assert physics.safe_j_s_for_cn0(math.nan, 39.5) is None
    assert physics.safe_j_s_for_cn0(math.inf, 39.5) is None
    val = physics.safe_j_s_for_cn0(33.5, 39.5)
    assert val is not None and val == pytest.approx(physics.j_s_for_cn0(33.5, 39.5))


def test_new_messages_serialize_and_validate():
    cmd = Command(ts=1.0, drone_id="s1-1", action="SET_NAV_MODE", nav_mode="ML_NAV")
    assert Command.model_validate(cmd.model_dump(mode="json")) == cmd

    em = EmitterEstimate(
        emitter_id="EST-JAM-1",
        x=3000.0,
        y=2000.0,
        estimated_deny_radius_m=500.0,
        estimated_degrade_radius_m=1150.0,
        confidence=0.82,
        uncertainty_radius_m=140.0,
        ellipse_major_m=140.0,
        ellipse_minor_m=80.0,
        ellipse_angle_rad=0.25,
        contributing_drones=["s1-1", "s1-2", "s1-3"],
        sample_count=45,
        residual_db=0.6,
        geometry_quality="good",
        azimuth_span_deg=110.0,
        updated_ts=90.0,
    )
    cell = MapCell(gx=10, gy=12, x=1575.0, y=1875.0, status="degraded", mean_cn0_drop_db=4.2, samples=6)
    opt = DecisionOption(
        option_id="opt-ml-nav",
        kind="PROCEED_ML_NAV",
        label="Proceed on ML-Nav",
        rationale="Safe transit",
        risk="medium",
        drone_ids=["s1-1"],
        nav_mode="ML_NAV",
    )
    dec = SwarmDecision(
        decision_id="dec-1",
        swarm_id="swarm-1",
        opened_ts=60.0,
        updated_ts=70.0,
        status="awaiting_decision",
        affected_drones=["s1-1", "s1-2"],
        emitters=[em],
        recommended_option_id="opt-ml-nav",
        options=[opt],
    )
    snap = WorldSnapshot(
        ts=70.0,
        width_m=6000.0,
        height_m=4000.0,
        mode="triangulate_map",
        emitter_estimates=[em],
        rf_map=[cell],
        swarm_decisions=[dec],
    )
    rt = WorldSnapshot.model_validate(snap.model_dump(mode="json"))
    assert rt == snap


def test_swarm_triangulate_scenario_loads():
    sc = load_scenario(SCENARIOS / "swarm_triangulate.toml")
    assert sc.operator.mode == "triangulate_map"
    assert len(sc.swarms) == 1 and sc.swarms[0].count == 6
    assert len(sc.jammers) == 2
    assert len(expand_swarms(sc)) == 6
