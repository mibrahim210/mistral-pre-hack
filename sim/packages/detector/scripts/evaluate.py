"""Replay recorded and simulated attacks through the detector, second by second.

    cd sim
    uv run --no-sync python packages/detector/scripts/evaluate.py            # Timestral-5M
    uv run --no-sync python packages/detector/scripts/evaluate.py --naive    # no model
    uv run --no-sync python packages/detector/scripts/evaluate.py --model ../../models/Timestral-28M

For every scenario it reports: the seconds judged before the attack and the false alerts there
(rising edges of "some anomaly raised"), the detection delay after the attack starts, the kinds
raised at first detection and during the attack, the share of attack seconds with an anomaly
raised (does it hold while the attack goes on?) and how long after the attack ends it clears.
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
import warnings
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from detector import Detector, DetectorConfig
from sim_core import Telemetry

warnings.filterwarnings("ignore", category=RuntimeWarning)

JAMMING = ["1.4.6", "1.4.5", "1.3.10"]
SPOOFING = ["2.2.5", "2.1.2", "2.1.1"]
MEACONING = ["3.1.3"]


@dataclass
class Outcome:
    name: str
    attack: str
    clean_s: int = 0
    false_alerts: int = 0
    false_kinds: Counter = field(default_factory=Counter)
    delay_s: float | None = None
    first_kinds: list[str] = field(default_factory=list)
    attack_kinds: Counter = field(default_factory=Counter)
    coverage: float | None = None
    clear_s: float | None = None
    note: str = ""
    detected_ts: float | None = None


# --------------------------------------------------------------------------- replay


def replay(
    det: Detector,
    tel: list[Telemetry],
    attack: tuple[float, float],
    name: str,
    label: str,
    t_end: float | None = None,
    note: str = "",
) -> Outcome:
    """Call ``check`` every second with the history the operator would have."""
    cfg = det.config
    window = cfg.context_s + cfg.horizon_s + 10
    a0, a1 = attack
    out = Outcome(name, label, note=note)
    by_ts = sorted(tel, key=lambda t: t.ts)
    drone = by_ts[0].drone_id
    ts = np.array([t.ts for t in by_ts])
    t0 = math.ceil(ts[0])
    t_end = float(ts[-1]) if t_end is None else min(t_end, float(ts[-1]))
    raised_prev = False
    judged_clean = 0
    raised_attack = 0
    attack_seconds = 0
    cleared_at = None
    for now in range(t0, int(t_end) + 1):
        lo = np.searchsorted(ts, now - window)
        hi = np.searchsorted(ts, now, side="right")
        res = det.check({drone: by_ts[lo:hi]}, float(now))[drone]
        judged = bool(res.forecasts) or bool(res.anomalies)
        kinds = sorted({a.kind for a in res.anomalies})
        raised = bool(kinds)
        if now < a0:
            if judged:
                judged_clean += 1
            if raised and not raised_prev:
                out.false_alerts += 1
                out.false_kinds.update(kinds)
        elif now <= a1:
            attack_seconds += 1
            if raised:
                raised_attack += 1
                out.attack_kinds.update(kinds)
                if out.delay_s is None:
                    out.delay_s = now - a0
                    out.detected_ts = float(now)
                    out.first_kinds = kinds
        elif cleared_at is None and not raised:
            cleared_at = now
        raised_prev = raised
    out.clean_s = judged_clean
    out.coverage = raised_attack / attack_seconds if attack_seconds else None
    if cleared_at is not None:
        out.clear_s = cleared_at - a1
    return out


# --------------------------------------------------------------------------- Jammertest


def jt_telemetry(test_id: str) -> tuple[list[Telemetry], tuple[float, float], str]:
    from jt_dataset import load_cn0, load_meta

    meta = load_meta(test_id)
    series = load_cn0(test_id)
    m = np.array(
        [[np.nan if v is None else v for v in vals] for vals in series.sats.values()], dtype=float
    )
    tel = []
    for i in range(series.n):
        if not series.epoch_present[i]:
            continue
        v = m[:, i]
        v = v[~np.isnan(v)]
        tel.append(
            Telemetry(
                ts=float(i),
                drone_id=f"jt-{test_id}",
                x=0.0,
                y=0.0,
                fix_valid=v.size >= 4,
                avg_cn0=float(v.mean()) if v.size else None,
                min_cn0=float(v.min()) if v.size else None,
                cn0_std=float(v.std()) if v.size else None,
                sat_count=int(v.size),
            )
        )
    a0 = (meta.window_start_gps - series.start_gps).total_seconds()
    a1 = (meta.window_end_gps - series.start_gps).total_seconds()
    return tel, (a0, a1), meta.description


# --------------------------------------------------------------------------- simulation


def _simulation(path: str, **update):
    """A simulation with the operator's own detector off (it is replayed here) and its
    telemetry kept in memory."""
    from runner import Simulation
    from sim_core import load_scenario

    scenario = load_scenario(path)
    op = scenario.operator.model_copy(update={"detect": False, "store": "memory"})
    return Simulation(scenario.model_copy(update={"operator": op, **update}))


def sim_jammer() -> tuple[list[Telemetry], tuple[float, float], str]:
    """single_jammer.toml: the attack is when the jammer costs at least 3 dB of C/N0."""
    from sim_core import physics

    sim = _simulation("scenarios/single_jammer.toml")
    tel: list[Telemetry] = []
    drop: list[tuple[float, float]] = []
    while not sim.finished:
        snap = sim.step()
        d = snap.drones[0]
        if d.telemetry is not None:
            tel.append(d.telemetry)
        js = physics.combine_db(b.j_s_db for b in (d.interference.bands if d.interference else []))
        clean = physics.NOMINAL_CN0_DBHZ
        drop.append((snap.ts, clean - physics.effective_cn0(clean, js)))
    hit = [t for t, dd in drop if dd >= 3.0]
    return tel, (hit[0], hit[-1]), "drone crosses a jammer zone (>=3 dB C/N0 loss)"


def sim_spoofing() -> list[tuple[list[Telemetry], tuple[float, float]]]:
    """spoofing.toml (if present): per drone, the telemetry and the span its receiver is
    captured (ground truth from the simulator), or None when it never is."""
    sim = _simulation("scenarios/spoofing.toml")
    tels: dict[str, list[Telemetry]] = {}
    caught: dict[str, list[float]] = {}
    while not sim.finished:
        snap = sim.step()
        for d in snap.drones:
            if d.telemetry is not None:
                tels.setdefault(d.state.drone_id, []).append(d.telemetry)
            if d.interference is not None and d.interference.spoof is not None:
                caught.setdefault(d.state.drone_id, []).append(snap.ts)
    out = []
    for drone, tel in tels.items():
        span = caught.get(drone)
        out.append((tel, (span[0], span[-1]) if span else (1e9, 1e9)))
    return out


def sim_clean_fleet() -> list[list[Telemetry]]:
    """fleet.toml with every jammer removed: three drones, turns, a loop, arrivals."""
    sim = _simulation("scenarios/fleet.toml", jammers=[])
    tels: dict[str, list[Telemetry]] = {}
    while not sim.finished:
        snap = sim.step()
        for d in snap.drones:
            if d.telemetry is not None:
                tels.setdefault(d.state.drone_id, []).append(d.telemetry)
    return list(tels.values())


def synthetic_spoof(
    seed: int = 1,
    n: int = 480,
    onset: int = 330,
    walk_mps: float = 3.0,
    walk_deg: float = 45.0,
    cn0_rise: float = 4.0,
    std_after: float | None = 0.1,
    jump_m: float = 0.0,
    drone_id: str = "spoofed",
) -> list[Telemetry]:
    """Constant-velocity track (15 m/s east, 1.5 m noise), healthy signal; from ``onset`` the
    reported position walks away at ``walk_mps`` (``walk_deg`` from the track), C/N0 rises by
    ``cn0_rise`` dB over 5 s and the spread between satellites collapses to ``std_after``."""
    rng = np.random.default_rng(seed)
    tel = []
    for i in range(n):
        t = float(i)
        x, y = 300.0 + 15.0 * t, 2000.0
        avg = 39.5 + 0.6 * math.sin(2 * math.pi * t / 900.0) + rng.normal(0, 0.3)
        std = 2.2 + rng.normal(0, 0.1)
        sats = 22 - int(rng.random() < 0.03)
        if i >= onset:
            k = t - onset
            r = math.radians(walk_deg)
            x += jump_m * math.cos(r) + walk_mps * k * math.cos(r)
            y += jump_m * math.sin(r) + walk_mps * k * math.sin(r)
            avg += cn0_rise * min(1.0, (k + 1) / 5.0)
            if std_after is not None:
                std = std_after + abs(rng.normal(0, 0.03))
        tel.append(
            Telemetry(
                ts=t,
                drone_id=drone_id,
                x=x + rng.normal(0, 1.5),
                y=y + rng.normal(0, 1.5),
                fix_valid=True,
                avg_cn0=avg,
                cn0_std=std,
                sat_count=sats,
            )
        )
    return tel


# --------------------------------------------------------------------------- main


def fmt_kinds(c: Counter | list[str]) -> str:
    short = {
        "jamming_suspected": "jamming",
        "spoofing_suspected": "spoofing",
        "signal_loss": "loss",
        "anomaly": "anomaly",
    }
    if isinstance(c, list):
        return ", ".join(short[k] for k in c) or "-"
    total = sum(c.values())
    return ", ".join(f"{short[k]} {100 * v // total}%" for k, v in c.most_common()) or "-"


def table(rows: list[Outcome]) -> str:
    lines = [
        "| scenario | attack | clean s judged | false alerts | delay s | first kind | kinds during attack | held | clears after end |",
        "|---|---|---|---|---|---|---|---|---|",
    ]  # fmt: skip
    for o in rows:
        delay = "missed" if o.delay_s is None else f"{o.delay_s:.0f}"
        cov = "-" if o.coverage is None else f"{100 * o.coverage:.0f}%"
        clear = "-" if o.clear_s is None else f"{o.clear_s:.0f} s"
        fa = str(o.false_alerts)
        if o.false_alerts:
            fa += f" ({fmt_kinds(o.false_kinds)})"
        lines.append(
            f"| {o.name} | {o.attack} | {o.clean_s} | {fa} | {delay} | {fmt_kinds(o.first_kinds)} "
            f"| {fmt_kinds(o.attack_kinds)} | {cov} | {clear} |"
        )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--naive", action="store_true", help="NaiveForecaster instead of Timestral")
    ap.add_argument("--model", default=None, help="Timestral checkpoint folder or id")
    ap.add_argument("--only", default=None, help="comma-separated scenario names")
    ap.add_argument("--set", action="append", default=[], help="config override key=json")
    args = ap.parse_args()

    import json

    overrides = {k: json.loads(v) for k, v in (s.split("=", 1) for s in args.set)}
    base = {"forecaster": "naive" if args.naive else "timestral", "model": args.model, **overrides}
    cfg = DetectorConfig.model_validate(base)

    def new_detector(**extra) -> Detector:
        return Detector(cfg.model_copy(update=extra))

    only = set(args.only.split(",")) if args.only else None

    def want(name: str) -> bool:
        return only is None or name in only

    rows: list[Outcome] = []
    t_start = time.perf_counter()

    for tid in JAMMING + SPOOFING + MEACONING:
        if not want(tid):
            continue
        try:
            tel, (a0, a1), _ = jt_telemetry(tid)
        except FileNotFoundError as exc:
            print(f"skip {tid}: {exc}", file=sys.stderr)
            continue
        kind = "jamming" if tid in JAMMING else "spoofing" if tid in SPOOFING else "meaconing"
        note = ""
        if tid == "3.1.3":
            # The logged window starts at 778 s, but the C/N0 already departs at 180 s.
            a0, note = 180.0, "visible onset 598 s before the logged window"
        o = replay(new_detector(), tel, (a0, a1), f"JT {tid}", kind, t_end=a1 + 120, note=note)
        rows.append(o)
        print(
            f"  {o.name}: delay={o.delay_s} first={o.first_kinds} fa={o.false_alerts}",
            file=sys.stderr,
        )

    if want("sim-jammer"):
        tel, attack, _ = sim_jammer()
        o = replay(new_detector(), tel, attack, "sim single_jammer", "jamming (sim)")
        lost = next((t.ts for t in tel if t.sat_count == 0), None)
        back = next(
            (t.ts for t in tel if lost is not None and t.ts > lost and t.sat_count > 0), None
        )
        o.note = (
            f"attack = jammer costs >= 3 dB, t={attack[0]:.0f}..{attack[1]:.0f} s (a slow ramp from "
            f"t=0); satellites lost t={lost:.0f}..{back:.0f} s"
        )
        if o.detected_ts is not None and lost is not None:
            o.note += f"; detected at t={o.detected_ts:.0f} s, {o.detected_ts - lost:.0f} s after the loss"
        rows.append(o)

    if want("sim-spoofing") and Path("scenarios/spoofing.toml").is_file():
        for tel, span in sim_spoofing():
            label = "spoofing (sim)" if span[0] < 1e9 else "none (far from the spoofer)"
            o = replay(new_detector(), tel, span, f"sim spoofing: {tel[0].drone_id}", label)
            rows.append(o)

    if want("sim-clean-fleet"):
        fleet = sim_clean_fleet()
        for extra, tag in (({}, ""), ({"signals": [*cfg.signals, "x", "y"]}, ", +x/y")):
            for tel in fleet:
                name = f"sim fleet, no jammer: {tel[0].drone_id}{tag}"
                rows.append(replay(new_detector(**extra), tel, (1e9, 1e9), name, "none"))

    spoofs = {
        "spoof": ({}, "spoof: walk 3 m/s, C/N0 +4 dB, spread 0.1"),
        "spoof-position-only": (
            {"cn0_rise": 0.0, "std_after": None},
            "position walk only (45 deg), signal untouched",
        ),
        "spoof-along-track": (
            {"cn0_rise": 0.0, "std_after": None, "walk_deg": 0.0},
            "position walk along the track only",
        ),
        "spoof-jump": (
            {"cn0_rise": 0.0, "std_after": None, "jump_m": 150.0},
            "150 m jump + walk, signal untouched",
        ),
    }
    for name, (kw, label) in spoofs.items():
        if not want(name):
            continue
        tel = synthetic_spoof(**kw)
        rows.append(replay(new_detector(), tel, (330.0, 479.0), f"synthetic {name}", label))
        if name != "spoof":
            o = replay(
                new_detector(signals=[*cfg.signals, "x", "y"]),
                tel,
                (330.0, 479.0),
                f"synthetic {name}, +x/y",
                label,
            )
            rows.append(o)
    if want("spoof-clean"):
        for seed in range(3):
            tel = synthetic_spoof(seed=10 + seed, n=900, onset=10_000)
            for extra, tag in (({}, ""), ({"signals": [*cfg.signals, "x", "y"]}, ", +x/y")):
                o = replay(
                    new_detector(**extra),
                    tel,
                    (1e9, 1e9),
                    f"synthetic clean track {seed}{tag}",
                    "none",
                )
                rows.append(o)

    elapsed = time.perf_counter() - t_start
    print()
    print(
        f"forecaster: {'naive' if args.naive else 'timestral'} ({cfg.model or 'resolve_model()'})"
    )
    print(
        f"config: persist_s={cfg.persist_s} threshold={cfg.threshold} band={cfg.band} "
        f"context_s={cfg.context_s} horizon_s={cfg.horizon_s} signals={cfg.signals}"
    )
    print()
    print(table(rows))
    notes = [f"- {o.name}: {o.note}" for o in rows if o.note]
    if notes:
        print()
        print("\n".join(notes))

    # inference cost of one check for three drones
    det = new_detector()
    tels = [synthetic_spoof(seed=s, n=400, onset=10_000, drone_id=f"d{s}") for s in range(3)]
    hist = {t[0].drone_id: t for t in tels}
    det.check(hist, 300.0)  # load the model
    times = []
    for now in range(301, 341):
        cut = {k: [t for t in v if t.ts <= now] for k, v in hist.items()}
        t = time.perf_counter()
        det.check(cut, float(now))
        times.append(time.perf_counter() - t)
    print()
    print(
        f"check() for 3 drones x {len(cfg.signals)} signals: median "
        f"{1000 * statistics.median(times):.1f} ms, max {1000 * max(times):.1f} ms "
        f"({det.forecast_calls} forecast calls for {len(times) + 1} checks); "
        f"whole evaluation {elapsed:.0f} s"
    )
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
