"""``uv run drone --route route.toml`` flies one drone alone on an in-process bus."""

from __future__ import annotations

import argparse
import tomllib
from pathlib import Path

from sim_core import DroneConfig, InProcessBus, Telemetry, Topics

from .drone import Drone


def main() -> None:
    parser = argparse.ArgumentParser(prog="drone", description="Fly one drone alone.")
    parser.add_argument("--route", required=True, type=Path, help="TOML file with DroneConfig")
    parser.add_argument("--max-ticks", type=int, default=1000)
    parser.add_argument("--dt", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    with open(args.route, "rb") as fh:
        config = DroneConfig.model_validate(tomllib.load(fh))

    bus = InProcessBus()
    latest: dict[str, Telemetry] = {}
    bus.subscribe(Topics.telemetry(config.id), lambda _t, m: latest.__setitem__("t", m))  # type: ignore[arg-type]
    drone = Drone(config, bus, seed=args.seed)

    for tick in range(args.max_ticks):
        ts = tick * args.dt
        state = drone.step(ts, 0.0 if tick == 0 else args.dt)
        tel = drone.report(ts)
        ex, ey = drone.estimate
        print(
            f"t={ts:7.1f} mode={state.mode:<8} "
            f"true=({state.x:9.2f},{state.y:9.2f}) est=({ex:9.2f},{ey:9.2f}) "
            f"fix={'yes' if tel.fix_valid else 'no'}"
        )
        if drone.finished:
            break


if __name__ == "__main__":
    main()
