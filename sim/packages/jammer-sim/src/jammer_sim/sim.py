"""Jammer Sim: position-dependent interference, one ``Interference`` per drone per tick.

It holds the jammers (``Interference.bands``) and the spoofers (``Interference.spoof``).
"""

from __future__ import annotations

import math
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
    SpoofEffect,
    SpooferConfig,
    SpooferInfo,
    Topics,
    physics,
)

_TS_EPS = 1e-9

# Spoofing capture: a receiver does not switch to the fake signals at once. Capture rises
# linearly from 0 (the tick the drone enters the radius) to 1 over CAPTURE_RAMP_S seconds.
CAPTURE_RAMP_S = 5.0
# Edge taper: in the outer EDGE_TAPER_FRACTION of the radius the fake signals are barely
# stronger than the real ones, so capture is scaled down linearly to 0 at the radius. This
# also makes the release on the way out gradual instead of a jump back by the full offset.
EDGE_TAPER_FRACTION = 0.2


@dataclass(frozen=True)
class _Jammer:
    config: JammerConfig
    power_w: float

    def active(self, ts: float) -> bool:
        c = self.config
        return c.start_s <= ts and (c.end_s is None or ts < c.end_s)


@dataclass(frozen=True)
class _Spoofer:
    config: SpooferConfig

    def active(self, ts: float) -> bool:
        c = self.config
        return c.start_s <= ts and (c.end_s is None or ts < c.end_s)


def _edge_taper(distance_m: float, radius_m: float) -> float:
    """1 well inside the radius, falling linearly to 0 at the radius (see EDGE_TAPER_FRACTION)."""
    width = EDGE_TAPER_FRACTION * radius_m
    if width <= 0.0:
        return 1.0 if distance_m < radius_m else 0.0
    return min(1.0, max(0.0, (radius_m - distance_m) / width))


class JammerSim:
    """Holds the jammers and tells the GNSS Sim how strongly each drone is hit.

    Subscribes to ``drone/*/state`` to read true positions.
    Jammers and spoofers can be added and removed while running (zones drawn by a user later).

    Spoofing: a drone whose true position is inside the radius of an active spoofer is
    captured. ``Interference.spoof`` then describes the hold of the nearest such spoofer:
    ``capture`` ramps up over CAPTURE_RAMP_S (and tapers near the edge), the false offset
    starts at (0, 0) at capture and walks towards the spoofer's offset at ``drift_mps``, and
    the fake signals arrive at the clean mean C/N0 plus ``cn0_boost_db``. Leaving the radius
    or the spoofer stopping releases the hold and resets that (drone, spoofer) pair.
    """

    def __init__(
        self,
        jammers: list[JammerConfig],
        bus: Bus,
        gnss: GnssConfig | None = None,
        spoofers: list[SpooferConfig] | None = None,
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
        self._spoofers: dict[str, _Spoofer] = {}
        # (drone_id, spoofer_id) -> ts at which the drone entered the spoofer's radius
        self._captured: dict[tuple[str, str], float] = {}
        for cfg in jammers:
            self.add_jammer(cfg)
        for scfg in spoofers or []:
            self.add_spoofer(scfg)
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

    def add_spoofer(self, config: SpooferConfig) -> None:
        if config.id in self._spoofers:
            raise ValueError(f"spoofer id already used: {config.id}")
        self._spoofers[config.id] = _Spoofer(config)

    def remove_spoofer(self, spoofer_id: str) -> None:
        if spoofer_id not in self._spoofers:
            raise KeyError(spoofer_id)
        del self._spoofers[spoofer_id]
        for k in [k for k in self._captured if k[1] == spoofer_id]:
            del self._captured[k]

    def _spoof_effect(self, state: DroneState, ts: float) -> SpoofEffect | None:
        """Update the capture state of every (drone, spoofer) pair; effect of the nearest."""
        drone_id = state.drone_id
        nearest: tuple[float, _Spoofer] | None = None
        for spf in self._spoofers.values():
            c = spf.config
            pair = (drone_id, c.id)
            d = physics.distance(state.x, state.y, c.x, c.y)
            if not (spf.active(ts) and d < c.radius_m):
                self._captured.pop(pair, None)  # released: re-entry starts from zero offset
                continue
            self._captured.setdefault(pair, ts)
            if nearest is None or d < nearest[0]:
                nearest = (d, spf)
        if nearest is None:
            return None
        d, spf = nearest
        c = spf.config
        elapsed = max(0.0, ts - self._captured[(drone_id, c.id)])
        capture = min(1.0, elapsed / CAPTURE_RAMP_S) if CAPTURE_RAMP_S > 0 else 1.0
        capture *= _edge_taper(d, c.radius_m)
        full = math.hypot(c.offset_x_m, c.offset_y_m)
        frac = 1.0 if full <= 0.0 else min(1.0, max(0.0, c.drift_mps) * elapsed / full)
        return SpoofEffect(
            spoofer_id=c.id,
            capture=capture,
            offset_x=frac * c.offset_x_m,
            offset_y=frac * c.offset_y_m,
            cn0_dbhz=self._clean + c.cn0_boost_db,
        )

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
            spoof = self._spoof_effect(state, ts)
            msg = Interference(ts=ts, drone_id=drone_id, bands=bands, spoof=spoof)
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

    def spoofer_info(self, ts: float) -> list[SpooferInfo]:
        """Every spoofer, active or not, for the map."""
        return [
            SpooferInfo(
                spoofer_id=s.config.id,
                x=s.config.x,
                y=s.config.y,
                active=s.active(ts),
                radius_m=s.config.radius_m,
            )
            for s in self._spoofers.values()
        ]
