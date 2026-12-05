"""``uv run sim-web --scenario scenarios/fleet.toml [--fake]``"""

from __future__ import annotations

import argparse


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    from .app import create_app

    p = argparse.ArgumentParser(prog="sim-web", description="Fleet and danger zone viewer")
    p.add_argument("--scenario", required=True, help="scenario TOML file")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--speed", type=float, default=5.0, help="simulated seconds per wall second")
    p.add_argument("--fake", action="store_true", help="use the built-in fake simulation")
    args = p.parse_args(argv)

    if args.fake:
        from .fake import FakeSimulation as Sim
    else:
        from runner import Simulation as Sim  # lazy: needs the other packages implemented

    path = args.scenario
    app = create_app(lambda: Sim.from_file(path), speed=args.speed)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
