"""Turn a drone's telemetry list into per-signal series on a 1 s grid."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from sim_core import Telemetry

# Signals read straight from Telemetry, and the ones derived from the reported position.
RAW_SIGNALS = ("avg_cn0", "cn0_std", "sat_count")
MOTION_SIGNALS = ("speed", "x", "y")
KNOWN_SIGNALS = RAW_SIGNALS + MOTION_SIGNALS

# cn0_std over one or two satellites says nothing about the spread between satellites.
MIN_SATS_FOR_SPREAD = 3
# Short gaps in the reported position are bridged linearly before the speed is derived.
MAX_POSITION_GAP_S = 5


@dataclass
class Grid:
    """Signals of one drone on the 1 s grid ``times`` (oldest first). NaN where missing."""

    times: np.ndarray  # (N,) float seconds
    values: dict[str, np.ndarray]  # signal -> (N,)
    present: np.ndarray  # (N,) bool: at least one report in that second
    in_mission: np.ndarray  # (N,) bool: a report exists and its mode is MISSION
    first_ts: float | None  # earliest report used, None when there is none


def build_grid(
    history: Sequence[Telemetry],
    now_ts: float,
    n: int,
    signals: Sequence[str],
    speed_window_s: int,
) -> Grid:
    """Resample ``history`` onto ``n`` whole seconds ending at ``round(now_ts)``.

    Reports are binned by ``round(ts)``; several reports in one second are averaged (the mode of
    the last one is kept), seconds without a report are NaN. Reports after ``now_ts`` are ignored.
    """
    end = round(now_ts)
    start = end - n + 1
    times = np.arange(start, end + 1, dtype=float)
    sums = {k: np.zeros(n) for k in ("avg_cn0", "cn0_std", "sat_count", "x", "y")}
    counts = {k: np.zeros(n) for k in sums}
    mission = np.zeros(n, dtype=bool)
    present = np.zeros(n, dtype=bool)
    first_ts: float | None = None
    for t in history:
        if t.ts > now_ts + 0.5 or not math.isfinite(t.ts):
            continue
        if first_ts is None or t.ts < first_ts:
            first_ts = t.ts
        i = round(t.ts) - start
        if i < 0 or i >= n:
            continue
        present[i] = True
        mission[i] = t.mode == "MISSION"
        sat_count = getattr(t, "sat_count", None)
        cn0_std = t.cn0_std
        if sat_count is not None and sat_count < MIN_SATS_FOR_SPREAD:
            cn0_std = None
        for key, val in (
            ("avg_cn0", t.avg_cn0),
            ("cn0_std", cn0_std),
            ("sat_count", sat_count),
            ("x", t.x),
            ("y", t.y),
        ):
            if val is None:
                continue
            v = float(val)
            if math.isfinite(v):
                sums[key][i] += v
                counts[key][i] += 1
    raw: dict[str, np.ndarray] = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        for key, total in sums.items():
            cnt = counts[key]
            raw[key] = np.where(cnt > 0, total / np.maximum(cnt, 1), np.nan)

    values: dict[str, np.ndarray] = {}
    for sig in signals:
        if sig in RAW_SIGNALS:
            values[sig] = raw[sig]
        elif sig in ("x", "y"):
            v = raw[sig].copy()
            v[~mission] = np.nan
            values[sig] = v
        elif sig == "speed":
            # a second without a report between two MISSION reports counts as MISSION
            m = np.where(present, mission.astype(float), np.nan)
            bridged = fill_short_gaps(m, MAX_POSITION_GAP_S) == 1.0
            values[sig] = ground_speed(raw["x"], raw["y"], bridged, speed_window_s)
        else:
            raise ValueError(f"unknown signal {sig!r}; known: {', '.join(KNOWN_SIGNALS)}")
    return Grid(
        times=times, values=values, present=present, in_mission=mission & present, first_ts=first_ts
    )


def fill_short_gaps(v: np.ndarray, max_gap: int) -> np.ndarray:
    """Linear interpolation across interior NaN runs of at most ``max_gap`` samples."""
    out = v.copy()
    ok = np.flatnonzero(~np.isnan(v))
    if ok.size < 2:
        return out
    for a, b in itertools.pairwise(ok):
        gap = b - a - 1
        if 0 < gap <= max_gap:
            out[a + 1 : b] = np.interp(np.arange(a + 1, b), [a, b], [v[a], v[b]])
    return out


def ground_speed(x: np.ndarray, y: np.ndarray, mission: np.ndarray, window: int) -> np.ndarray:
    """Speed in m/s: path length over the last ``window`` seconds divided by ``window``. NaN
    unless every second of that span is in MISSION.

    Summing 1 s steps (rather than taking the chord) keeps the speed constant through turns.
    Averaging over a few seconds damps the position noise. A position jump shows as a plateau
    exactly ``window`` seconds long, while a single bad fix only lifts two neighbouring steps by
    a fraction, which the persistence rule ignores.
    """
    w = max(1, int(window))
    xf = fill_short_gaps(x, MAX_POSITION_GAP_S)
    yf = fill_short_gaps(y, MAX_POSITION_GAP_S)
    speed = np.full(x.shape, np.nan)
    if x.size <= w:
        return speed
    step = np.full(x.shape, np.nan)
    step[1:] = np.hypot(np.diff(xf), np.diff(yf))
    step[1:][~(mission[1:] & mission[:-1])] = np.nan
    csum = np.concatenate([[0.0], np.cumsum(np.nan_to_num(step))])
    cnan = np.concatenate([[0], np.cumsum(np.isnan(step))])
    k = np.arange(w, x.size)
    total = csum[k + 1] - csum[k + 1 - w]
    bad = cnan[k + 1] - cnan[k + 1 - w]
    speed[k] = np.where(bad == 0, total / w, np.nan)
    return speed
