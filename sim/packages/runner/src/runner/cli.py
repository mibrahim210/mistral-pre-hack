"""``uv run sim --scenario scenarios/single_jammer.toml``"""

from __future__ import annotations

import argparse
import contextlib
import csv
import logging
import sys

from sim_core import physics

from .simulation import Simulation

STORE_HINT = (
    "The ClickHouse service in .env could not be reached. Check the host and password, that the "
    "service is running, and that your IP address is allowed in its IP access list "
    "(`uv run sim-db check`). To run without it: SIM_FORCE_MEMORY_STORE=1."
)

FIELDS = [
    "ts", "drone_id", "mode", "true_x", "true_y", "est_x", "est_y", "pos_error_m",
    "fix_valid", "sat_count", "avg_cn0", "min_cn0", "cn0_std", "j_s_db",
]  # fmt: skip


def rows(snapshot):
    for view in snapshot.drones:
        s, t = view.state, view.telemetry
        j_s = None
        if view.interference and view.interference.bands:
            j_s = physics.combine_db(b.j_s_db for b in view.interference.bands)
        yield {
            "ts": snapshot.ts,
            "drone_id": s.drone_id,
            "mode": s.mode,
            "true_x": round(s.x, 2),
            "true_y": round(s.y, 2),
            "est_x": round(t.x, 2) if t else None,
            "est_y": round(t.y, 2) if t else None,
            "pos_error_m": round(physics.distance(s.x, s.y, t.x, t.y), 2) if t else None,
            "fix_valid": t.fix_valid if t else None,
            "sat_count": t.sat_count if t else None,
            "avg_cn0": round(t.avg_cn0, 2) if t and t.avg_cn0 is not None else None,
            "min_cn0": round(t.min_cn0, 2) if t and t.min_cn0 is not None else None,
            "cn0_std": round(t.cn0_std, 2) if t and t.cn0_std is not None else None,
            "j_s_db": round(j_s, 1) if j_s is not None else None,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a 2D GNSS jamming scenario.")
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--max-ticks", type=int, default=None)
    parser.add_argument("--csv", help="write one row per drone per tick to this file")
    parser.add_argument("--every", type=int, default=10, help="print every N ticks")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        sim = Simulation.from_file(args.scenario)
    except ConnectionError as exc:
        raise SystemExit(f"{exc}\n{STORE_HINT}") from None
    run = sim.operator.run
    print(f"run {run.run_id}: telemetry store = {sim.operator.store.kind}", file=sys.stderr)
    ticks = 0
    with contextlib.ExitStack() as stack:
        writer = None
        if args.csv:
            out = stack.enter_context(open(args.csv, "w", newline=""))
            writer = csv.DictWriter(out, FIELDS)
            writer.writeheader()
        while not sim.finished and (args.max_ticks is None or ticks < args.max_ticks):
            snapshot = sim.step()
            for row in rows(snapshot):
                if writer:
                    writer.writerow(row)
                if ticks % args.every == 0:
                    print(
                        f"t={row['ts']:6.0f}s {row['drone_id']:<8} {row['mode']:<8} "
                        f"true=({row['true_x']:8.1f},{row['true_y']:8.1f}) "
                        f"err={row['pos_error_m']}m fix={row['fix_valid']} "
                        f"sats={row['sat_count']} cn0={row['avg_cn0']} J/S={row['j_s_db']}"
                    )
            ticks += 1
    sim.close()
    print(
        f"done: {ticks} ticks, {sim.operator.stored} telemetry rows stored in "
        f"{sim.operator.store.kind}, {sim.operator.alerts_total} alerts, "
        f"{len(sim.operator.incidents)} incidents",
        file=sys.stderr,
    )
