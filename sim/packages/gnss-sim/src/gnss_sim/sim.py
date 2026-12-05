"""GNSS Sim: clean signal from a source, corrupted by the Jammer Sim's interference."""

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

_SALT_REACQ = 11
_SALT_POS = 12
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
        sats: list[SatObs] = []
        tracked_cn0: list[float] = []
        for obs in self._source.clean_sats(drone_id, ts):
            if not obs.tracked or obs.cn0_dbhz is None:
                sats.append(obs.model_copy(update={"tracked": False, "cn0_dbhz": None}))
                continue
            cn0 = physics.effective_cn0(obs.cn0_dbhz, js.get(obs.band))
            if self._track(drone_id, obs.sat_id, cn0, ts):
                sats.append(obs.model_copy(update={"cn0_dbhz": cn0, "tracked": True}))
                tracked_cn0.append(cn0)
            else:
                sats.append(obs.model_copy(update={"cn0_dbhz": None, "tracked": False}))

        n = len(tracked_cn0)
        if n < self._config.min_sats_for_fix or n == 0:
            return GnssEpoch(ts=ts, drone_id=drone_id, sats=sats, fix_valid=False)
        sigma = self._pos_sigma(n, sum(tracked_cn0) / n)
        noise = rng(self._seed, _SALT_POS, key(drone_id), round(ts * 1000)).normal(0.0, sigma, 2)
        return GnssEpoch(
            ts=ts,
            drone_id=drone_id,
            sats=sats,
            fix_valid=True,
            x=state.x + float(noise[0]),
            y=state.y + float(noise[1]),
        )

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
