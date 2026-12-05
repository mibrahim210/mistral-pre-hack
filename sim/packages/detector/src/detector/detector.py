"""Forecast-versus-observed anomaly detection on drone GNSS telemetry.

At time ``now`` and for every drone and signal, the last ``horizon_s`` seconds are the observed
window. A forecaster (Timestral by default) is given the ``context_s`` seconds before that window
and forecasts ``horizon_s`` steps; the observations are then compared with the forecast band
(``band`` quantiles, 1 % to 99 % by default). All drones and signals go into one forecast call.

Score
    For every observed second, the signed distance outside the band in band widths:
    ``(obs - hi) / w`` above, ``(obs - lo) / w`` below, 0 inside, with
    ``w = max(hi - lo, min_width[signal])`` so a razor-thin band on a flat series does not
    explode. A signal's score is the smallest such distance over its last ``persist_s``
    observations, provided they all lie on the same side (else 0). A single-sample blip
    therefore scores 0; a departure sustained for ``persist_s`` seconds scores at least
    ``threshold`` (1 by default: one full band width beyond the band edge).

    Three guards keep clean data quiet: the band is narrowed to ``max_width_k`` robust
    deviations of the context (the model's extreme quantiles blow up on smooth ramps); its edges
    are widened to the context's own 1 %..99 % range (a level held minutes ago is not an
    anomaly); and a rise back to the drone's usual level (the highest clean-context median seen)
    counts as a recovery, e.g. a jammer switching off.

Kind (``AnomalyKind``)
    Weaker C/N0 than forecast, or satellites dropping: ``jamming_suspected``. No satellites at
    all while some were forecast: ``signal_loss``. Stronger C/N0 than forecast, a collapse of the
    spread between satellites while C/N0 is not low (all signals alike), or a speed/position
    departure while the signal looks healthy: ``spoofing_suspected``. Anything else: ``anomaly``.

Ongoing attacks (why an anomaly does not "heal")
    Once an attack has been running for ``horizon_s`` seconds it is inside the context, and the
    model would forecast the degraded level, so the anomaly would vanish while the attack goes
    on. The detector therefore *latches* a drone when it first raises an anomaly: it keeps,
    for every signal, a reference band taken from the forecast it had just made from the last
    clean context (flat for levels: median of the median, lowest ``lo``, highest ``hi`` over the
    horizon). While latched, the drone's signals are judged against that reference instead of a
    fresh forecast (no model call is made for it), using the median of the last ``persist_s``
    exceedances; a signal joins the report at ``threshold`` and leaves it below
    ``clear_threshold`` (hysteresis, so alerts do not flicker). The latch clears once no signal
    has been outside its reference for ``clear_s`` seconds. The attacked span is then masked
    (set to missing) in later contexts and observed windows of the level signals, so the model
    never learns the attack as the new normal and the recovery does not raise a fresh alert.

    For position ``x``/``y`` the reference is the clean constant-velocity track, extrapolated,
    for ``position_hold_s`` only (a straight line stops being a credible reference), and
    positions are never masked (they must be extrapolated from where the drone is).
    ``max_hold_s`` bounds the latch: past it the detector accepts the new level (the operator
    has had the alert for that long).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from statistics import NormalDist
from typing import Any, Literal, Protocol

import numpy as np
from pydantic import BaseModel, Field
from sim_core import Anomaly, ForecastBand, Telemetry
from sim_core.messages import AnomalyKind

from ._series import KNOWN_SIGNALS, MOTION_SIGNALS, Grid, build_grid

log = logging.getLogger(__name__)

HF_MODEL_ID = "mistralai/Timestral-5M"
LOCAL_MODEL_DIR = Path("models") / "Timestral-5M"
MODEL_ENV_VAR = "TIMESTRAL_MODEL"


def _default_min_width() -> dict[str, float]:
    return {
        "avg_cn0": 1.5,  # dB-Hz
        "cn0_std": 0.5,  # dB
        "sat_count": 2.0,  # satellites
        "speed": 2.0,  # m/s
        "x": 15.0,  # m
        "y": 15.0,  # m
    }


class DetectorConfig(BaseModel):
    forecaster: Literal["timestral", "naive"] = "timestral"
    model: str | None = None  # local folder or Hugging Face id; see resolve_model
    device: str = "cpu"
    context_s: int = 256  # history given to the model
    horizon_s: int = 32  # how far ahead it forecasts; the observed values over this span are judged
    min_context_s: int = 64  # no verdict before this much history exists
    band: tuple[float, float] = (0.01, 0.99)  # forecast quantiles forming the expected band
    signals: list[str] = Field(default_factory=lambda: ["avg_cn0", "cn0_std", "sat_count", "speed"])
    # --- scoring
    threshold: float = 1.0  # score (band widths outside the band) that raises an anomaly
    persist_s: int = 4  # the departure must hold for this many consecutive observations
    min_width: dict[str, float] = Field(default_factory=_default_min_width)  # band width floor
    min_valid_context_s: int = 32  # a signal needs this many observed context seconds
    # The model's extreme quantiles can blow up at long lead on very smooth trending series
    # (seen on the simulator: 1 %..99 % spanning -30..+75 dB-Hz). The band is narrowed around
    # the median to at most max_width_k robust standard deviations of the recent context
    # (and never below 2 x min_width). None disables it.
    max_width_k: float | None = 8.0
    # A level the signal itself held during the context is never an anomaly: the band edges are
    # widened to the context's [q, 1 - q] percentiles (not for x/y, which trend). This stops
    # e.g. a return to cruise speed after a turn being flagged when the model extrapolated the
    # slow-down. None disables it.
    context_range_q: float | None = 0.01
    position_trend_s: int = 60  # x/y: the model forecasts the residual to this velocity fit
    position_hold_s: float = 120.0  # x/y are held against the clean straight track this long
    speed_window_s: int = 5  # ground speed is the path length over this many seconds / them
    # --- holding an anomaly while the attack goes on (see the module docstring)
    clear_threshold: float = 0.5  # while latched, a signal counts as outside above this
    clear_s: int = 10  # seconds back inside every reference band before the latch clears
    max_hold_s: float | None = 1800.0  # past this the new level is accepted; None: never
    # --- forecaster
    symmetric_averaging: bool = True  # Timestral's clampsym averaging (two passes)
    fallback_naive: bool = True  # if Timestral cannot be loaded, log an error and go naive


class Forecaster(Protocol):
    name: str

    def forecast(
        self, contexts: np.ndarray, horizon: int, quantiles: tuple[float, ...]
    ) -> np.ndarray:
        """``contexts`` is ``(B, T)`` float with NaN for missing values.
        Returns ``(B, horizon, len(quantiles))``."""
        ...


class NaiveForecaster:
    """No model: median and spread of the recent context, held flat. For tests and fallback.

    The spread is the robust standard deviation (1.4826 x MAD) of the last ``window`` observed
    values; quantile ``q`` is ``median + sigma * z(q)`` with ``z`` the standard normal quantile.
    A row with no observed value forecasts NaN.
    """

    name = "naive"

    def __init__(self, window: int = 64) -> None:
        self.window = window

    def forecast(
        self, contexts: np.ndarray, horizon: int, quantiles: tuple[float, ...]
    ) -> np.ndarray:
        ctx = np.asarray(contexts, dtype=float)
        if ctx.ndim == 1:
            ctx = ctx[None]
        z = np.array([NormalDist().inv_cdf(q) for q in quantiles])
        out = np.full((ctx.shape[0], horizon, len(quantiles)), np.nan)
        for b, row in enumerate(ctx):
            v = row[~np.isnan(row)][-self.window :]
            if v.size == 0:
                continue
            med = float(np.median(v))
            sigma = 1.4826 * float(np.median(np.abs(v - med)))
            out[b] = med + sigma * z[None, :]
        return out


class TimestralBackend:
    """Wraps ``timestral.TimestralForecaster``. The model is loaded once, on first use."""

    def __init__(
        self, model: str | None = None, device: str = "cpu", symmetric_averaging: bool = True
    ) -> None:
        self.name = "timestral"
        self.model_arg = model
        self.device = device
        self.symmetric_averaging = symmetric_averaging
        self.model_path: str | None = None
        self._model: Any = None

    def load(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            from timestral import TimestralForecaster
        except ImportError as exc:
            raise RuntimeError(
                "the 'timestral' package cannot be imported; install it or use "
                f"forecaster='naive' ({exc})"
            ) from exc
        path = resolve_model(self.model_arg)
        try:
            self._model = TimestralForecaster.from_pretrained(path, device=self.device)
        except Exception as exc:
            raise RuntimeError(
                f"could not load the Timestral model {path!r} on {self.device!r}. Tried, in "
                f"order: argument model={self.model_arg!r}, ${MODEL_ENV_VAR}="
                f"{os.environ.get(MODEL_ENV_VAR)!r}, a {LOCAL_MODEL_DIR} folder above "
                f"{Path.cwd()}, then the Hugging Face id {HF_MODEL_ID!r}. Cause: {exc}"
            ) from exc
        self.model_path = path
        self.name = f"timestral:{Path(path).name}"
        return self._model

    def forecast(
        self, contexts: np.ndarray, horizon: int, quantiles: tuple[float, ...]
    ) -> np.ndarray:
        model = self.load()
        ctx = np.asarray(contexts, dtype=np.float32)
        if ctx.ndim == 1:
            ctx = ctx[None]
        out = np.full((ctx.shape[0], horizon, len(quantiles)), np.nan)
        keep = np.flatnonzero(~np.all(np.isnan(ctx), axis=1))
        if keep.size == 0:
            return out
        fc = model.forecast(
            ctx[keep],
            horizon,
            symmetric_averaging=self.symmetric_averaging,
            clip_nonnegative=False,  # relative positions are signed; the band floor handles 0
        )
        q = fc.quantiles[:, 0].detach().cpu().numpy().astype(float)  # (B, H, Q_model)
        out[keep] = _interp_quantiles(q, np.asarray(fc.quantile_levels, dtype=float), quantiles)
        return out


def _interp_quantiles(q: np.ndarray, levels: np.ndarray, wanted: tuple[float, ...]) -> np.ndarray:
    """Pick (or linearly interpolate between) the model's quantile levels."""
    cols = []
    for w in wanted:
        if w < levels[0] - 1e-9 or w > levels[-1] + 1e-9:
            raise ValueError(
                f"quantile {w} is outside the model's levels {levels[0]}..{levels[-1]}"
            )
        j = int(np.searchsorted(levels, w - 1e-9))
        if j < len(levels) and abs(levels[j] - w) < 1e-9:
            cols.append(q[..., j])
            continue
        lo, hi = levels[j - 1], levels[j]
        a = (w - lo) / (hi - lo)
        cols.append((1 - a) * q[..., j - 1] + a * q[..., j])
    return np.stack(cols, axis=-1)


def resolve_model(model: str | None = None) -> str:
    """Argument, else ``$TIMESTRAL_MODEL``, else a local ``models/Timestral-5M`` folder found
    walking up from the cwd, else the Hugging Face id ``mistralai/Timestral-5M``."""
    if model:
        return model
    env = os.environ.get(MODEL_ENV_VAR)
    if env:
        return env
    cwd = Path.cwd().resolve()
    for d in (cwd, *cwd.parents):
        cand = d / LOCAL_MODEL_DIR
        if cand.is_dir():
            return str(cand)
    return HF_MODEL_ID


def make_forecaster(config: DetectorConfig) -> Forecaster:
    if config.forecaster == "timestral":
        return TimestralBackend(config.model, config.device, config.symmetric_averaging)
    if config.forecaster == "naive":
        return NaiveForecaster()
    raise ValueError(f"unknown forecaster {config.forecaster!r}")


class DetectionResult(BaseModel):
    anomalies: list[Anomaly] = Field(default_factory=list)  # empty when all is as forecast
    forecasts: list[ForecastBand] = Field(default_factory=list)  # one per signal judged


# --------------------------------------------------------------------------- internals


@dataclass
class _Ref:
    """Reference band from the last clean forecast: flat for levels, a straight line (the
    clean constant-velocity track) for x/y. Values are at time ``t0``."""

    median: float
    lo: float
    hi: float
    level: float  # median of the clean context
    t0: float = 0.0
    slope: float = 0.0  # per second


@dataclass
class _Latch:
    since: float  # ts the anomaly was first raised
    onset: float  # estimated start of the departure
    issued_ts: float  # last observation of the clean context the references come from
    refs: dict[str, _Ref]
    kinds: dict[tuple[str, bool], AnomalyKind] = field(default_factory=dict)  # (signal, up)
    last_out: float = 0.0  # last ts a signal was still outside its reference
    listed: set[str] = field(default_factory=set)  # signals currently reported (hysteresis)


@dataclass
class _Judged:
    signal: str
    score: float  # signed: negative below the band
    e: np.ndarray  # (H,) signed exceedance per observed second, NaN where missing
    obs: np.ndarray  # (H,)
    lo: np.ndarray
    med: np.ndarray
    hi: np.ndarray
    last: int | None  # index of the latest observation used
    tail: np.ndarray  # the observations behind the score
    level: float  # median of the (clean) context, NaN if unknown


@dataclass
class _Row:
    drone_id: str
    signal: str
    context: np.ndarray
    offset: np.ndarray  # (H,) added back to the forecast: 0, or the position trend
    max_width: float  # inf when uncapped
    ctx_lo: float  # context percentile range (absolute units), NaN when not used
    ctx_hi: float
    level: float  # context median (absolute units)


_LABELS: dict[str, tuple[str, str, int]] = {
    "avg_cn0": ("avg C/N0", " dB-Hz", 1),
    "cn0_std": ("C/N0 spread between satellites", " dB", 2),
    "sat_count": ("satellites tracked", "", 0),
    "speed": ("ground speed", " m/s", 1),
    "x": ("reported x", " m", 0),
    "y": ("reported y", " m", 0),
}


def _reference(j: _Judged, t0: float) -> _Ref:
    if j.signal in ("x", "y"):
        n = len(j.med)
        slope = float(j.med[-1] - j.med[0]) / max(n - 1, 1)
        line = j.med[0] + slope * np.arange(n)
        m0 = float(j.med[0])
        return _Ref(
            m0, m0 + float(np.min(j.lo - line)), m0 + float(np.max(j.hi - line)), j.level, t0,
            slope,
        )  # fmt: skip
    return _Ref(float(np.median(j.med)), float(np.min(j.lo)), float(np.max(j.hi)), j.level)


def _detrend_position(ctx: np.ndarray, h: int, fit_s: int) -> tuple[np.ndarray, np.ndarray]:
    """Remove the constant-velocity trend fitted over the last ``fit_s`` observed seconds.

    Returns the residual context and the trend extended over the next ``h`` seconds. The model
    then forecasts the residual (a flat, noisy series it bands tightly) instead of a long ramp,
    on which its 1 %..99 % band at 32 s lead is hundreds of metres wide.
    """
    t = np.arange(ctx.size, dtype=float)
    ok = np.flatnonzero(~np.isnan(ctx))
    ok = ok[ok >= ctx.size - fit_s] if np.sum(ok >= ctx.size - fit_s) >= 2 else ok[-2:]
    if ok.size < 2:
        last = float(ctx[ok[-1]]) if ok.size else 0.0
        return ctx - last, np.full(h, last)
    slope, intercept = np.polyfit(t[ok], ctx[ok], 1)
    trend = intercept + slope * np.arange(ctx.size + h, dtype=float)
    return ctx - trend[: ctx.size], trend[ctx.size :]


def _exceedance(
    obs: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
    floor: float,
    ctx_range: tuple[float, float] = (np.nan, np.nan),
) -> np.ndarray:
    """Signed distance outside the band in band widths (width floored at ``floor``). The edges
    are first widened to ``ctx_range`` when it is given (not NaN)."""
    width = np.maximum(hi - lo, floor)
    if not np.isnan(ctx_range[0]):
        lo, hi = np.minimum(lo, ctx_range[0]), np.maximum(hi, ctx_range[1])
    with np.errstate(invalid="ignore"):
        e = np.where(obs > hi, (obs - hi) / width, np.where(obs < lo, (obs - lo) / width, 0.0))
    e[np.isnan(obs) | np.isnan(lo) | np.isnan(hi)] = np.nan
    return e


def _tail_index(e: np.ndarray, persist: int) -> np.ndarray:
    """Indices of the last ``persist`` observed seconds, all within the last ``2*persist``."""
    idx = np.flatnonzero(~np.isnan(e))
    idx = idx[idx >= len(e) - 2 * persist]
    return idx[-persist:] if idx.size >= persist else idx[:0]


def _sustained(e: np.ndarray, persist: int) -> float:
    """Smallest exceedance over the tail if it is all on one side, else 0. Signed."""
    idx = _tail_index(e, persist)
    if idx.size == 0:
        return 0.0
    t = e[idx]
    if np.all(t > 0):
        return float(t.min())
    if np.all(t < 0):
        return float(t.max())
    return 0.0


def _median_tail(e: np.ndarray, persist: int) -> float:
    idx = _tail_index(e, persist)
    return float(np.median(e[idx])) if idx.size else 0.0


class Detector:
    """Judges every drone's recent telemetry against a forecast. Stateful: it remembers which
    drones are latched on an ongoing anomaly (see the module docstring), so keep one instance
    per operator and call :meth:`check` with increasing ``now_ts``. Going back in time resets
    the state."""

    def __init__(
        self,
        config: DetectorConfig | dict[str, Any] | None = None,
        forecaster: Forecaster | None = None,
    ) -> None:
        if config is None:
            config = DetectorConfig()
        elif isinstance(config, dict):
            config = DetectorConfig.model_validate(config)
        unknown = [s for s in config.signals if s not in KNOWN_SIGNALS]
        if unknown:
            raise ValueError(f"unknown signals {unknown}; known: {', '.join(KNOWN_SIGNALS)}")
        if not 0.0 < config.band[0] < 0.5 < config.band[1] < 1.0:
            raise ValueError(f"band must be (lo, hi) quantiles around 0.5, got {config.band}")
        self.config = config
        self._explicit_forecaster = forecaster is not None
        self.forecaster: Forecaster = (
            forecaster if forecaster is not None else make_forecaster(config)
        )
        self._latches: dict[str, _Latch] = {}
        self._masks: dict[str, list[tuple[float, float]]] = {}
        # per drone and signal, the highest context median seen while all was as forecast
        self._usual: dict[str, dict[str, float]] = {}
        self._last_now: float | None = None
        self.forecast_calls = 0  # number of forecaster calls made, for monitoring and tests

    def reset(self) -> None:
        self._latches.clear()
        self._masks.clear()
        self._usual.clear()
        self._last_now = None

    # ------------------------------------------------------------------ public
    def check(
        self, histories: dict[str, list[Telemetry]], now_ts: float
    ) -> dict[str, DetectionResult]:
        """Judge every drone at ``now_ts``.

        ``histories`` maps drone id to its telemetry, oldest first, 1 Hz, possibly with gaps,
        ending at or just before ``now_ts``. For each drone and signal: forecast the last
        ``horizon_s`` seconds from the ``context_s`` seconds before them, then compare with what
        was actually observed there. A drone with too little history gets an empty result.
        """
        cfg = self.config
        if self._last_now is not None and now_ts < self._last_now - 1e-6:
            self.reset()
        self._last_now = now_ts
        h, c = cfg.horizon_s, cfg.context_s
        results: dict[str, DetectionResult] = {}
        grids: dict[str, Grid] = {}
        rows: list[_Row] = []

        for drone_id, history in histories.items():
            results[drone_id] = DetectionResult()
            grid = build_grid(history, now_ts, c + h, cfg.signals, cfg.speed_window_s)
            if grid.first_ts is None or now_ts - grid.first_ts < cfg.min_context_s + h - 1:
                continue
            self._apply_masks(drone_id, grid)
            grids[drone_id] = grid
            latch = self._latches.get(drone_id)
            held = now_ts - latch.since if latch is not None else 0.0
            if latch is not None and cfg.max_hold_s is not None and held > cfg.max_hold_s:
                log.info("%s: anomaly held %.0f s, accepting the new level", drone_id, held)
                del self._latches[drone_id]
                latch = None
            if latch is not None:
                continue
            motion_ok = self._motion_ok(grid, h)
            for sig in cfg.signals:
                if sig in MOTION_SIGNALS and not motion_ok:
                    continue
                ctx = grid.values[sig][:c].copy()
                valid = ~np.isnan(ctx)
                if valid.sum() < min(cfg.min_valid_context_s, cfg.min_context_s):
                    continue
                offset = np.zeros(h)
                level = float(np.median(ctx[valid]))
                if sig in ("x", "y"):
                    ctx, offset = _detrend_position(ctx, h, cfg.position_trend_s)
                ctx_lo, ctx_hi = self._context_range(sig, ctx)
                width = self._max_width(sig, ctx)
                rows.append(_Row(drone_id, sig, ctx, offset, width, ctx_lo, ctx_hi, level))

        quantiles = (cfg.band[0], 0.5, cfg.band[1])
        bands = self._forecast(rows, h, quantiles) if rows else np.zeros((0, h, 3))

        by_drone: dict[str, list[tuple[_Row, np.ndarray]]] = {}
        for row, band in zip(rows, bands, strict=True):
            by_drone.setdefault(row.drone_id, []).append((row, band))

        for drone_id, grid in grids.items():
            latch = self._latches.get(drone_id)
            if latch is None:
                results[drone_id] = self._judge_fresh(
                    drone_id, grid, by_drone.get(drone_id, []), now_ts
                )
            else:
                results[drone_id] = self._judge_latched(drone_id, grid, latch, now_ts)
        return results

    # ------------------------------------------------------------------ steps
    def _forecast(self, rows: list[_Row], h: int, quantiles: tuple[float, ...]) -> np.ndarray:
        contexts = np.stack([r.context for r in rows])
        try:
            out = self.forecaster.forecast(contexts, h, quantiles)
        except RuntimeError as exc:
            if self._explicit_forecaster or not self.config.fallback_naive:
                raise
            if isinstance(self.forecaster, NaiveForecaster):
                raise
            log.error("detector: %s; falling back to the naive forecaster", exc)
            self.forecaster = NaiveForecaster()
            out = self.forecaster.forecast(contexts, h, quantiles)
        self.forecast_calls += 1
        out = np.asarray(out, dtype=float)
        if out.shape != (len(rows), h, len(quantiles)):
            raise ValueError(f"forecaster returned shape {out.shape}, expected {(len(rows), h, 3)}")
        return np.sort(out, axis=-1)  # guard against crossing quantiles

    def _max_width(self, sig: str, ctx: np.ndarray) -> float:
        cfg = self.config
        if cfg.max_width_k is None:
            return float("inf")
        v = ctx[~np.isnan(ctx)][-128:]
        sigma = 1.4826 * float(np.median(np.abs(v - np.median(v)))) if v.size else 0.0
        return max(2.0 * cfg.min_width.get(sig, 0.0), cfg.max_width_k * sigma)

    def _context_range(self, sig: str, ctx: np.ndarray) -> tuple[float, float]:
        q = self.config.context_range_q
        v = ctx[~np.isnan(ctx)]
        if q is None or sig in ("x", "y") or v.size == 0:
            return float("nan"), float("nan")
        lo, hi = np.quantile(v, [q, 1.0 - q])
        return float(lo), float(hi)

    def _apply_masks(self, drone_id: str, grid: Grid) -> None:
        spans = self._masks.get(drone_id)
        if not spans:
            return
        spans[:] = [(a, b) for a, b in spans if b >= grid.times[0]]
        for a, b in spans:
            m = (grid.times >= a) & (grid.times <= b)
            for sig, v in grid.values.items():
                if sig not in ("x", "y"):  # positions must be extrapolated from where they are
                    v[m] = np.nan

    @staticmethod
    def _motion_ok(grid: Grid, h: int) -> bool:
        """Speed and position are judged only while the drone flies its mission: a commanded
        HOLD or LAND (or arrival) changes its motion on purpose."""
        present = grid.present[-h:]
        if not present.any():
            return False
        return bool(np.all(grid.in_mission[-h:][present]))

    def _judge(
        self, sig: str, obs: np.ndarray, lo: np.ndarray, med: np.ndarray, hi: np.ndarray,
        latched: bool, ctx_range: tuple[float, float] = (np.nan, np.nan), level: float = np.nan,
        usual: float | None = None,
    ) -> _Judged:  # fmt: skip
        cfg = self.config
        floor = cfg.min_width.get(sig, 1e-6)
        e = _exceedance(obs, lo, hi, floor, ctx_range)
        if usual is not None:
            # a rise back to the drone's usual level is a recovery (e.g. a jammer switched
            # off), not an anomaly
            with np.errstate(invalid="ignore"):
                e = np.where((e > 0) & (obs <= usual + floor), 0.0, e)
        score = _median_tail(e, cfg.persist_s) if latched else _sustained(e, cfg.persist_s)
        idx = _tail_index(e, cfg.persist_s)
        last = int(idx[-1]) if idx.size else None
        return _Judged(sig, score, e, obs, lo, med, hi, last, obs[idx], level)

    def _judge_fresh(
        self, drone_id: str, grid: Grid, rows: list[tuple[_Row, np.ndarray]], now_ts: float
    ) -> DetectionResult:
        cfg = self.config
        c = cfg.context_s
        judged: dict[str, _Judged] = {}
        forecasts: list[ForecastBand] = []
        for row, band in rows:
            lo, med, hi = (band[:, k] + row.offset for k in range(3))
            half = row.max_width / 2.0
            lo, hi = np.maximum(lo, med - half), np.minimum(hi, med + half)
            obs = grid.values[row.signal][c:]
            judged[row.signal] = self._judge(
                row.signal, obs, lo, med, hi, latched=False, ctx_range=(row.ctx_lo, row.ctx_hi),
                level=row.level, usual=self._usual_level(drone_id, row.signal),
            )  # fmt: skip
            forecasts.append(self._band(drone_id, row.signal, grid, lo, med, hi, grid.times[c - 1]))
        raised = [j for j in judged.values() if abs(j.score) >= cfg.threshold]
        if not raised:
            usual = self._usual.setdefault(drone_id, {})
            for s, j in judged.items():
                if s not in ("x", "y") and not np.isnan(j.level):
                    usual[s] = max(usual.get(s, -np.inf), j.level)
            return DetectionResult(forecasts=forecasts)

        kinds = _classify(judged, cfg.threshold, cfg.min_width)
        onset = min(self._onset(grid, j) for j in raised)
        refs = {s: _reference(j, float(grid.times[c])) for s, j in judged.items()}
        latch = _Latch(
            since=now_ts, onset=onset, issued_ts=float(grid.times[c - 1]), refs=refs,
            last_out=now_ts,
        )  # fmt: skip
        anomalies = []
        for j in raised:
            latch.listed.add(j.signal)
            latch.kinds[(j.signal, j.score > 0)] = kinds[j.signal]
            anomalies.append(self._anomaly(drone_id, j, kinds[j.signal], now_ts, held=False))
        self._latches[drone_id] = latch
        return DetectionResult(anomalies=anomalies, forecasts=forecasts)

    def _judge_latched(
        self, drone_id: str, grid: Grid, latch: _Latch, now_ts: float
    ) -> DetectionResult:
        cfg = self.config
        c, h = cfg.context_s, cfg.horizon_s
        judged: dict[str, _Judged] = {}
        forecasts: list[ForecastBand] = []
        motion_ok = self._motion_ok(grid, h)
        for sig, ref in latch.refs.items():
            if sig not in grid.values or (sig in MOTION_SIGNALS and not motion_ok):
                continue
            if sig in ("x", "y") and now_ts - latch.since > cfg.position_hold_s:
                continue  # the straight-line reference is only credible for a while
            drift = ref.slope * (grid.times[c:] - ref.t0)
            lo, med, hi = (v + drift for v in (ref.lo, ref.median, ref.hi))
            obs = grid.values[sig][c:]
            usual = self._usual_level(drone_id, sig)
            judged[sig] = self._judge(
                sig, obs, lo, med, hi, latched=True, level=ref.level, usual=usual
            )
            forecasts.append(self._band(drone_id, sig, grid, lo, med, hi, latch.issued_ts))
        # hysteresis: a signal joins the report at `threshold`, leaves it below `clear_threshold`
        out = [
            j
            for j in judged.values()
            if abs(j.score) >= (cfg.clear_threshold if j.signal in latch.listed else cfg.threshold)
        ]
        latch.listed = {j.signal for j in out}
        if not out:
            if now_ts - latch.last_out >= cfg.clear_s:
                self._masks.setdefault(drone_id, []).append((latch.onset - 1.0, latch.last_out))
                del self._latches[drone_id]
            return DetectionResult(forecasts=forecasts)
        latch.last_out = now_ts
        kinds = _classify(judged, cfg.clear_threshold, cfg.min_width)
        anomalies = []
        for j in out:
            kind = kinds[j.signal]
            key = (j.signal, j.score > 0)
            if kind == "anomaly" and key in latch.kinds:
                kind = latch.kinds[key]  # do not fall back to the generic kind while held
            latch.kinds[key] = kind
            anomalies.append(self._anomaly(drone_id, j, kind, now_ts, held=True))
        return DetectionResult(anomalies=anomalies, forecasts=forecasts)

    def _usual_level(self, drone_id: str, sig: str) -> float | None:
        if sig in ("x", "y"):
            return None
        return self._usual.get(drone_id, {}).get(sig)

    @staticmethod
    def _onset(grid: Grid, j: _Judged) -> float:
        """Time of the first second of the out-of-band run that ends at the latest sample."""
        c = len(grid.times) - len(j.e)
        sign = np.sign(j.score)
        k = j.last if j.last is not None else len(j.e) - 1
        while k > 0 and (np.isnan(j.e[k - 1]) or np.sign(j.e[k - 1]) == sign):
            k -= 1
        return float(grid.times[c + k])

    def _band(
        self, drone_id: str, sig: str, grid: Grid, lo: np.ndarray, med: np.ndarray,
        hi: np.ndarray, issued_ts: float,
    ) -> ForecastBand:  # fmt: skip
        c = self.config.context_s
        return ForecastBand(
            drone_id=drone_id,
            signal=sig,
            issued_ts=float(issued_ts),
            start_ts=float(grid.times[c]),
            step_s=1.0,
            median=[float(v) for v in med],
            lo=[float(v) for v in lo],
            hi=[float(v) for v in hi],
        )

    def _anomaly(
        self, drone_id: str, j: _Judged, kind: AnomalyKind, now_ts: float, held: bool
    ) -> Anomaly:
        k = j.last if j.last is not None else len(j.obs) - 1
        lo, med, hi = (float(a[k]) for a in (j.lo, j.med, j.hi))
        # the typical value behind the score (the tail), not just the latest sample
        obs = float(np.median(j.tail)) if j.tail.size else float(j.obs[k])
        return Anomaly(
            ts=float(now_ts),
            drone_id=drone_id,
            signal=j.signal,
            kind=kind,
            score=round(abs(j.score), 3),
            observed=None if np.isnan(obs) else obs,
            predicted=med,
            lo=lo,
            hi=hi,
            message=_message(j, kind, obs, lo, hi, held),
        )


def _classify(
    judged: dict[str, _Judged], thr: float, min_width: dict[str, float]
) -> dict[str, AnomalyKind]:
    """Name the likely cause of each signal's departure, looking at the drone's signals together.

    "C/N0 not low" (needed to call a collapse of the spread spoofing) compares the recent avg
    C/N0 with the median of the clean context, not with the forecast: a forecast that followed a
    slow jamming ramp down would make a jammed level look normal.
    """

    def raised(sig: str, sign: int) -> bool:
        j = judged.get(sig)
        return j is not None and j.score * sign >= thr

    power_down, power_up = raised("avg_cn0", -1), raised("avg_cn0", 1)
    sats_down = raised("sat_count", -1)
    sc = judged.get("sat_count")
    sats_zero = (
        sats_down and sc is not None and sc.tail.size > 0 and float(np.median(sc.tail)) <= 0.5
        and sc.last is not None and sc.med[sc.last] >= 1.0
    )  # fmt: skip
    degraded = (power_down or sats_down) and not power_up
    avg = judged.get("avg_cn0")
    power_low = (
        avg is not None
        and avg.tail.size > 0
        and not np.isnan(avg.level)
        and float(np.mean(avg.tail)) < avg.level - min_width.get("avg_cn0", 0.0)
    )
    power_not_low = avg is not None and avg.tail.size > 0 and not power_low

    kinds: dict[str, AnomalyKind] = {}
    for sig, j in judged.items():
        up = j.score > 0
        kind: AnomalyKind = "anomaly"
        if sig == "avg_cn0":
            kind = "spoofing_suspected" if up else "jamming_suspected"
        elif sig == "sat_count":
            if sats_zero:
                kind = "signal_loss"
            elif not up:
                kind = "spoofing_suspected" if power_up else "jamming_suspected"
        elif sig == "cn0_std":
            if not up:
                if degraded:
                    kind = "jamming_suspected"
                elif power_up or power_not_low:
                    kind = "spoofing_suspected"
            elif power_down or power_low:
                kind = "jamming_suspected"
        elif sig in MOTION_SIGNALS:
            # a jammed receiver dead-reckons and snaps back when it regains satellites
            if sats_zero:
                kind = "signal_loss"
            elif degraded or power_low:
                kind = "jamming_suspected"
            else:
                kind = "spoofing_suspected"
        kinds[sig] = kind
    return kinds


def _fmt(v: float, digits: int) -> str:
    return f"{v:.{digits}f}"


def _message(j: _Judged, kind: AnomalyKind, obs: float, lo: float, hi: float, held: bool) -> str:
    label, unit, d = _LABELS.get(j.signal, (j.signal, "", 2))
    rng = f"forecast {_fmt(lo, d)} to {_fmt(hi, d)}{unit}"
    if j.signal == "sat_count" and kind == "signal_loss":
        text = f"no satellites tracked, {rng}"
    elif np.isnan(obs):
        text = f"{label} missing, {rng}"
    else:
        text = f"{label} {_fmt(obs, d)}{unit}, {rng}"
    why = {
        ("avg_cn0", "jamming_suspected"): "signal weaker than expected",
        ("avg_cn0", "spoofing_suspected"): "signal stronger than expected",
        ("cn0_std", "spoofing_suspected"): "satellites suspiciously alike",
        ("sat_count", "jamming_suspected"): "satellites dropping",
        ("sat_count", "spoofing_suspected"): "satellites dropping while the signal got stronger",
    }.get((j.signal, kind))
    if why is None and j.signal in MOTION_SIGNALS and kind == "spoofing_suspected":
        why = "position moves unlike its track while the signal looks healthy"
    if why:
        text += f": {why}"
    if held:
        text += " (vs. the forecast from before the anomaly)"
    return text
