"""Jammertest 2025 static dataset loader (read-only).

Parses the RINEX 3.04 observation files (``.25O``) and the per-test JSON metadata, and
derives the clean baseline, noise statistics and attack profiles used by the simulation.
Nothing is ever written under the dataset root.
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
from pydantic import BaseModel

ENV_VAR = "JT_DATASET_ROOT"
# JSON times are Norwegian local time (CEST, UTC+2); RINEX times are GPS time (UTC + 18 s).
LOCAL_TO_GPS = timedelta(hours=-2, seconds=18)
DRIFT_BLOCK_S = 30
RECOVERY_TOL_DB = 3.0


class ScenarioMeta(BaseModel):
    test_id: str
    description: str
    attack_types: list[str]  # keys of "interference_types" in the JSON
    bands: list[str]
    window_start_gps: datetime  # naive datetime on the GPS time scale
    window_end_gps: datetime
    obs_path: str  # the .25O file
    raw: dict  # the JSON as found


class Cn0Series(BaseModel):
    """1 Hz signal strength for one recording, on a gap-free grid."""

    test_id: str
    start_gps: datetime  # time of index 0
    n: int  # number of seconds
    sats: dict[str, list[float | None]]  # sat_id -> C/N0 per second, None when absent
    epoch_present: list[bool]  # False where the receiver wrote no epoch


class CleanBaseline(BaseModel):
    """The clean stretch before the attack window."""

    test_id: str
    n: int
    sats: dict[str, list[float | None]]


class NoiseStats(BaseModel):
    n_sats: float  # mean number of satellites with a value
    cn0_mean_dbhz: float  # mean over satellites and time
    cn0_spread_db: float  # std of per-satellite means
    cn0_noise_db: float  # std of second-to-second change / sqrt(2)
    cn0_drift_db: float  # std of per-satellite 30 s means around the satellite mean


class AttackProfile(BaseModel):
    test_id: str
    baseline_cn0_dbhz: float  # mean before the window
    trough_cn0_dbhz: float | None  # lowest per-second mean inside the window
    onset_s: float | None  # seconds from 10% to 90% of the drop
    last_cn0_before_loss_dbhz: float | None  # median last value of satellites that drop out
    sats_before: float
    min_sats_during: int
    seconds_without_obs: int  # seconds in the window with no satellite value
    recovery_s: float | None  # seconds after window end until mean is back within 3 dB


# --------------------------------------------------------------------------- paths


def dataset_root(root: str | Path | None = None) -> Path:
    """Resolve the ``Static`` folder: argument, else ``$JT_DATASET_ROOT``, else the first
    ``data/Static`` found walking up from the current directory. Raises if missing."""
    if root is not None:
        p = Path(root).expanduser()
        if not p.is_dir():
            raise FileNotFoundError(
                f"Jammertest dataset root {p} does not exist or is not a directory"
            )
        return p.resolve()
    env = os.environ.get(ENV_VAR)
    if env:
        p = Path(env).expanduser()
        if not p.is_dir():
            raise FileNotFoundError(f"${ENV_VAR}={env!r} does not exist or is not a directory")
        return p.resolve()
    cwd = Path.cwd().resolve()
    for d in (cwd, *cwd.parents):
        cand = d / "data" / "Static"
        if cand.is_dir():
            return cand
    raise FileNotFoundError(
        "Jammertest dataset not found: pass root=..., set $"
        f"{ENV_VAR} to the 'Static' folder, or run from below a directory containing data/Static "
        f"(searched upwards from {cwd})"
    )


@lru_cache(maxsize=8)
def _scenario_dirs(root: Path) -> dict[str, tuple[Path, ...]]:
    out: dict[str, list[Path]] = {}
    for dirpath, dirnames, _ in os.walk(root):
        for d in dirnames:
            out.setdefault(d, []).append(Path(dirpath) / d)
    return {k: tuple(sorted(v)) for k, v in out.items()}


def _scenario_dir(test_id: str, root: Path) -> Path:
    dirs = _scenario_dirs(root).get(test_id, ())
    dirs = tuple(d for d in dirs if any(d.glob(f"JT25_{test_id}_*")))
    if not dirs:
        raise FileNotFoundError(
            f"No scenario directory named {test_id!r} with JT25 files under {root}"
        )
    return dirs[0]


def _one_file(d: Path, test_id: str, suffix: str) -> Path:
    files = sorted(p for p in d.glob(f"JT25_{test_id}_*") if p.suffix.lower() == suffix.lower())
    if not files:
        raise FileNotFoundError(f"No JT25_{test_id}_*{suffix} file in {d}")
    return files[0]


# --------------------------------------------------------------------------- metadata


def _get(d: dict, key: str, default=None):
    if key in d:
        return d[key]
    lk = key.lower()
    for k, v in d.items():
        if isinstance(k, str) and k.lower() == lk:
            return v
    return default


def _parse_local(s: str) -> datetime:
    dt = datetime.fromisoformat(str(s).strip())
    return dt.replace(tzinfo=None)


def load_meta(test_id: str, root: str | Path | None = None) -> ScenarioMeta:
    r = dataset_root(root)
    d = _scenario_dir(test_id, r)
    jpath = _one_file(d, test_id, ".json")
    raw = json.loads(jpath.read_text(encoding="utf-8"))
    obs_path = _one_file(d, test_id, ".25O")

    start = _get(raw, "start_time")
    end = _get(raw, "end_time")
    if start is None or end is None:
        raise ValueError(f"{jpath} has no start_time/end_time")

    itypes = _get(raw, "interference_types") or {}
    attack_types = [str(k) for k in itypes] if isinstance(itypes, dict) else []

    bands = _get(raw, "bands")
    if not bands and isinstance(itypes, dict):
        seen: list[str] = []
        for v in itypes.values():
            if isinstance(v, dict):
                for b in _get(v, "bands") or []:
                    if b not in seen:
                        seen.append(b)
        bands = seen

    return ScenarioMeta(
        test_id=str(_get(raw, "test_id", test_id)),
        description=str(_get(raw, "description", "") or ""),
        attack_types=attack_types,
        bands=[str(b) for b in (bands or [])],
        window_start_gps=_parse_local(start) + LOCAL_TO_GPS,
        window_end_gps=_parse_local(end) + LOCAL_TO_GPS,
        obs_path=str(obs_path),
        raw=raw,
    )


# --------------------------------------------------------------------------- RINEX


def _read_obs_types(f) -> dict[str, list[str]]:
    types: dict[str, list[str]] = {}
    cur: str | None = None
    for line in f:
        label = line[60:].strip()
        if label == "END OF HEADER":
            return types
        if label == "SYS / # / OBS TYPES":
            if line[0] != " ":
                cur = line[0]
                types[cur] = []
            if cur is not None:
                types[cur].extend(line[7:60].split())
    raise ValueError("RINEX header has no END OF HEADER")


@lru_cache(maxsize=16)
def _parse_obs(path: str, systems: tuple[str, ...], obs: str):
    """Return (start_gps, epoch_present, {sat: {second_index: value}}, n)."""
    with open(path, encoding="ascii", errors="replace") as f:
        types = _read_obs_types(f)
        offsets = {s: 3 + 16 * types[s].index(obs) for s in systems if obs in types.get(s, [])}
        if not offsets:
            raise ValueError(
                f"{Path(path).name} has no C/N0: observable {obs!r} is not listed for systems "
                f"{''.join(systems)} in the RINEX header (types: "
                f"{ {s: types.get(s, []) for s in systems} })"
            )
        start: datetime | None = None
        present: set[int] = set()
        values: dict[str, dict[int, float]] = {}
        idx: int | None = None
        for line in f:
            if line.startswith(">"):
                parts = line[1:].split()
                try:
                    flag = int(parts[6])
                    y, mo, d, h, mi = (int(x) for x in parts[:5])
                    sec = float(parts[5])
                except (IndexError, ValueError):
                    idx = None
                    continue
                if flag > 1:  # event records: following lines are not observations
                    idx = None
                    continue
                t = datetime(y, mo, d, h, mi) + timedelta(seconds=round(sec))
                if start is None:
                    start = t
                idx = int((t - start).total_seconds())
                if idx < 0:
                    idx = None
                    continue
                present.add(idx)
                continue
            if idx is None:
                continue
            off = offsets.get(line[:1])
            if off is None:
                continue
            raw = line[off : off + 14].strip()
            if not raw:
                continue
            try:
                v = float(raw)
            except ValueError:
                continue
            if v <= 0.0:
                continue
            values.setdefault(line[:3].replace(" ", "0"), {})[idx] = v
    if start is None:
        raise ValueError(f"{Path(path).name} contains no epochs")
    n = max(present) + 1
    epoch_present = tuple(i in present for i in range(n))
    return start, epoch_present, values, n


def load_cn0(
    test_id: str,
    root: str | Path | None = None,
    systems: tuple[str, ...] = ("G", "E"),
    obs: str = "S1C",
) -> Cn0Series:
    meta = load_meta(test_id, root)
    start, present, values, n = _parse_obs(meta.obs_path, tuple(systems), obs)
    sats = {}
    for sat in sorted(values):
        vals = values[sat]
        sats[sat] = [vals.get(i) for i in range(n)]
    return Cn0Series(test_id=test_id, start_gps=start, n=n, sats=sats, epoch_present=list(present))


def load_baseline(
    test_id: str, root: str | Path | None = None, margin_s: int = 10
) -> CleanBaseline:
    """Clean stretch: from file start to ``margin_s`` before the attack window."""
    meta = load_meta(test_id, root)
    series = load_cn0(test_id, root)
    n = _index(series, meta.window_start_gps) - margin_s
    n = min(n, series.n)
    if n <= 0:
        raise ValueError(
            f"{test_id}: no clean stretch: recording starts at {series.start_gps}, attack window "
            f"starts at {meta.window_start_gps} (margin {margin_s} s)"
        )
    sats = {s: v[:n] for s, v in series.sats.items() if any(x is not None for x in v[:n])}
    return CleanBaseline(test_id=test_id, n=n, sats=sats)


# --------------------------------------------------------------------------- statistics


def _index(series: Cn0Series, t: datetime) -> int:
    return round((t - series.start_gps).total_seconds())


def _matrix(sats: dict[str, list[float | None]], n: int) -> np.ndarray:
    """(n_sats, n) float array with NaN for missing values."""
    if not sats:
        return np.full((0, n), np.nan)
    return np.array([[np.nan if x is None else x for x in v] for v in sats.values()], dtype=float)


def _nan_mean(a: np.ndarray, axis: int) -> np.ndarray:
    cnt = np.sum(~np.isnan(a), axis=axis)
    s = np.nansum(a, axis=axis)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(cnt > 0, s / np.maximum(cnt, 1), np.nan)


def _std(x: np.ndarray) -> float:
    x = x[~np.isnan(x)]
    return float(np.std(x)) if x.size > 1 else 0.0


def noise_stats(baseline: CleanBaseline) -> NoiseStats:
    m = _matrix(baseline.sats, baseline.n)
    valid = ~np.isnan(m)
    if not valid.any():
        raise ValueError(f"{baseline.test_id}: baseline has no C/N0 values")
    n_sats = float(valid.sum(axis=0).mean())
    mean = float(np.nanmean(m))
    sat_means = _nan_mean(m, axis=1)
    spread = _std(sat_means)

    diffs = np.diff(m, axis=1).ravel()
    noise = _std(diffs) / math.sqrt(2.0)

    devs: list[float] = []
    for row, mu in zip(m, sat_means, strict=True):
        if math.isnan(mu):
            continue
        for b in range(0, baseline.n - DRIFT_BLOCK_S + 1, DRIFT_BLOCK_S):
            blk = row[b : b + DRIFT_BLOCK_S]
            if np.sum(~np.isnan(blk)) >= DRIFT_BLOCK_S // 2:
                devs.append(float(np.nanmean(blk)) - mu)
    drift = float(np.sqrt(np.mean(np.square(devs)))) if devs else 0.0

    return NoiseStats(
        n_sats=n_sats,
        cn0_mean_dbhz=mean,
        cn0_spread_db=spread,
        cn0_noise_db=noise,
        cn0_drift_db=drift,
    )


def attack_profile(test_id: str, root: str | Path | None = None) -> AttackProfile:
    """Characterise the receiver's response inside the attack window.

    - baseline: the clean stretch of :func:`load_baseline` (default margin).
    - trough: lowest per-second mean over the window seconds that still have values.
    - onset: the drop is baseline minus the median per-second mean over the window (the
      typical jammed level). Onset runs from the first second (searching from 10 s before the
      window) the mean falls below baseline - 10 % of the drop to the first second it falls
      below baseline - 90 %; seconds with no value at all count as fully dropped.
    - last value before loss: satellites tracked just before the window that lose their value
      inside it; median of their last value before the first gap.
    - recovery: first second at or after the window end where the mean is within 3 dB of the
      baseline with at least half the baseline satellite count.
    """
    meta = load_meta(test_id, root)
    series = load_cn0(test_id, root)
    base = load_baseline(test_id, root)
    stats = noise_stats(base)
    baseline = stats.cn0_mean_dbhz

    m = _matrix(series.sats, series.n)
    count = np.sum(~np.isnan(m), axis=0)
    mean_t = _nan_mean(m, axis=0)

    w0 = max(0, _index(series, meta.window_start_gps))
    w1 = min(series.n, _index(series, meta.window_end_gps) + 1)
    if w0 >= w1:
        raise ValueError(f"{test_id}: attack window is outside the recording")

    win_mean = mean_t[w0:w1]
    trough = float(np.nanmin(win_mean)) if np.any(~np.isnan(win_mean)) else None

    onset = None
    lo = max(0, w0 - 10)
    seg = mean_t[lo:w1]
    # Typical jammed level, not the trough: the per-second mean is computed over surviving
    # satellites only, so its minimum is often set by one or two late survivors and would
    # stretch the onset over the whole drop-out phase.
    jammed = win_mean[~np.isnan(win_mean)]
    drop_level = float(np.median(jammed)) if jammed.size else 0.0
    drop = baseline - drop_level
    if drop > 0:
        lvl10 = baseline - 0.1 * drop
        lvl90 = baseline - 0.9 * drop
        filled = np.where(np.isnan(seg), -np.inf, seg)
        i10 = np.flatnonzero(filled <= lvl10)
        i90 = np.flatnonzero(filled <= lvl90)
        if i10.size and i90.size:
            onset = float(max(0, i90[0] - i10[0]))

    last_vals: list[float] = []
    pre = max(0, w0 - 1)
    for k in range(m.shape[0]):
        if np.isnan(m[k, pre]):
            continue
        row = m[k, w0:w1]
        gaps = np.flatnonzero(np.isnan(row))
        if gaps.size == 0:
            continue
        g = w0 + gaps[0]
        prev = m[k, :g]
        prev_valid = prev[~np.isnan(prev)]
        if prev_valid.size:
            last_vals.append(float(prev_valid[-1]))
    last = float(np.median(last_vals)) if last_vals else None

    win_count = count[w0:w1]
    recovery = None
    end_idx = _index(series, meta.window_end_gps)
    for i in range(max(0, end_idx), series.n):
        if (
            not np.isnan(mean_t[i])
            and mean_t[i] >= baseline - RECOVERY_TOL_DB
            and count[i] >= 0.5 * stats.n_sats
        ):
            recovery = float(i - end_idx)
            break

    return AttackProfile(
        test_id=test_id,
        baseline_cn0_dbhz=baseline,
        trough_cn0_dbhz=trough,
        onset_s=onset,
        last_cn0_before_loss_dbhz=last,
        sats_before=stats.n_sats,
        min_sats_during=int(win_count.min()),
        seconds_without_obs=int(np.sum(win_count == 0)),
        recovery_s=recovery,
    )
