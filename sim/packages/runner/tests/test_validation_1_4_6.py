"""Milestone 5: a static drone with the dataset source reproduces Jammertest 1.4.6."""

from pathlib import Path

import pytest
from runner import Simulation
from sim_core import load_scenario

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def _dataset_available() -> bool:
    try:
        from jt_dataset import dataset_root

        dataset_root()
        return True
    except (FileNotFoundError, NotImplementedError, ImportError):
        return False


pytestmark = pytest.mark.skipif(not _dataset_available(), reason="Jammertest dataset not found")


def test_static_drone_matches_the_recording():
    from jt_dataset import attack_profile

    real = attack_profile("1.4.6")
    scenario = load_scenario(SCENARIOS / "static_1_4_6.toml")
    jammer = scenario.jammers[0]
    sim = Simulation(scenario)
    telemetry = {}
    while not sim.finished:
        snap = sim.step()
        telemetry[snap.ts] = snap.drones[0].telemetry

    before = [t for ts, t in telemetry.items() if 10 <= ts < jammer.start_s - 5]
    during = [t for ts, t in telemetry.items() if jammer.start_s + 15 <= ts < jammer.end_s]
    after = [t for ts, t in telemetry.items() if ts >= jammer.end_s + 60]

    mean_before = sum(t.avg_cn0 for t in before) / len(before)
    assert mean_before == pytest.approx(real.baseline_cn0_dbhz, abs=1.5)
    assert all(t.fix_valid for t in before)
    # the real receiver lost every GPS/Galileo L1 signal for the whole window
    assert all(t.sat_count == 0 and not t.fix_valid for t in during)
    # and came back once the jammer stopped
    assert all(t.fix_valid for t in after)
    mean_after = sum(t.avg_cn0 for t in after) / len(after)
    assert mean_after == pytest.approx(real.baseline_cn0_dbhz, abs=3.0)
