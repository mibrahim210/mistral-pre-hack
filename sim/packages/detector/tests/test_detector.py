"""Detector tests: fast unit tests with the naive and a fake forecaster, plus a few with the real
Timestral-5M checkpoint (skipped when it or the ``timestral`` package is missing)."""

from __future__ import annotations

import importlib.util
import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from detector import (
    DetectionResult,
    Detector,
    DetectorConfig,
    NaiveForecaster,
    TimestralBackend,
    make_forecaster,
    resolve_model,
)
from detector._series import build_grid
from detector.detector import _exceedance, _sustained
from sim_core import Telemetry

Value = float | None | Callable[[float], float | None]


def _at(v: Value, t: float) -> float | None:
    return v(t) if callable(v) else v


def track(
    n: int,
    avg: Value = 39.5,
    std: Value = 2.2,
    sats: Value = 22,
    noise: float = 0.3,
    speed: float = 15.0,
    pos_noise: float = 1.0,
    offset: Callable[[float], tuple[float, float]] | None = None,
    mode: Callable[[float], str] | None = None,
    drone_id: str = "d1",
    seed: int = 0,
    times: np.ndarray | None = None,
) -> list[Telemetry]:
    """Telemetry for a drone flying east at ``speed``; values may be constants or functions of t."""
    rng = np.random.default_rng(seed)
    ts = np.arange(n, dtype=float) if times is None else times
    out = []
    for t in ts:
        a, s, k = _at(avg, t), _at(std, t), _at(sats, t)
        dx, dy = offset(t) if offset else (0.0, 0.0)
        out.append(
            Telemetry(
                ts=float(t),
                drone_id=drone_id,
                x=100.0 + speed * t + dx + rng.normal(0, pos_noise),
                y=2000.0 + dy + rng.normal(0, pos_noise),
                fix_valid=True,
                mode=mode(t) if mode else "MISSION",
                avg_cn0=None if a is None else a + rng.normal(0, noise),
                cn0_std=None if s is None else max(0.0, s + rng.normal(0, noise / 3)),
                sat_count=0 if k is None else int(k),
            )
        )
    return out


def spoofed_track(n: int = 300, onset: int = 200, seed: int = 0, drone_id: str = "d1"):
    """Walk-away spoof: from ``onset`` the position drifts at 3 m/s, C/N0 rises 4 dB over 5 s
    and the spread between satellites collapses to 0.1 dB."""
    return track(
        n,
        avg=lambda t: 39.5 + (4.0 * min(1.0, (t - onset + 1) / 5.0) if t >= onset else 0.0),
        std=lambda t: 0.1 if t >= onset else 2.2,
        offset=lambda t: (
            (3.0 * (t - onset) * math.cos(0.8), 3.0 * (t - onset) * math.sin(0.8))
            if t >= onset
            else (0.0, 0.0)
        ),
        seed=seed,
        drone_id=drone_id,
    )


def run(det: Detector, tel: list[Telemetry], t0: int, t1: int, every: int = 1):
    """Call ``check`` from t0 to t1 (inclusive); returns {t: DetectionResult} for the one drone."""
    drone = tel[0].drone_id
    window = det.config.context_s + det.config.horizon_s + 10
    out = {}
    for now in range(t0, t1 + 1, every):
        hist = [x for x in tel if now - window <= x.ts <= now]
        out[now] = det.check({drone: hist}, float(now))[drone]
    return out


def first_raise(results: dict) -> tuple[int, list] | None:
    for t, r in sorted(results.items()):
        if r.anomalies:
            return t, r.anomalies
    return None


class FlatForecaster:
    """Median of the last 32 observed context values, plus or minus ``half_width``, held flat.
    Records every call."""

    name = "flat"

    def __init__(self, half_width: float = 1.0) -> None:
        self.half_width = half_width
        self.calls: list[tuple[int, ...]] = []

    def forecast(self, contexts, horizon, quantiles):
        self.calls.append(tuple(contexts.shape))
        out = np.full((contexts.shape[0], horizon, len(quantiles)), np.nan)
        for b, row in enumerate(contexts):
            v = row[~np.isnan(row)][-32:]
            if v.size == 0:
                continue
            med = float(np.median(v))
            for k, q in enumerate(quantiles):
                out[b, :, k] = med + (q - 0.5) * 2 * self.half_width
        return out


def naive(**cfg) -> Detector:
    return Detector({"forecaster": "naive", **cfg})


def flat(half_width: float = 1.0, **cfg) -> tuple[Detector, FlatForecaster]:
    fc = FlatForecaster(half_width)
    return Detector({"forecaster": "naive", **cfg}, forecaster=fc), fc


# --------------------------------------------------------------------------- scoring


def test_exceedance_in_band_widths_with_floor():
    lo, hi = np.full(4, 39.0), np.full(4, 40.0)
    obs = np.array([39.5, 41.0, 37.0, np.nan])
    e = _exceedance(obs, lo, hi, floor=0.5)
    assert e[0] == 0.0
    assert e[1] == pytest.approx(1.0)  # one width above hi
    assert e[2] == pytest.approx(-2.0)  # two widths below lo
    assert np.isnan(e[3])
    # a razor-thin band is floored
    thin = _exceedance(np.array([22.0, 20.0]), np.full(2, 22.0), np.full(2, 22.0), floor=2.0)
    assert list(thin) == [0.0, pytest.approx(-1.0)]
    # the context range widens the edges
    wide = _exceedance(np.array([41.0]), np.full(1, 39.0), np.full(1, 40.0), 0.5, (38.0, 41.5))
    assert wide[0] == 0.0


def test_sustained_ignores_blips_and_mixed_sides():
    e = np.zeros(32)
    e[-1] = 5.0  # one-sample blip
    assert _sustained(e, 4) == 0.0
    e[-4:] = [2.0, 1.5, 3.0, 1.2]
    assert _sustained(e, 4) == pytest.approx(1.2)
    e[-4:] = [-2.0, -1.5, -3.0, -1.2]
    assert _sustained(e, 4) == pytest.approx(-1.2)
    e[-4:] = [2.0, -1.5, 3.0, 1.2]
    assert _sustained(e, 4) == 0.0
    e = np.full(32, np.nan)
    assert _sustained(e, 4) == 0.0


def test_score_is_in_band_widths():
    det, _ = flat(half_width=1.0)  # band 39.5 +- 0.98
    tel = track(200, avg=lambda t: 39.5 if t < 190 else 39.5 + 0.98 + 2 * 1.96, noise=0.0)
    res = det.check({"d1": tel}, 199.0)["d1"]
    (a,) = [a for a in res.anomalies if a.signal == "avg_cn0"]
    assert a.score == pytest.approx(2.0, abs=0.01)
    assert a.kind == "spoofing_suspected"
    assert a.lo == pytest.approx(38.52, abs=0.01) and a.hi == pytest.approx(40.48, abs=0.01)
    assert "avg C/N0 44.4 dB-Hz, forecast 38.5 to 40.5 dB-Hz" in a.message


# --------------------------------------------------------------------------- kinds


def test_clean_signal_raises_nothing():
    det = naive()
    res = run(det, track(400, seed=3), 100, 399)
    assert not any(r.anomalies for r in res.values())


def test_power_drop_is_jamming():
    tel = track(260, avg=lambda t: 39.5 if t < 200 else 24.5)
    hit = first_raise(run(naive(), tel, 150, 259))
    assert hit is not None
    t, anomalies = hit
    assert 200 <= t <= 206
    assert {a.kind for a in anomalies} == {"jamming_suspected"}
    assert "signal weaker than expected" in anomalies[0].message


def test_no_satellites_is_signal_loss():
    tel = track(
        260,
        avg=lambda t: 39.5 if t < 200 else None,
        std=lambda t: 2.2 if t < 200 else None,
        sats=lambda t: 22 if t < 200 else 0,
    )
    hit = first_raise(run(naive(), tel, 150, 259))
    assert hit is not None
    t, anomalies = hit
    assert t <= 206
    kinds = {a.signal: a.kind for a in anomalies}
    assert kinds["sat_count"] == "signal_loss"
    assert "no satellites tracked" in anomalies[0].message


def test_satellites_dropping_is_jamming():
    tel = track(260, sats=lambda t: 22 if t < 200 else 12)
    _t, anomalies = first_raise(run(naive(), tel, 150, 259))
    assert {a.signal: a.kind for a in anomalies}["sat_count"] == "jamming_suspected"


def test_power_rise_is_spoofing():
    tel = track(260, avg=lambda t: 39.5 if t < 200 else 45.0)
    t, anomalies = first_raise(run(naive(), tel, 150, 259))
    assert t <= 206
    assert {a.signal: a.kind for a in anomalies}["avg_cn0"] == "spoofing_suspected"


def test_spread_collapse_with_healthy_power_is_spoofing():
    tel = track(260, std=lambda t: 2.2 if t < 200 else 0.1)
    _t, anomalies = first_raise(run(naive(), tel, 150, 259))
    (a,) = anomalies
    assert a.signal == "cn0_std" and a.kind == "spoofing_suspected"
    assert "suspiciously alike" in a.message


def test_spread_collapse_with_power_drop_is_jamming():
    tel = track(
        260,
        avg=lambda t: 39.5 if t < 200 else 25.0,
        std=lambda t: 2.2 if t < 200 else 0.1,
    )
    _, anomalies = first_raise(run(naive(), tel, 150, 259))
    assert {a.kind for a in anomalies} == {"jamming_suspected"}


def test_position_jump_with_healthy_signal_is_spoofing():
    tel = track(260, offset=lambda t: (0.0, 120.0) if t >= 200 else (0.0, 0.0))
    _, anomalies = first_raise(run(naive(), tel, 150, 259))
    assert {a.signal: a.kind for a in anomalies} == {"speed": "spoofing_suspected"}


def test_position_walk_is_spoofing_with_xy_and_held():
    """x/y are forecast as the residual to the recent constant-velocity track, and held against
    the clean track extrapolated."""
    tel = track(400, offset=lambda t: (0.0, 3.0 * (t - 200)) if t >= 200 else (0.0, 0.0))
    det = naive(signals=["avg_cn0", "cn0_std", "sat_count", "speed", "x", "y"], position_hold_s=300)
    res = run(det, tel, 150, 399)
    t, anomalies = first_raise(res)
    assert 200 <= t <= 215
    assert {a.signal: a.kind for a in anomalies} == {"y": "spoofing_suspected"}
    assert all(any(a.signal == "y" for a in res[k].anomalies) for k in range(t, 400))
    band = {f.signal: f for f in res[399].forecasts}["x"]
    assert band.median[-1] == pytest.approx(100.0 + 15.0 * 399, abs=10.0)  # the clean track


def test_more_satellites_is_generic_anomaly():
    tel = track(260, sats=lambda t: 22 if t < 200 else 30)
    _, anomalies = first_raise(run(naive(), tel, 150, 259))
    assert {a.signal: a.kind for a in anomalies} == {"sat_count": "anomaly"}


def test_motion_is_not_judged_outside_mission():
    tel = track(
        260,
        offset=lambda t: (-15.0 * (t - 200), 0.0) if t >= 200 else (0.0, 0.0),  # stops
        mode=lambda t: "MISSION" if t < 200 else "HOLD",
    )
    res = run(naive(), tel, 150, 259)
    assert not any(r.anomalies for r in res.values())
    assert all(f.signal != "speed" for f in res[259].forecasts)


# --------------------------------------------------------------------------- persistence


def test_persistence_ignores_short_blips():
    blip = track(260, avg=lambda t: 25.0 if 200 <= t < 202 else 39.5)
    assert first_raise(run(naive(), blip, 150, 259)) is None
    sustained = track(260, avg=lambda t: 25.0 if 200 <= t < 204 else 39.5)
    t, _ = first_raise(run(naive(), sustained, 150, 259))
    assert t == 203  # the 4th observation of the departure


def test_persistence_is_configurable():
    tel = track(260, avg=lambda t: 25.0 if 200 <= t < 204 else 39.5)
    assert first_raise(run(naive(persist_s=6), tel, 150, 259)) is None


# --------------------------------------------------------------------------- ongoing attacks


def test_anomaly_does_not_heal_while_the_attack_continues():
    """300 s of jamming: far longer than the horizon and longer than the context."""
    tel = track(620, avg=lambda t: 24.5 if 200 <= t < 500 else 39.5)
    det = naive()
    res = run(det, tel, 150, 499)
    raised = [t for t, r in res.items() if r.anomalies]
    assert raised[0] <= 205
    assert raised == list(range(raised[0], 500))  # every second until the end
    # while held, the band shown is the reference from before the attack
    band = {f.signal: f for f in res[450].forecasts}["avg_cn0"]
    assert min(band.lo) > 37.0
    assert band.issued_ts < 200
    # a detector without memory would have healed: the attack is now the context
    fresh = naive().check({"d1": [x for x in tel if 160 <= x.ts <= 499]}, 499.0)["d1"]
    assert not fresh.anomalies


def test_recovery_clears_and_does_not_realert():
    tel = track(620, avg=lambda t: 24.5 if 200 <= t < 300 else 39.5)
    det = naive()
    res = run(det, tel, 150, 619)
    raised = [t for t, r in res.items() if r.anomalies]
    assert raised[0] <= 205
    last = raised[-1]
    assert 300 <= last <= 300 + det.config.persist_s + 2
    assert all(not res[t].anomalies for t in range(last + 1, 620))  # no fresh alert after recovery
    assert not det._latches


def test_max_hold_accepts_the_new_level():
    tel = track(500, avg=lambda t: 24.5 if t >= 200 else 39.5)
    res = run(naive(max_hold_s=100), tel, 150, 499)
    assert res[250].anomalies
    assert not res[499].anomalies


def test_going_back_in_time_resets_state():
    tel = track(320, avg=lambda t: 24.5 if t >= 200 else 39.5)
    det = naive()
    run(det, tel, 150, 260)
    assert det._latches
    det.check({"d1": tel[:150]}, 149.0)
    assert not det._latches


# --------------------------------------------------------------------------- input handling


def test_too_little_history_gives_empty_result():
    det, fc = flat()
    cfg = det.config
    short = track(cfg.min_context_s + cfg.horizon_s - 5)
    res = det.check({"d1": short, "d2": []}, float(short[-1].ts))
    assert res["d1"] == DetectionResult() and res["d2"] == DetectionResult()
    assert fc.calls == []
    enough = track(cfg.min_context_s + cfg.horizon_s)
    assert det.check({"d1": enough}, float(enough[-1].ts))["d1"].forecasts


def test_gaps_and_nans_in_the_context():
    rng = np.random.default_rng(5)
    tel = [x for x in track(300, seed=5) if rng.random() > 0.15]  # 15 % of seconds missing
    for x in tel:
        if rng.random() < 0.1:
            x.avg_cn0 = None
    res = run(naive(), tel, 120, 299)
    assert not any(r.anomalies for r in res.values())
    assert {f.signal for f in res[299].forecasts} == {"avg_cn0", "cn0_std", "sat_count", "speed"}


def test_drone_with_all_nan_signal():
    tel = track(300, avg=None, std=None, sats=0)
    res = naive().check({"d1": tel}, 299.0)["d1"]
    assert not res.anomalies
    assert {f.signal for f in res.forecasts} == {"sat_count", "speed"}


def test_resampling_2hz_and_jittered_timestamps():
    rng = np.random.default_rng(1)
    times = np.arange(0, 260, 0.5) + rng.uniform(-0.1, 0.1, 520)
    tel = track(0, times=times, avg=lambda t: 39.5 if t < 200 else 24.5)
    grid = build_grid(tel, 199.0, 288, ["avg_cn0", "speed"], 5)
    assert grid.times[-1] == 199.0 and len(grid.times) == 288
    assert np.all(~np.isnan(grid.values["avg_cn0"][-200:]))
    assert np.nanmedian(grid.values["speed"]) == pytest.approx(15.0, abs=1.0)
    t, anomalies = first_raise(run(naive(), tel, 150, 259))
    assert 200 <= t <= 206 and anomalies[0].kind == "jamming_suspected"


def test_recovery_to_the_usual_level_is_not_an_anomaly():
    """A slowly approaching jammer the forecast follows (2.5 dB over 200 s), then switched off:
    C/N0 jumps back to the level the drone had before. That is a recovery, not spoofing."""

    def avg(t):
        return 39.5 - 2.5 * min(1.0, (t - 150) / 200) if 150 <= t < 600 else 39.5

    tel = track(700, avg=avg, noise=0.1)
    res = run(naive(), tel, 100, 699)
    assert not any(r.anomalies for r in res.values())
    # without the memory of the usual level, the jump back up looks like spoofing
    det = naive()
    det._usual_level = lambda drone_id, sig: None
    _, anomalies = first_raise(run(det, tel, 100, 699))
    assert anomalies[0].kind == "spoofing_suspected"


def test_resampling_half_hz_leaves_gaps():
    tel = track(0, times=np.arange(0, 300, 2.0))
    grid = build_grid(tel, 298.0, 288, ["avg_cn0", "speed"], 5)
    v = grid.values["avg_cn0"]
    assert np.isnan(v[-2]) and not np.isnan(v[-1])
    # short gaps are bridged before the speed is derived
    assert np.nanmedian(grid.values["speed"]) == pytest.approx(15.0, abs=1.0)
    res = naive().check({"d1": tel}, 298.0)["d1"]
    assert not res.anomalies and res.forecasts


def test_unknown_signal_is_rejected():
    with pytest.raises(ValueError, match="unknown signals"):
        Detector({"forecaster": "naive", "signals": ["avg_cn0", "bogus"]})


# --------------------------------------------------------------------------- output shape, batching


def test_forecast_band_shape_and_timing():
    det, _ = flat()
    tel = track(300)
    res = det.check({"d1": tel}, 299.0)["d1"]
    h = det.config.horizon_s
    assert len(res.forecasts) == 4
    for f in res.forecasts:
        assert f.drone_id == "d1"
        assert len(f.median) == len(f.lo) == len(f.hi) == h
        assert f.issued_ts == 299.0 - h
        assert f.start_ts == f.issued_ts + 1.0
        assert f.step_s == 1.0
        assert all(lo <= m <= hi for lo, m, hi in zip(f.lo, f.median, f.hi, strict=True))


def test_one_forecast_call_for_all_drones_and_signals():
    det, fc = flat()
    hist = {f"d{i}": track(300, drone_id=f"d{i}", seed=i) for i in range(3)}
    res = det.check(hist, 299.0)
    assert fc.calls == [(12, det.config.context_s)]
    assert all(len(r.forecasts) == 4 for r in res.values())
    assert det.forecast_calls == 1


def test_latched_drone_is_not_forecast():
    det, fc = flat(half_width=1.0)
    jammed = track(300, drone_id="j", avg=lambda t: 39.5 if t < 280 else 20.0, noise=0.0)
    clean = track(300, drone_id="c", seed=4)
    for now in range(285, 290):
        res = det.check(
            {"j": [x for x in jammed if x.ts <= now], "c": [x for x in clean if x.ts <= now]},
            float(now),
        )
    assert res["j"].anomalies and not res["c"].anomalies
    assert fc.calls[-1] == (4, det.config.context_s)  # only the clean drone


# --------------------------------------------------------------------------- forecasters, model


def test_naive_forecaster():
    ctx = np.vstack([39.5 + np.random.default_rng(0).normal(0, 0.3, 128), np.full(128, np.nan)])
    out = NaiveForecaster().forecast(ctx, 8, (0.01, 0.5, 0.99))
    assert out.shape == (2, 8, 3)
    assert out[0, 0, 1] == pytest.approx(39.5, abs=0.15)
    assert 1.0 < out[0, 0, 2] - out[0, 0, 0] < 2.0  # about +-2.3 sigma
    assert np.all(out[0, 0] == out[0, -1])  # held flat
    assert np.all(np.isnan(out[1]))


def test_resolve_model_order(tmp_path, monkeypatch):
    monkeypatch.delenv("TIMESTRAL_MODEL", raising=False)
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    monkeypatch.chdir(deep)
    assert resolve_model() == "mistralai/Timestral-5M"
    local = tmp_path / "models" / "Timestral-5M"
    local.mkdir(parents=True)
    assert resolve_model() == str(local.resolve())
    monkeypatch.setenv("TIMESTRAL_MODEL", "/env/model")
    assert resolve_model() == "/env/model"
    assert resolve_model("/arg/model") == "/arg/model"


def test_make_forecaster_is_lazy():
    fc = make_forecaster(DetectorConfig(model="/does/not/exist"))
    assert isinstance(fc, TimestralBackend) and fc._model is None
    assert isinstance(make_forecaster(DetectorConfig(forecaster="naive")), NaiveForecaster)


def test_timestral_load_error_names_what_was_tried(tmp_path):
    bogus = tmp_path / "not_a_model.txt"  # a file, so nothing is ever downloaded
    bogus.write_text("x")
    fc = TimestralBackend(str(bogus))
    with pytest.raises(RuntimeError, match="TIMESTRAL_MODEL") as info:
        fc.forecast(np.zeros((1, 64)), 4, (0.1, 0.5, 0.9))
    assert str(bogus) in str(info.value)


def test_detector_falls_back_to_naive(tmp_path, caplog):
    bogus = tmp_path / "not_a_model.txt"
    bogus.write_text("x")
    det = Detector({"model": str(bogus)})
    res = det.check({"d1": track(300)}, 299.0)["d1"]
    assert res.forecasts and isinstance(det.forecaster, NaiveForecaster)
    assert "falling back" in caplog.text
    strict = Detector({"model": str(bogus), "fallback_naive": False})
    with pytest.raises(RuntimeError):
        strict.check({"d1": track(300)}, 299.0)


# --------------------------------------------------------------------------- real Timestral-5M

MODEL_DIR = Path(__file__).resolve().parents[5] / "models" / "Timestral-5M"
needs_model = pytest.mark.skipif(
    importlib.util.find_spec("timestral") is None or not (MODEL_DIR / "config.json").is_file(),
    reason="timestral or the local models/Timestral-5M folder is missing",
)


@pytest.fixture(scope="module")
def backend():
    return TimestralBackend(str(MODEL_DIR))


def timestral(backend, **cfg) -> Detector:
    return Detector({"model": str(MODEL_DIR), **cfg}, forecaster=backend)


@needs_model
def test_timestral_clean_signal_no_anomaly(backend):
    tel = track(400, avg=lambda t: 39.5 + 0.6 * math.sin(t / 60), seed=11)
    res = run(timestral(backend), tel, 100, 399, every=3)
    assert not any(r.anomalies for r in res.values())


@needs_model
def test_timestral_15db_drop_is_jamming(backend):
    tel = track(320, avg=lambda t: 39.5 if t < 300 else 24.5, seed=12)
    hit = first_raise(run(timestral(backend), tel, 290, 319))
    assert hit is not None
    t, anomalies = hit
    assert 300 <= t <= 306
    assert {a.signal: a.kind for a in anomalies}["avg_cn0"] == "jamming_suspected"


@needs_model
def test_timestral_synthetic_spoof(backend):
    tel = spoofed_track(320, onset=300, seed=13)
    hit = first_raise(run(timestral(backend), tel, 290, 319))
    assert hit is not None
    t, anomalies = hit
    assert 300 <= t <= 308
    assert {a.kind for a in anomalies} == {"spoofing_suspected"}
