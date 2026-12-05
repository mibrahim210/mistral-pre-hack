"""``uv run sim-web --scenario scenarios/fleet.toml [--fake]``"""

from __future__ import annotations

import argparse
import socket

DEFAULT_PORT = 8765


def free_port(host: str, start: int, tries: int = 50) -> int:
    """First port at or after ``start`` that nothing is listening on."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex((host, port)) != 0:
                return port
    raise SystemExit(f"no free port between {start} and {start + tries - 1}")


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    from .app import create_app

    p = argparse.ArgumentParser(prog="sim-web", description="Fleet and danger zone viewer")
    p.add_argument("--scenario", required=True, help="scenario TOML file")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument(
        "--port", type=int, default=None, help=f"default: first free port from {DEFAULT_PORT}"
    )
    p.add_argument("--speed", type=float, default=5.0, help="simulated seconds per wall second")
    p.add_argument("--fake", action="store_true", help="use the built-in fake simulation")
    args = p.parse_args(argv)

    if args.fake:
        from .fake import FakeSimulation as Sim
    else:
        from runner import Simulation as Sim  # lazy: needs the other packages implemented

    path = args.scenario
    app = create_app(lambda: Sim.from_file(path), speed=args.speed)
    port = args.port if args.port is not None else free_port(args.host, DEFAULT_PORT)
    print(f"Fleet view: http://{args.host}:{port}/", flush=True)
    uvicorn.run(app, host=args.host, port=port, log_level="info")
