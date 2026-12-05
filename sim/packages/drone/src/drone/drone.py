"""INTERFACE STUB - to be implemented. Keep the public signatures below unchanged."""

from __future__ import annotations

from sim_core import Bus, DroneConfig, DroneState, Telemetry


class Drone:
    """A 2D drone that follows waypoints.

    On construction it subscribes to ``Topics.gnss(id)`` and ``Topics.command(id)``.
    Both inputs are optional: with no GNSS it dead-reckons and reports ``fix_valid=False``.
    """

    def __init__(self, config: DroneConfig, bus: Bus, seed: int = 0) -> None:
        raise NotImplementedError

    @property
    def drone_id(self) -> str:
        raise NotImplementedError

    @property
    def state(self) -> DroneState:
        """Latest true state."""
        raise NotImplementedError

    @property
    def estimate(self) -> tuple[float, float]:
        """Where the drone believes it is."""
        raise NotImplementedError

    @property
    def finished(self) -> bool:
        """True once ARRIVED or LANDED."""
        raise NotImplementedError

    def step(self, ts: float, dt: float) -> DroneState:
        """Advance truth and estimate by ``dt`` seconds, publish and return DroneState at ``ts``."""
        raise NotImplementedError

    def report(self, ts: float) -> Telemetry:
        """Publish and return Telemetry for ``ts`` (uses the GnssEpoch received for ``ts`` if any)."""
        raise NotImplementedError
