from __future__ import annotations

import hashlib
import itertools
import json
import statistics

import numpy as np
import pytest
from gnss_sim import GnssSim, SyntheticSource
from gnss_sim.sim import SPOOF_JITTER_DB, SPOOF_TAKEOVER_CAPTURE
from jammer_sim import JammerSim
from sim_core import (
    BandInterference,
    DroneState,
    GnssConfig,
    GnssEpoch,
    InProcessBus,
    Interference,
    JammerConfig,
    SatObs,
    SpoofEffect,
    Topics,
    physics,
)

CFG = GnssConfig()
FAKE = CFG.cn0_mean_dbhz + 4.0


class FixedSource:
    def __init__(self, levels: dict[str, float | None]) -> None:
        self.levels = levels

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        return [
            SatObs(sat_id=s, system=s[0], cn0_dbhz=v, tracked=v is not None)
            for s, v in self.levels.items()
        ]


def _gnss(source, cfg=CFG, seed=0):
    bus = InProcessBus()
    sim = GnssSim(cfg, bus, source, seed=seed)
    published: list[GnssEpoch] = []
    bus.subscribe(Topics.gnss("*"), lambda _t, m: published.append(m))
    return bus, sim, published


def _spoof(capture=1.0, ox=0.0, oy=300.0, cn0=FAKE):
    return SpoofEffect(spoofer_id="s", capture=capture, offset_x=ox, offset_y=oy, cn0_dbhz=cn0)


def _tick(bus, sim, ts, x=0.0, y=0.0, spoof=None, js=(), drone_id="d1"):
    bus.publish(Topics.state(drone_id), DroneState(ts=ts, drone_id=drone_id, x=x, y=y))
    bands = [BandInterference(band="L1", j_s_db=v, jammer_id=f"j{i}") for i, v in enumerate(js)]
    bus.publish(
        Topics.interference(drone_id),
        Interference(ts=ts, drone_id=drone_id, bands=bands, spoof=spoof),
    )
    (ep,) = [e for e in sim.step(ts) if e.drone_id == drone_id]
    return ep


def _cn0s(ep):
    return [s.cn0_dbhz for s in ep.sats if s.tracked]


def test_full_capture_raises_mean_and_collapses_spread():
    src = SyntheticSource(CFG, seed=3)
    bus, sim, _ = _gnss(src, seed=3)
    clean_means, clean_stds, means, stds = [], [], [], []
    for t in range(200):
        ep_clean = _tick(bus, sim, float(t))
        clean_means.append(np.mean(_cn0s(ep_clean)))
        clean_stds.append(np.std(_cn0s(ep_clean)))
    for t in range(200, 400):
        ep = _tick(bus, sim, float(t), spoof=_spoof())
        means.append(np.mean(_cn0s(ep)))
        stds.append(np.std(_cn0s(ep)))
    assert np.mean(clean_stds) > 2.0
    assert np.mean(means) - np.mean(clean_means) == pytest.approx(4.0, abs=0.3)
    assert np.mean(stds) == pytest.approx(SPOOF_JITTER_DB, rel=0.25)
    assert np.mean(means) == pytest.approx(FAKE, abs=0.05)


def test_partial_capture_blends():
    bus, sim, _ = _gnss(FixedSource({"G01": 30.0, "G02": 40.0, "G03": 35.0, "G04": 38.0}))
    ep = _tick(bus, sim, 0.0, spoof=_spoof(capture=0.25))
    for got, clean in zip(_cn0s(ep), [30.0, 40.0, 35.0, 38.0], strict=True):
        assert got == pytest.approx(0.75 * clean + 0.25 * FAKE, abs=4 * 0.25 * SPOOF_JITTER_DB)


def test_sat_count_healthy_fix_valid_and_position_displaced():
    src = SyntheticSource(CFG, seed=1)
    bus, sim, _ = _gnss(src, seed=1)
    dx, dy = [], []
    for t in range(500):
        ep = _tick(bus, sim, float(t), 100.0, 200.0, spoof=_spoof(ox=-50.0, oy=300.0))
        assert ep.fix_valid and len(_cn0s(ep)) == CFG.n_sats
        dx.append(ep.x - 100.0)
        dy.append(ep.y - 200.0)
    assert np.mean(dx) == pytest.approx(-50.0, abs=0.3)
    assert np.mean(dy) == pytest.approx(300.0, abs=0.3)
    # no noise inflation: the fake signals are clean
    assert np.std(dx) == pytest.approx(CFG.pos_noise_m, rel=0.1)
    assert np.std(dy) == pytest.approx(CFG.pos_noise_m, rel=0.1)


def test_position_offset_scales_with_capture_and_noise_matches_unspoofed():
    src = FixedSource({f"G{i:02d}": 39.5 for i in range(10)})
    bus_a, a, _ = _gnss(src, seed=9)
    bus_b, b, _ = _gnss(src, seed=9)
    for t, cap in enumerate([0.1, 0.5, 0.8, 1.0]):
        plain = _tick(bus_a, a, float(t), 10.0, 20.0)
        spoofed = _tick(bus_b, b, float(t), 10.0, 20.0, spoof=_spoof(capture=cap, ox=40, oy=-80))
        # same noise draw, same (nominal) sigma: only the offset differs
        assert spoofed.x - plain.x == pytest.approx(cap * 40)
        assert spoofed.y - plain.y == pytest.approx(cap * -80)


def test_untracked_sats_taken_over_at_high_capture():
    levels = {"G01": 40.0, "G02": 40.0, "G03": 40.0, "E01": None, "E02": None}
    bus, sim, _ = _gnss(FixedSource(levels))
    low = _tick(bus, sim, 0.0, spoof=_spoof(capture=SPOOF_TAKEOVER_CAPTURE - 0.01))
    assert [s.tracked for s in low.sats] == [True] * 3 + [False] * 2
    assert not low.fix_valid  # 3 satellites only
    high = _tick(bus, sim, 1.0, spoof=_spoof(capture=SPOOF_TAKEOVER_CAPTURE))
    assert all(s.tracked for s in high.sats) and high.fix_valid
    for s in high.sats[3:]:
        assert s.cn0_dbhz == pytest.approx(FAKE, abs=5 * SPOOF_JITTER_DB)


def test_spoof_and_moderate_jamming():
    bus, sim, _ = _gnss(FixedSource({f"G{i:02d}": 39.5 for i in range(8)}))
    js = 40.0
    ep = _tick(bus, sim, 0.0, spoof=_spoof(), js=[js])
    expected = physics.effective_cn0(FAKE, js)
    assert expected < FAKE - 1.0
    assert all(c == pytest.approx(expected, abs=0.5) for c in _cn0s(ep))
    assert ep.fix_valid


def test_strong_jamming_still_kills_the_fix_under_spoofing():
    src = SyntheticSource(CFG, seed=2)
    bus, sim, _ = _gnss(src, seed=2)
    ep = _tick(bus, sim, 0.0, spoof=_spoof(), js=[100.0])
    assert not ep.fix_valid and ep.x is None and not any(s.tracked for s in ep.sats)
    # re-acquisition still applies after the jamming stops
    ep = _tick(bus, sim, 1.0, spoof=_spoof())
    assert not ep.fix_valid


def test_zero_capture_and_no_spoof_are_identical():
    def run(spoof):
        bus, sim, _ = _gnss(SyntheticSource(CFG, seed=4), seed=4)
        return [_tick(bus, sim, float(t), 5.0, 6.0, spoof=spoof, js=[30.0]) for t in range(50)]

    assert run(_spoof(capture=0.0)) == run(None)


def test_spoof_deterministic_and_per_drone_jitter():
    def run(seed):
        bus, sim, _ = _gnss(SyntheticSource(CFG, seed=seed), seed=seed)
        out = []
        for t in range(30):
            for d in ("a", "b"):
                ep = _tick(bus, sim, float(t), spoof=_spoof(capture=0.7), drone_id=d)
                out.append((d, ep.x, ep.y, tuple(_cn0s(ep))))
        return out

    r1 = run(5)
    assert r1 == run(5)
    assert r1 != run(6)
    a = [c for d, *_, c in r1 if d == "a"]
    b = [c for d, *_, c in r1 if d == "b"]
    assert a != b


def test_stale_spoof_ignored():
    bus, sim, _ = _gnss(FixedSource({f"G{i:02d}": 40.0 for i in range(6)}))
    bus.publish(
        Topics.interference("d1"), Interference(ts=0.0, drone_id="d1", spoof=_spoof(capture=1.0))
    )
    bus.publish(Topics.state("d1"), DroneState(ts=1.0, drone_id="d1", x=0.0, y=0.0))
    (ep,) = sim.step(1.0)
    assert all(c == 40.0 for c in _cn0s(ep)) and abs(ep.y) < 20


# Digest of a jammed pass computed with the GNSS Sim BEFORE spoofing was added. Without a
# spoofer the output must stay identical, bit for bit (rounded to 1e-6 for the digest).
PRE_SPOOFING_DIGEST = "0dd7226e1ccb5f298a459b2c5f310c9b43bbd4b323dc1c938dd862066c1b2020"


def test_no_spoof_output_unchanged_from_pre_spoofing_behaviour():
    cfg = GnssConfig()
    bus = InProcessBus()
    jam = JammerConfig(id="j", x=0.0, y=0.0, deny_radius_m=600, path_loss_exponent=3)
    jammer = JammerSim([jam], bus, gnss=cfg)
    gnss = GnssSim(cfg, bus, SyntheticSource(cfg, seed=7), seed=7)
    rows = []
    for t in range(0, 400, 2):
        ts = float(t)
        bus.publish(
            Topics.state("d1"), DroneState(ts=ts, drone_id="d1", x=-2000.0 + 10.0 * t, y=50.0)
        )
        jammer.step(ts)
        for ep in gnss.step(ts):
            rows.append(
                [
                    ep.ts,
                    ep.fix_valid,
                    None if ep.x is None else round(ep.x, 6),
                    None if ep.y is None else round(ep.y, 6),
                    [
                        [s.sat_id, s.tracked, None if s.cn0_dbhz is None else round(s.cn0_dbhz, 6)]
                        for s in ep.sats
                    ],
                ]
            )
    digest = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    assert digest == PRE_SPOOFING_DIGEST


def test_end_to_end_jammer_sim_spoofer_and_gnss():
    from sim_core import SpooferConfig

    cfg = GnssConfig()
    bus = InProcessBus()
    spf = SpooferConfig(id="s", x=0, y=0, radius_m=800, offset_y_m=200, drift_mps=4)
    jammer = JammerSim([], bus, gnss=cfg, spoofers=[spf])
    gnss = GnssSim(cfg, bus, SyntheticSource(cfg, seed=8), seed=8)
    errs, stds = [], []
    for t in range(320):  # enters the radius at t=70, leaves at t=230
        ts = float(t)
        x = -1500.0 + 10.0 * t
        bus.publish(Topics.state("d1"), DroneState(ts=ts, drone_id="d1", x=x, y=0.0))
        jammer.step(ts)
        (ep,) = gnss.step(ts)
        assert ep.fix_valid
        errs.append(ep.y)
        stds.append(statistics.pstdev(_cn0s(ep)))
    # reported y error: ~0 before capture, walks up smoothly, back to ~0 after release
    assert max(abs(e) for e in errs[:60]) < 10
    assert max(errs) > 150
    assert max(abs(b - a) for a, b in itertools.pairwise(errs)) < 60
    assert max(abs(e) for e in errs[-20:]) < 10
    assert min(stds) < 0.3 and stds[0] > 2.0
