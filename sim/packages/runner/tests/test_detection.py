"""The whole loop with the real Timestral model: store, read back, forecast, compare, alert."""

from pathlib import Path

import pytest
from runner import Simulation
from sim_core import load_scenario

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"


def _timestral_available() -> bool:
    try:
        import timestral  # noqa: F401
        from detector import resolve_model
    except ImportError:
        return False
    return Path(resolve_model()).is_dir()


pytestmark = pytest.mark.skipif(
    not _timestral_available(), reason="local Timestral model not found"
)


def run(name: str):
    scenario = load_scenario(SCENARIOS / f"{name}.toml")
    scenario.operator.store = "memory"
    scenario.operator.detector = {"fallback_naive": False}
    scenario.operator.auto_hold = False  # detection only: let the drone fly through
    sim = Simulation(scenario)
    snapshots = []
    while not sim.finished:
        snapshots.append(sim.step())
    sim.close()
    return sim, snapshots


def test_jamming_is_detected_and_everything_is_stored():
    sim, snapshots = run("single_jammer")
    kinds = {a.kind for a in sim.operator.alerts}
    assert "signal_loss" in kinds or "jamming_suspected" in kinds
    assert "spoofing_suspected" not in kinds
    first = min(a.ts for a in sim.operator.alerts)
    lost = next(s.ts for s in snapshots if s.drones[0].telemetry.sat_count == 0)
    assert 0 <= first - lost <= 15  # raised within seconds of the satellites going
    # nothing before the drone is affected, and quiet again at the end
    assert not snapshots[60].drones[0].anomalies
    assert not snapshots[-1].drones[0].anomalies
    # every telemetry message went through the store, and so did the alerts
    run_id = sim.operator.run.run_id
    stored = sim.operator.store.fetch_telemetry(run_id, 0, 1e9)
    assert len(stored["alpha"]) == len(snapshots) == sim.operator.stored
    assert len(sim.operator.store.fetch_anomalies(run_id)) == sim.operator.alerts_total
    # the UI gets a forecast band to draw against the observed signal
    assert {f.signal for f in snapshots[-1].drones[0].forecasts} >= {"avg_cn0", "sat_count"}


def test_spoofing_is_detected_as_spoofing_only_on_the_captured_drone():
    sim, snapshots = run("spoofing")
    by_drone = {}
    for alert in sim.operator.alerts:
        by_drone.setdefault(alert.drone_id, []).append(alert)
    assert set(by_drone) == {"alpha"}  # bravo flies clear of the spoofer
    assert {a.kind for a in by_drone["alpha"]} == {"spoofing_suspected"}
    captured = next(
        s.ts
        for s in snapshots
        if (i := s.drones[0].interference) and i.spoof and i.spoof.capture > 0
    )
    assert 0 <= min(a.ts for a in by_drone["alpha"]) - captured <= 30
    # the fix looked healthy the whole time: only the forecast comparison gives it away
    assert all(s.drones[0].telemetry.fix_valid for s in snapshots[1:])


def test_no_alerts_on_a_clean_flight():
    scenario = load_scenario(SCENARIOS / "fleet.toml")
    scenario.jammers = []
    scenario.operator.store = "memory"
    scenario.operator.detector = {"fallback_naive": False}
    sim = Simulation(scenario)
    while not sim.finished:
        sim.step()
    assert sim.operator.alerts_total == 0
