"""INTERFACE STUB - to be implemented. Keep the public signatures unchanged."""

from __future__ import annotations

from sim_core import Bus, GnssConfig, GnssEpoch, SignalSource


class GnssSim:
    """Produces one GnssEpoch per drone per tick.

    Subscribes to ``drone/*/state`` (true position) and ``drone/*/interference``.
    """

    def __init__(
        self, config: GnssConfig, bus: Bus, source: SignalSource, seed: int = 0
    ) -> None:
        raise NotImplementedError

    def step(self, ts: float) -> list[GnssEpoch]:
        """For every drone whose state for ``ts`` was seen: build, publish and return an epoch."""
        raise NotImplementedError
