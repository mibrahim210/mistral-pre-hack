import math
from pathlib import Path

import pytest
from sim_core import (
    DroneState,
    InProcessBus,
    JammerConfig,
    SimClock,
    Topics,
    load_scenario,
    physics,
)

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def test_bus_wildcard_and_exact():
    bus = InProcessBus()
    seen = []
    bus.subscribe(Topics.state("*"), lambda t, m: seen.append(("any", m.drone_id)))
    bus.subscribe(Topics.state("a"), lambda t, m: seen.append(("a", m.drone_id)))
    bus.publish(Topics.state("a"), DroneState(ts=0, drone_id="a", x=0, y=0))
    bus.publish(Topics.state("b"), DroneState(ts=0, drone_id="b", x=0, y=0))
    bus.publish(Topics.telemetry("a"), DroneState(ts=0, drone_id="a", x=0, y=0))
    assert seen == [("any", "a"), ("a", "a"), ("any", "b")]


def test_clock():
    clock = SimClock(0.5)
    assert clock.now == 0
    assert clock.advance() == 0.5
    assert clock.ticks == 1


def test_no_jamming_leaves_signal_unchanged():
    assert physics.effective_cn0(39.5, None) == 39.5
    assert physics.effective_cn0(39.5, -60.0) == pytest.approx(39.5, abs=1e-3)


def test_effective_cn0_is_monotonic_in_j_s():
    values = [physics.effective_cn0(39.5, js) for js in range(0, 80, 5)]
    assert values == sorted(values, reverse=True)


@pytest.mark.parametrize("exponent", [2.0, 3.0, 3.5])
@pytest.mark.parametrize("radius", [200.0, 900.0, 5000.0])
def test_deny_radius_round_trip(radius, exponent):
    power = physics.power_for_radius(radius, exponent=exponent)
    j_s = physics.j_s_db(power, radius, exponent)
    assert physics.effective_cn0(physics.NOMINAL_CN0_DBHZ, j_s) == pytest.approx(
        physics.TRACKING_THRESHOLD_DBHZ, abs=1e-6
    )
    assert physics.radius_for_cn0(
        power, physics.TRACKING_THRESHOLD_DBHZ, exponent=exponent
    ) == pytest.approx(radius, rel=1e-9)


def test_j_s_falls_20_db_per_decade_in_free_space():
    assert physics.j_s_db(1.0, 100.0) - physics.j_s_db(1.0, 1000.0) == pytest.approx(20.0)


def test_free_space_loss_at_l1():
    # 20 log10(4 pi f / c) at 1575.42 MHz is about 36.4 dB at 1 m
    assert physics.path_loss_db(1.0) == pytest.approx(36.4, abs=0.05)


def test_combine_db():
    assert physics.combine_db([]) is None
    assert physics.combine_db([10.0, 10.0]) == pytest.approx(10.0 + 10 * math.log10(2))


def test_jammer_needs_exactly_one_of_power_or_radius():
    JammerConfig(id="j", x=0, y=0, power_w=1.0)
    JammerConfig(id="j", x=0, y=0, deny_radius_m=100.0)
    with pytest.raises(ValueError):
        JammerConfig(id="j", x=0, y=0)
    with pytest.raises(ValueError):
        JammerConfig(id="j", x=0, y=0, power_w=1.0, deny_radius_m=100.0)


@pytest.mark.parametrize("name", ["single_jammer", "fleet", "static_1_4_6"])
def test_scenarios_load(name):
    scenario = load_scenario(SCENARIOS / f"{name}.toml")
    assert scenario.drones and scenario.jammers
