from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from gnss_sim import GnssSim, SyntheticSource
from gnss_sim.sim import REACQ_MAX_S, REACQ_MIN_S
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
    Topics,
    physics,
)


class FixedSource:
    """Every satellite at a fixed C/N0, same for every drone and second."""

    def __init__(self, levels: dict[str, float | None]) -> None:
        self.levels = levels

    def clean_sats(self, drone_id: str, ts: float) -> list[SatObs]:
        return [
            SatObs(sat_id=s, system=s[0], cn0_dbhz=v, tracked=v is not None)
            for s, v in self.levels.items()
        ]


def _state(bus, ts, x=0.0, y=0.0, drone_id="d1"):
    bus.publish(Topics.state(drone_id), DroneState(ts=ts, drone_id=drone_id, x=x, y=y))


def _interf(bus, ts, js_list, drone_id="d1", band="L1"):
    bands = [
        BandInterference(band=band, j_s_db=v, jammer_id=f"j{i}") for i, v in enumerate(js_list)
    ]
    bus.publish(Topics.interference(drone_id), Interference(ts=ts, drone_id=drone_id, bands=bands))


def _gnss(source, cfg=None, seed=0):
    bus = InProcessBus()
    sim = GnssSim(cfg or GnssConfig(), bus, source, seed=seed)
    published: list[GnssEpoch] = []
    bus.subscribe(Topics.gnss("*"), lambda _t, m: published.append(m))
    return bus, sim, published


def test_no_interference_equals_clean_and_publishes():
    src = SyntheticSource(GnssConfig(), seed=2)
    bus, sim, published = _gnss(src, seed=2)
    _state(bus, 0.0, 100.0, 200.0)
    (ep,) = sim.step(0.0)
    assert published == [ep]
    assert ep.sats == src.clean_sats("d1", 0.0)
    assert ep.fix_valid and abs(ep.x - 100) < 10 and abs(ep.y - 200) < 10


def test_only_current_states_and_stale_interference_ignored():
    bus, sim, _ = _gnss(FixedSource({f"G{i:02d}": 40.0 for i in range(6)}))
    _state(bus, 0.0, drone_id="old")
    _interf(bus, 0.0, [80.0])  # stale for ts=1
    _state(bus, 1.0)
    (ep,) = sim.step(1.0)
    assert ep.drone_id == "d1"
    assert all(s.cn0_dbhz == 40.0 for s in ep.sats)


def test_combined_interference_and_band_filter():
    bus, sim, _ = _gnss(FixedSource({f"G{i:02d}": 40.0 for i in range(6)}))
    _state(bus, 0.0)
    # an L5 jammer must not touch L1 satellites
    bus.publish(
        Topics.interference("d1"),
        Interference(
            ts=0.0,
            drone_id="d1",
            bands=[
                BandInterference(band="L1", j_s_db=30.0, jammer_id="a"),
                BandInterference(band="L1", j_s_db=30.0, jammer_id="b"),
                BandInterference(band="L5", j_s_db=120.0, jammer_id="c"),
            ],
        ),
    )
    (ep,) = sim.step(0.0)
    expected = physics.effective_cn0(40.0, physics.combine_db([30.0, 30.0]))
    assert expected > 20.0 and expected < 30.0
    assert all(s.cn0_dbhz == pytest.approx(expected) for s in ep.sats)


def test_threshold_loss_fix_and_source_untracked():
    levels = {"G01": 40.0, "G02": 40.0, "G03": 40.0, "G04": 30.0, "E01": None}
    cfg = GnssConfig(min_sats_for_fix=4)
    bus, sim, _ = _gnss(FixedSource(levels), cfg)
    _state(bus, 0.0)
    (ep,) = sim.step(0.0)
    assert ep.fix_valid and [s.tracked for s in ep.sats] == [True] * 4 + [False]
    # J/S that keeps 40 dB-Hz at 20.2 but pulls 30 dB-Hz just below 20
    js = physics.j_s_for_cn0(20.2, 40.0)
    assert physics.effective_cn0(30.0, js) < 20.0
    _state(bus, 1.0)
    _interf(bus, 1.0, [js])
    (ep,) = sim.step(1.0)
    g4 = ep.sats[3]
    assert g4.tracked is False and g4.cn0_dbhz is None
    assert not ep.fix_valid and ep.x is None and ep.y is None
    assert ep.sats[4].tracked is False and ep.sats[4].cn0_dbhz is None


def test_reacquisition_delay():
    bus, sim, _ = _gnss(FixedSource({"G01": 40.0}), seed=3)
    delay = sim.reacq_delay("d1", "G01")
    assert REACQ_MIN_S <= delay <= REACQ_MAX_S
    tracked = []
    for t in range(30):
        _state(bus, float(t))
        if 5 <= t < 10:
            _interf(bus, float(t), [100.0])
        (ep,) = sim.step(float(t))
        tracked.append(ep.sats[0].tracked)
    assert tracked[:5] == [True] * 5
    assert tracked[5 : 10 + delay] == [False] * (5 + delay)
    assert all(tracked[10 + delay :])


def test_reacq_delay_deterministic_and_varied():
    _, a, _ = _gnss(FixedSource({}), seed=1)
    _, b, _ = _gnss(FixedSource({}), seed=1)
    pairs = [(d, s) for d in ("a", "b", "c") for s in ("G01", "G02", "E05", "E07")]
    da = [a.reacq_delay(*p) for p in pairs]
    assert da == [b.reacq_delay(*p) for p in pairs]
    assert len(set(da)) > 1


def test_position_noise_deterministic_and_per_drone():
    def run(seed):
        bus, sim, _ = _gnss(SyntheticSource(GnssConfig(), seed=seed), seed=seed)
        out = []
        for t in range(20):
            _state(bus, float(t), drone_id="a")
            _state(bus, float(t), drone_id="b")
            out.extend((e.drone_id, e.x, e.y) for e in sim.step(float(t)))
        return out

    r1, r2 = run(4), run(4)
    assert r1 == r2
    ax = [x for d, x, _ in r1 if d == "a"]
    bx = [x for d, x, _ in r1 if d == "b"]
    assert ax != bx
    assert run(5) != r1


def test_position_noise_std_and_inflation():
    cfg = GnssConfig(pos_noise_m=2.0)
    many = FixedSource({f"G{i:02d}": cfg.cn0_mean_dbhz for i in range(12)})
    bus, sim, _ = _gnss(many, cfg)
    xs = []
    for t in range(2000):
        _state(bus, float(t))
        xs.append(sim.step(float(t))[0].x)
    assert np.std(xs) == pytest.approx(2.0, rel=0.1)
    s_nom = sim._pos_sigma(12, cfg.cn0_mean_dbhz)
    assert s_nom == pytest.approx(2.0)
    assert sim._pos_sigma(4, cfg.cn0_mean_dbhz) == pytest.approx(2.0 * math.sqrt(2))
    sigmas = [sim._pos_sigma(n, c) for n, c in [(12, 39.5), (8, 35), (6, 33), (4, 28), (4, 20)]]
    assert sigmas == sorted(sigmas)
    assert sigmas[-1] <= 5 * 2.0


# ---- end to end: JammerSim + GnssSim --------------------------------------
def test_end_to_end_drone_passes_jammer():
    cfg = GnssConfig()
    seed = 42
    bus = InProcessBus()
    jam = JammerConfig(id="j", x=0.0, y=0.0, deny_radius_m=600, path_loss_exponent=3)
    jammer = JammerSim([jam], bus, gnss=cfg)
    src = SyntheticSource(cfg, seed=seed)
    gnss = GnssSim(cfg, bus, src, seed=seed)
    deny = jammer.info(0.0)[0].deny_radius_m
    assert deny == pytest.approx(600, rel=1e-6)

    speed = 10.0
    rows = []  # (ts, x, dist, epoch)
    far_epochs = []  # a second drone 100 km from the jammer
    for t in range(501):
        ts = float(t)
        x = -2500.0 + speed * t
        _state(bus, ts, x, 50.0)
        _state(bus, ts, 100_000.0, 0.0, drone_id="far")
        jammer.step(ts)
        eps = {e.drone_id: e for e in gnss.step(ts)}
        rows.append((ts, x, math.hypot(x, 50.0), eps["d1"]))
        far_epochs.append(eps["far"])

    def avg(ep):
        v = [s.cn0_dbhz for s in ep.sats if s.tracked]
        return sum(v) / len(v) if v else None

    # far from the jammer: the epoch equals the clean signal
    for ep in far_epochs:
        assert ep.fix_valid
        for got, ref in zip(ep.sats, src.clean_sats("far", ep.ts), strict=True):
            assert got.tracked and got.cn0_dbhz == pytest.approx(ref.cn0_dbhz, abs=0.01)
    first = rows[0]
    clean = src.clean_sats("d1", 0.0)
    assert first[3].fix_valid and all(s.tracked for s in first[3].sats)

    # approaching: avg C/N0 falls
    approach = [avg(r[3]) for r in rows if 2500 >= r[2] >= 1200 and r[1] < 0]
    assert approach[0] - approach[-1] > 3.0
    assert all(b <= a + 0.5 for a, b in itertools.pairwise(approach))

    # inside the deny radius around closest approach: everything is lost
    closest = min(rows, key=lambda r: r[2])
    assert closest[2] < deny
    assert not any(s.tracked for s in closest[3].sats)
    assert not closest[3].fix_valid and closest[3].x is None
    # fix is only lost inside (or, with re-acquisition delay, just past) the deny radius
    lost = [r for r in rows if not r[3].fix_valid]
    assert lost and all(r[2] < deny + speed * REACQ_MAX_S for r in lost)
    assert any(r[2] < deny for r in lost)

    # recovered after leaving, with the re-acquisition delay
    last = rows[-1][3]
    assert last.fix_valid and all(s.tracked for s in last.sats)
    assert avg(last) == pytest.approx(avg(first[3]), abs=1.5)
    for sat in clean:
        sid = sat.sat_id
        exit_rows = [r for r in rows if r[1] > 0]
        # first second (leaving) where the sat's effective C/N0 is back above threshold
        above = None
        for r in exit_rows:
            ref = next(s for s in src.clean_sats("d1", r[0]) if s.sat_id == sid).cn0_dbhz
            js = physics.j_s_db(jammer.info(0.0)[0].power_w, r[2], 3)
            if physics.effective_cn0(ref, js) >= cfg.tracking_threshold_dbhz:
                above = r[0]
                break
        tracked_at = next(
            r[0] for r in exit_rows if next(s for s in r[3].sats if s.sat_id == sid).tracked
        )
        assert tracked_at - above == gnss.reacq_delay("d1", sid)
