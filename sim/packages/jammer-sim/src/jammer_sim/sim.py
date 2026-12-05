"""INTERFACE STUB - to be implemented. Keep the public signatures unchanged."""

from __future__ import annotations

from sim_core import Bus, GnssConfig, Interference, JammerConfig, JammerInfo


class JammerSim:
    """Holds the jammers and tells the GNSS Sim how strongly each drone is hit.

    Subscribes to ``drone/*/state`` to read true positions.
    Jammers can be added and removed while running (danger zones drawn by a user later).
    """

    def __init__(
        self, jammers: list[JammerConfig], bus: Bus, gnss: GnssConfig | None = None
    ) -> None:
        raise NotImplementedError

    def add_jammer(self, config: JammerConfig) -> None:
        raise NotImplementedError

    def remove_jammer(self, jammer_id: str) -> None:
        raise NotImplementedError

    def step(self, ts: float) -> list[Interference]:
        """For every drone whose state for ``ts`` was seen: publish and return Interference."""
        raise NotImplementedError

    def info(self, ts: float) -> list[JammerInfo]:
        """Jammers with their danger-zone radii, for the map."""
        raise NotImplementedError
