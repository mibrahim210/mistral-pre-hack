"""GNSS Sim: clean signal from a source, corrupted by the Jammer Sim's interference.

Order of corruption for one satellite: spoofing first (the receiver's signal is blended
towards the fake level), then jamming on top (it raises the noise for fake signals too), then
the tracking threshold and re-acquisition logic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pydantic import BaseModel
from sim_core import (
    Bus,
    DroneState,
    GnssConfig,
    GnssEpoch,
    Interference,
    SatObs,
    SignalSource,
    SpoofEffect,
    Topics,
    physics,
)

from ._seeding import key, rng

# Re-acquisition: after a jammed-out satellite is back above the tracking threshold it stays
# untracked for a delay drawn uniformly (integer seconds, inclusive) per (seed, drone, sat).
REACQ_MIN_S = 2
REACQ_MAX_S = 5

# Position-noise inflation (see GnssSim._pos_sigma).
NOMINAL_SATS_FOR_NOISE = 8  # at or above this many tracked satellites: no inflation
CN0_DEADBAND_DB = 3.0  # mean C/N0 may sit this far below the clean mean before inflation
MAX_NOISE_FACTOR = 5.0

# Spoofing (see GnssSim._spoofed_cn0). Every fake signal comes from one transmitter at one
# power, so at full capture the satellites differ only by this small jitter (std, dB).
SPOOF_JITTER_DB = 0.1
# A satellite the source marks untracked (not visible, or no real signal) is still broadcast by
# the spoofer: once capture reaches this level it is tracked at the fake level (no blend, there
# is no real signal to blend with). Below it, it stays untracked.
SPOOF_TAKEOVER_CAPTURE = 0.5

_SALT_REACQ = 11
_SALT_POS = 12
_SALT_SPOOF = 13
_TS_EPS = 1e-9


@dataclass
class _Track:
    """Per (drone, sat) tracking state for jamming losses."""

    lost: bool = False
    above_since: float | None = None  # ts when C/N0 came back above threshold while lost


class GnssSim:
    """Produces one GnssEpoch per drone per tick.

    Subscribes to ``drone/*/state`` (true position) and ``drone/*/interference``.
    """

    def __init__(self, config: GnssConfig, bus: Bus, source: SignalSource, seed: int = 0) -> None:
        self._config = config
        self._bus = bus
        self._source = source
        self._seed = seed
        self._states: dict[str, DroneState] = {}
        self._interference: dict[str, Interference] = {}
        self._tracks: dict[tuple[str, str], _Track] = {}
        self._delays: dict[tuple[str, str], int] = {}
        bus.subscribe(Topics.state("*"), self._on_state)
        bus.subscribe(Topics.interference("*"), self._on_interference)

    # ---- bus ----------------------------------------------------------
    def _on_state(self, _topic: str, message: BaseModel) -> None:
        if isinstance(message, DroneState):
            self._states[message.drone_id] = message

    def _on_interference(self, _topic: str, message: BaseModel) -> None:
        if isinstance(message, Interference):
            self._interference[message.drone_id] = message

    # ---- helpers --------------------------------------------------------
    def reacq_delay(self, drone_id: str, sat_id: str) -> int:
        """Re-acquisition delay in seconds for one drone and satellite (deterministic)."""
        k = (drone_id, sat_id)
        d = self._delays.get(k)
        if d is None:
            g = rng(self._seed, _SALT_REACQ, key(drone_id), key(sat_id))
            d = int(g.integers(REACQ_MIN_S, REACQ_MAX_S + 1))
            self._delays[k] = d
        return d

    def _band_js(self, drone_id: str, ts: float) -> dict[str, float]:
        inter = self._interference.get(drone_id)
        if inter is None or abs(inter.ts - ts) > _TS_EPS:
            return {}
        per_band: dict[str, list[float]] = {}
        for b in inter.bands:
            per_band.setdefault(b.band, []).append(b.j_s_db)
        out: dict[str, float] = {}
        for band, vals in per_band.items():
            combined = physics.combine_db(vals)
            if combined is not None:
                out[band] = combined
        return out

    def _spoof(self, drone_id: str, ts: float) -> SpoofEffect | None:
        """The spoofer's hold for this tick, or None (also None when capture is 0)."""
        inter = self._interference.get(drone_id)
        if inter is None or abs(inter.ts - ts) > _TS_EPS or inter.spoof is None:
            return None
        return inter.spoof if inter.spoof.capture > 0.0 else None

    def _spoofed_cn0(
        self, spoof: SpoofEffect, drone_id: str, obs: SatObs, ts: float
    ) -> float | None:
        """Pre-jamming C/N0 of one satellite under spoofing, or None if it stays untracked.

        cn0 = (1 - capture) * clean + capture * (spoof.cn0_dbhz + jitter), with jitter
        N(0, SPOOF_JITTER_DB) seeded per (seed, drone, sat, ts). A satellite the source marks
        untracked is tracked at the fake level once capture >= SPOOF_TAKEOVER_CAPTURE.
        """
        g = rng(self._seed, _SALT_SPOOF, key(drone_id), key(obs.sat_id), round(ts * 1000))
        fake = spoof.cn0_dbhz + float(g.normal(0.0, SPOOF_JITTER_DB))
        c = min(1.0, max(0.0, spoof.capture))
        if not obs.tracked or obs.cn0_dbhz is None:
            return fake if c >= SPOOF_TAKEOVER_CAPTURE else None
        return (1.0 - c) * obs.cn0_dbhz + c * fake

    def _track(self, drone_id: str, sat_id: str, cn0_eff: float, ts: float) -> bool:
        """Update tracking state; True if the satellite is tracked this second."""
        st = self._tracks.setdefault((drone_id, sat_id), _Track())
        if cn0_eff < self._config.tracking_threshold_dbhz:
            st.lost = True
            st.above_since = None
            return False
        if not st.lost:
            return True
        if st.above_since is None:
            st.above_since = ts
        if ts - st.above_since + _TS_EPS >= self.reacq_delay(drone_id, sat_id):
            st.lost = False
            st.above_since = None
            return True
        return False

    def _pos_sigma(self, n_tracked: int, mean_cn0: float) -> float:
        """Position noise std.

        sigma = pos_noise_m * f_sats * f_cn0, capped at MAX_NOISE_FACTOR * pos_noise_m, where
        - f_sats = sqrt(NOMINAL_SATS_FOR_NOISE / n) when fewer than NOMINAL_SATS_FOR_NOISE
          satellites are tracked (1.41x at 4 satellites), else 1;
        - f_cn0 = 10^(deficit / 20), deficit = how far the mean tracked C/N0 sits below
          (cn0_mean_dbhz - CN0_DEADBAND_DB), else 1 (6 dB deficit doubles the noise).
        Both factors only grow as satellites are lost or C/N0 falls.
        """
        f_sats = math.sqrt(max(1.0, NOMINAL_SATS_FOR_NOISE / max(n_tracked, 1)))
        deficit = max(0.0, self._config.cn0_mean_dbhz - CN0_DEADBAND_DB - mean_cn0)
        f_cn0 = 10.0 ** (deficit / 20.0)
        return self._config.pos_noise_m * min(MAX_NOISE_FACTOR, f_sats * f_cn0)

    # ---- tick ----------------------------------------------------------
    def _epoch(self, state: DroneState, ts: float) -> GnssEpoch:
        drone_id = state.drone_id
        js = self._band_js(drone_id, ts)
        spoof = self._spoof(drone_id, ts)
        sats: list[SatObs] = []
        tracked_cn0: list[float] = []
        for obs in self._source.clean_sats(drone_id, ts):
            pre = obs.cn0_dbhz if obs.tracked else None
            if spoof is not None:
                pre = self._spoofed_cn0(spoof, drone_id, obs, ts)
            if pre is None:
                sats.append(obs.model_copy(update={"tracked": False, "cn0_dbhz": None}))
                continue
            cn0 = physics.effective_cn0(pre, js.get(obs.band))
            if self._track(drone_id, obs.sat_id, cn0, ts):
                sats.append(obs.model_copy(update={"cn0_dbhz": cn0, "tracked": True}))
                tracked_cn0.append(cn0)
            else:
                sats.append(obs.model_copy(update={"cn0_dbhz": None, "tracked": False}))

        n = len(tracked_cn0)
        if n < self._config.min_sats_for_fix or n == 0:
            return GnssEpoch(ts=ts, drone_id=drone_id, sats=sats, fix_valid=False)
        # Under spoofing the fake signals are clean and strong: the mean C/N0 sits above the
        # clean mean and every satellite is tracked, so _pos_sigma gives the nominal noise.
        # Only jamming on top can inflate it.
        sigma = self._pos_sigma(n, sum(tracked_cn0) / n)
        noise = rng(self._seed, _SALT_POS, key(drone_id), round(ts * 1000)).normal(0.0, sigma, 2)
        x = state.x + float(noise[0])
        y = state.y + float(noise[1])
        if spoof is not None:
            c = min(1.0, max(0.0, spoof.capture))
            x += c * spoof.offset_x
            y += c * spoof.offset_y
        return GnssEpoch(ts=ts, drone_id=drone_id, sats=sats, fix_valid=True, x=x, y=y)

    def step(self, ts: float) -> list[GnssEpoch]:
        """For every drone whose state for ``ts`` was seen: build, publish and return an epoch."""
        out: list[GnssEpoch] = []
        for drone_id, state in list(self._states.items()):
            if abs(state.ts - ts) > _TS_EPS:
                continue
            epoch = self._epoch(state, ts)
            self._bus.publish(Topics.gnss(drone_id), epoch)
            out.append(epoch)
        return out
