"""Jamming physics shared by the Jammer Sim (zones) and the GNSS Sim (corruption).

All functions are pure. Powers in dBm, ratios in dB, distances in metres.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

SPEED_OF_LIGHT = 299_792_458.0
L1_HZ = 1575.42e6
GNSS_RX_POWER_DBM = -128.5  # GPS L1 C/A minimum received power
CHIP_RATE_HZ = 1.023e6  # GPS L1 C/A code
DEFAULT_Q = 1.0  # jammer waveform factor (1 for narrowband at band centre)
NOMINAL_CN0_DBHZ = 39.5  # clean mean in Jammertest 1.4.6
TRACKING_THRESHOLD_DBHZ = 20.0  # satellites vanish around here in Jammertest 1.4.6
DEGRADE_DROP_DB = 6.0  # drop used to draw the outer "degraded" zone
MIN_DISTANCE_M = 1.0


def watts_to_dbm(power_w: float) -> float:
    return 10.0 * math.log10(power_w * 1000.0)


def dbm_to_watts(power_dbm: float) -> float:
    return 10.0 ** (power_dbm / 10.0) / 1000.0


def path_loss_db(distance_m: float, exponent: float = 2.0, freq_hz: float = L1_HZ) -> float:
    """Free-space loss at 1 m, then ``10 * exponent * log10(d)``. exponent=2 is free space."""
    d = max(distance_m, MIN_DISTANCE_M)
    loss_1m = 20.0 * math.log10(4.0 * math.pi * freq_hz / SPEED_OF_LIGHT)
    return loss_1m + 10.0 * exponent * math.log10(d)


def j_s_db(power_w: float, distance_m: float, exponent: float = 2.0) -> float:
    """Jammer-to-signal ratio seen by a receiver ``distance_m`` from a jammer."""
    return watts_to_dbm(power_w) - path_loss_db(distance_m, exponent) - GNSS_RX_POWER_DBM


def combine_db(values_db: Iterable[float]) -> float | None:
    """Power-sum several dB values (several jammers on one band). None if empty."""
    vals = list(values_db)
    if not vals:
        return None
    return 10.0 * math.log10(sum(10.0 ** (v / 10.0) for v in vals))


def effective_cn0(
    cn0_dbhz: float, j_s: float | None, q: float = DEFAULT_Q, rc_hz: float = CHIP_RATE_HZ
) -> float:
    """Signal strength after jamming.

    C/N0_eff = -10 log10( 10^(-C/N0/10) + 10^(J/S/10) / (Q * Rc) )
    """
    if j_s is None:
        return cn0_dbhz
    return -10.0 * math.log10(10.0 ** (-cn0_dbhz / 10.0) + 10.0 ** (j_s / 10.0) / (q * rc_hz))


def j_s_for_cn0(
    target_cn0_dbhz: float,
    clean_cn0_dbhz: float = NOMINAL_CN0_DBHZ,
    q: float = DEFAULT_Q,
    rc_hz: float = CHIP_RATE_HZ,
) -> float:
    """Inverse of :func:`effective_cn0`: the J/S that brings clean down to target."""
    if target_cn0_dbhz >= clean_cn0_dbhz:
        raise ValueError("target must be below the clean C/N0")
    term = 10.0 ** (-target_cn0_dbhz / 10.0) - 10.0 ** (-clean_cn0_dbhz / 10.0)
    return 10.0 * math.log10(term * q * rc_hz)


def safe_j_s_for_cn0(
    observed_cn0_dbhz: float,
    clean_cn0_dbhz: float = NOMINAL_CN0_DBHZ,
    min_drop_db: float = 0.5,
    q: float = DEFAULT_Q,
    rc_hz: float = CHIP_RATE_HZ,
) -> float | None:
    """Like :func:`j_s_for_cn0`, returning ``None`` when ``observed_cn0_dbhz`` is not below
    ``clean_cn0_dbhz - min_drop_db`` (or not finite) instead of raising ``ValueError``."""
    if not (math.isfinite(observed_cn0_dbhz) and math.isfinite(clean_cn0_dbhz)):
        return None
    if observed_cn0_dbhz >= clean_cn0_dbhz - max(min_drop_db, 1e-6):
        return None
    return j_s_for_cn0(observed_cn0_dbhz, clean_cn0_dbhz, q=q, rc_hz=rc_hz)


def radius_for_cn0(
    power_w: float,
    target_cn0_dbhz: float,
    clean_cn0_dbhz: float = NOMINAL_CN0_DBHZ,
    exponent: float = 2.0,
) -> float:
    """Distance at which a jammer of ``power_w`` pulls clean C/N0 down to the target."""
    needed = j_s_for_cn0(target_cn0_dbhz, clean_cn0_dbhz)
    loss = watts_to_dbm(power_w) - GNSS_RX_POWER_DBM - needed
    loss_1m = path_loss_db(1.0, exponent)
    return max(MIN_DISTANCE_M, 10.0 ** ((loss - loss_1m) / (10.0 * exponent)))


def power_for_radius(
    radius_m: float,
    target_cn0_dbhz: float = TRACKING_THRESHOLD_DBHZ,
    clean_cn0_dbhz: float = NOMINAL_CN0_DBHZ,
    exponent: float = 2.0,
) -> float:
    """Transmit power that makes ``radius_m`` the distance where C/N0 hits the target."""
    needed = j_s_for_cn0(target_cn0_dbhz, clean_cn0_dbhz)
    return dbm_to_watts(needed + GNSS_RX_POWER_DBM + path_loss_db(radius_m, exponent))


def distance(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)
