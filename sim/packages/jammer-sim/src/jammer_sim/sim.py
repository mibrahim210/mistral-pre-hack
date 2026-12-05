"""Jammer Sim: position-dependent interference, one ``Interference`` per drone per tick."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel
from sim_core import (
    BandInterference,
    Bus,
    DroneState,
    GnssConfig,
    Interference,
    JammerConfig,
    JammerInfo,
    Topics,
    physics,
)

_TS_EPS = 1e-9


@dataclass(frozen=True)
class _Jammer:
    config: JammerConfig
    power_w: float

    def active(self, ts: float) -> bool:
        c = self.config
        return c.start_s <= ts and (c.end_s is None or ts < c.end_s)


class JammerSim:
    """Holds the jammers and tells the GNSS Sim how strongly each drone is hit.

    Subscribes to ``drone/*/state`` to read true positions.
    Jammers can be added and removed while running (danger zones drawn by a user later).
    """

    def __init__(
        self, jammers: list[JammerConfig], bus: Bus, gnss: GnssConfig | None = None
    ) -> None:
        self._bus = bus
        if gnss is None:
            self._threshold = physics.TRACKING_THRESHOLD_DBHZ
            self._clean = physics.NOMINAL_CN0_DBHZ
        else:
            self._threshold = gnss.tracking_threshold_dbhz
            self._clean = gnss.cn0_mean_dbhz
        self._jammers: dict[str, _Jammer] = {}
        self._states: dict[str, DroneState] = {}
        for cfg in jammers:
            self.add_jammer(cfg)
        bus.subscribe(Topics.state("*"), self._on_state)

    def _on_state(self, _topic: str, message: BaseModel) -> None:
        if isinstance(message, DroneState):
            self._states[message.drone_id] = message

    def _resolve_power(self, config: JammerConfig) -> float:
        if config.power_w is not None:
            return config.power_w
        assert config.deny_radius_m is not None  # guaranteed by JammerConfig's validator
        return physics.power_for_radius(
            config.deny_radius_m,
            target_cn0_dbhz=self._threshold,
            clean_cn0_dbhz=self._clean,
            exponent=config.path_loss_exponent,
        )

    def add_jammer(self, config: JammerConfig) -> None:
        if config.id in self._jammers:
            raise ValueError(f"jammer id already used: {config.id}")
        self._jammers[config.id] = _Jammer(config, self._resolve_power(config))

    def remove_jammer(self, jammer_id: str) -> None:
        if jammer_id not in self._jammers:
            raise KeyError(jammer_id)
        del self._jammers[jammer_id]

    def step(self, ts: float) -> list[Interference]:
        """For every drone whose state for ``ts`` was seen: publish and return Interference."""
        active = [j for j in self._jammers.values() if j.active(ts)]
        out: list[Interference] = []
        for drone_id, state in list(self._states.items()):
            if abs(state.ts - ts) > _TS_EPS:
                continue
            bands: list[BandInterference] = []
            for jam in active:
                c = jam.config
                d = physics.distance(state.x, state.y, c.x, c.y)
                js = physics.j_s_db(jam.power_w, d, c.path_loss_exponent)
                bands.extend(BandInterference(band=b, j_s_db=js, jammer_id=c.id) for b in c.bands)
            msg = Interference(ts=ts, drone_id=drone_id, bands=bands)
            self._bus.publish(Topics.interference(drone_id), msg)
            out.append(msg)
        return out

    def info(self, ts: float) -> list[JammerInfo]:
        """Jammers with their danger-zone radii, for the map."""
        out: list[JammerInfo] = []
        for jam in self._jammers.values():
            c = jam.config
            out.append(
                JammerInfo(
                    jammer_id=c.id,
                    x=c.x,
                    y=c.y,
                    active=jam.active(ts),
                    bands=list(c.bands),
                    power_w=jam.power_w,
                    deny_radius_m=physics.radius_for_cn0(
                        jam.power_w, self._threshold, self._clean, c.path_loss_exponent
                    ),
                    degrade_radius_m=physics.radius_for_cn0(
                        jam.power_w,
                        self._clean - physics.DEGRADE_DROP_DB,
                        self._clean,
                        c.path_loss_exponent,
                    ),
                )
            )
        return out
