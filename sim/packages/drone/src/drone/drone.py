"""Standalone 2D drone. Steers from its own position estimate, never from the truth."""

from __future__ import annotations

import math
import random
import statistics

from pydantic import BaseModel
from sim_core import (
    Bus,
    Command,
    DroneConfig,
    DroneState,
    GnssEpoch,
    Telemetry,
    Topics,
    physics,
)
from sim_core.messages import FlightMode, NavMode

LANDING_DURATION_S = 10.0


class Drone:
    """A 2D drone that follows waypoints.

    On construction it subscribes to ``Topics.gnss(id)`` and ``Topics.command(id)``.
    Both inputs are optional: with no GNSS it dead-reckons and reports ``fix_valid=False``.

    Conventions:
    - A route that cannot move (one waypoint, or ``speed_mps <= 0``) goes ``ARRIVED`` on the
      first step, except a single-waypoint ``loop`` route which stays in ``MISSION`` in place.
    - In ``ARRIVED`` and ``LANDED`` the truth no longer moves (wind included). ``LANDED`` is
      terminal; an ``ARRIVED`` drone can be given a new route.
    - ``LAND`` is accepted from any mode except ``LANDING`` / ``LANDED``.
    - ``REROUTE`` (from ``MISSION``, ``HOLD`` or ``ARRIVED``) replaces the route: the drone heads
      from where it believes it is to the first new waypoint, in ``MISSION``. A rerouted route
      never loops, and a single new waypoint is flown to (not treated as a start position).
    """

    def __init__(self, config: DroneConfig, bus: Bus, seed: int = 0) -> None:
        self._cfg = config
        self._bus = bus
        self._id = config.id
        self._swarm_id = config.swarm_id
        self._waypoints = [(float(x), float(y)) for x, y in config.waypoints]
        self._loop = config.loop
        self._rerouted = False
        self._speed = max(0.0, float(config.speed_mps))
        self._nav_mode: NavMode = "GNSS"
        self._ml_rng = random.Random(seed + 10007)
        self._ml_drift_var = 0.0
        self._ml_drift_est_m = 0.0
        self._edge_stop_enabled = bool(config.stop_on_zone_edge)
        self._clean_cn0_samples: list[float] = []
        self._cn0_baseline = physics.NOMINAL_CN0_DBHZ
        self._edge_streak = 0
        self._edge_cleared = False
        self._edge_clean_streak = 0

        angle = random.Random(seed).uniform(0.0, 2.0 * math.pi)
        self._wind = (config.wind_mps * math.cos(angle), config.wind_mps * math.sin(angle))

        x0, y0 = self._waypoints[0]
        self._true = [x0, y0]
        self._est = [x0, y0]
        self._target = 1 if len(self._waypoints) > 1 else 0
        # Only a start position and nowhere to go: it waits (ARRIVED) for an itinerary.
        waiting = len(self._waypoints) == 1 and not self._loop
        self._mode: FlightMode = "ARRIVED" if waiting else "MISSION"
        self._landing_elapsed = 0.0
        self._epoch: GnssEpoch | None = None
        self._cmd_speed = 0.0
        self._heading = self._bearing_to_target()
        self._state = DroneState(
            ts=0.0,
            drone_id=self._id,
            x=x0,
            y=y0,
            heading_rad=self._heading,
            mode=self._mode,
            nav_mode=self._nav_mode,
            swarm_id=self._swarm_id,
        )

        bus.subscribe(Topics.gnss(self._id), self._on_gnss)
        bus.subscribe(Topics.command(self._id), self._on_command)

    # ---- public properties ------------------------------------------------
    @property
    def drone_id(self) -> str:
        return self._id

    @property
    def state(self) -> DroneState:
        """Latest true state."""
        return self._state

    @property
    def estimate(self) -> tuple[float, float]:
        """Where the drone believes it is."""
        return (self._est[0], self._est[1])

    @property
    def mode(self) -> FlightMode:
        return self._mode

    @property
    def nav_mode(self) -> NavMode:
        return self._nav_mode

    @property
    def swarm_id(self) -> str | None:
        return self._swarm_id

    @property
    def ml_drift_est_m(self) -> float:
        return self._ml_drift_est_m

    def set_edge_stop(self, enabled: bool) -> None:
        """Enable or disable onboard immediate zone-edge stopping."""
        self._edge_stop_enabled = bool(enabled)
        if not enabled:
            self._edge_streak = 0
            self._edge_cleared = False
            self._edge_clean_streak = 0

    @property
    def waypoints(self) -> list[tuple[float, float]]:
        """The current route (the configured one until rerouted)."""
        return list(self._waypoints)

    @property
    def target_index(self) -> int | None:
        """Index of the waypoint the drone is heading to; None when it has nowhere to go."""
        if self._mode in ("ARRIVED", "LANDING", "LANDED"):
            return None
        return self._target

    @property
    def finished(self) -> bool:
        """True once ARRIVED or LANDED."""
        return self._mode in ("ARRIVED", "LANDED")

    # ---- bus handlers -----------------------------------------------------
    def _on_gnss(self, _topic: str, message: BaseModel) -> None:
        if not isinstance(message, GnssEpoch):
            return
        self._epoch = message
        if self._nav_mode == "GNSS":
            if message.fix_valid and message.x is not None and message.y is not None:
                self._est[0] = message.x
                self._est[1] = message.y
                self._ml_drift_var = 0.0
                self._ml_drift_est_m = 0.0
            if self._edge_stop_enabled and self._mode == "MISSION":
                self._check_zone_edge(message)

    def _check_zone_edge(self, epoch: GnssEpoch) -> None:
        vals = [s.cn0_dbhz for s in epoch.sats if s.tracked and s.cn0_dbhz is not None]
        avg_cn0 = statistics.fmean(vals) if vals else None
        cn0_std = statistics.pstdev(vals) if vals else None
        if (
            epoch.fix_valid
            and avg_cn0 is not None
            and len(vals) >= 8
            and len(self._clean_cn0_samples) < 12
            and physics.NOMINAL_CN0_DBHZ - 3.0 <= avg_cn0 <= physics.NOMINAL_CN0_DBHZ + 2.5
        ):
            self._clean_cn0_samples.append(avg_cn0)
            self._cn0_baseline = statistics.median(self._clean_cn0_samples)

        drop_thresh = self._cfg.edge_drop_db
        degraded = (
            (not epoch.fix_valid)
            or (avg_cn0 is None)
            or (avg_cn0 < self._cn0_baseline - drop_thresh)
        )
        spoofed = (
            epoch.fix_valid
            and avg_cn0 is not None
            and cn0_std is not None
            and cn0_std < 0.65
            and avg_cn0 > self._cn0_baseline + 1.5
        )
        anomalous = degraded or spoofed
        if self._edge_cleared:
            if (
                not anomalous
                and avg_cn0 is not None
                and avg_cn0 >= self._cn0_baseline - drop_thresh * 0.5
            ):
                self._edge_clean_streak += 1
                if self._edge_clean_streak >= 3:
                    self._edge_cleared = False
                    self._edge_clean_streak = 0
            else:
                self._edge_clean_streak = 0
            return

        if anomalous:
            self._edge_streak += 1
            if self._edge_streak >= 2:
                self._mode = "HOLD"
                self._edge_streak = 0
        else:
            self._edge_streak = 0

    def _on_command(self, _topic: str, message: BaseModel) -> None:
        if not isinstance(message, Command):
            return
        if message.action == "HOLD":
            if self._mode == "MISSION":
                self._mode = "HOLD"
        elif message.action == "RESUME":
            if self._mode == "HOLD":
                self._mode = "MISSION"
                self._edge_cleared = True
                self._edge_clean_streak = 0
                self._edge_streak = 0
        elif message.action == "LAND" and self._mode not in ("LANDING", "LANDED"):
            self._mode = "LANDING"
            self._landing_elapsed = 0.0
        elif message.action == "SET_NAV_MODE":
            if message.nav_mode is not None and self._mode not in ("LANDING", "LANDED"):
                self._nav_mode = message.nav_mode
                if self._nav_mode == "ML_NAV":
                    self._edge_streak = 0
        elif message.action == "REROUTE":
            if message.nav_mode is not None and self._mode not in ("LANDING", "LANDED"):
                self._nav_mode = message.nav_mode
            self._reroute(message.waypoints or [])

    def _reroute(self, waypoints: list[tuple[float, float]]) -> None:
        if not waypoints or self._mode in ("LANDING", "LANDED"):
            return
        self._waypoints = [(float(x), float(y)) for x, y in waypoints]
        self._loop = False
        self._rerouted = True
        self._target = 0
        self._mode = "MISSION"
        self._edge_cleared = True
        self._edge_clean_streak = 0
        self._edge_streak = 0
        self._heading = self._bearing_to_target()

    # ---- simulation -------------------------------------------------------
    def _bearing_to_target(self) -> float:
        tx, ty = self._waypoints[self._target]
        dx, dy = tx - self._est[0], ty - self._est[1]
        if dx == 0.0 and dy == 0.0:
            return 0.0
        return math.atan2(dy, dx)

    def _stationary_route(self) -> bool:
        return self._speed <= 0.0 or (len(self._waypoints) == 1 and not self._rerouted)

    def step(self, ts: float, dt: float) -> DroneState:
        """Advance truth and estimate by ``dt`` seconds, publish and return DroneState at ``ts``."""
        dt = max(0.0, dt)
        cmd = (0.0, 0.0)
        frozen = self._mode in ("ARRIVED", "LANDED")

        if self._mode == "MISSION":
            if self._stationary_route():
                if not self._loop or self._speed <= 0.0:
                    self._mode = "ARRIVED"
            else:
                cmd = self._navigate(dt)

        if not frozen:  # ARRIVED / LANDED are terminal: truth is frozen
            if self._nav_mode == "ML_NAV":
                # Onboard ML/visual-inertial control rejects wind directly, incurring slow
                # zero-mean odometry estimation drift instead of wind push.
                self._true[0] += cmd[0]
                self._true[1] += cmd[1]
                if dt > 0.0 and (cmd[0] != 0.0 or cmd[1] != 0.0):
                    sigma = max(0.0, float(self._cfg.ml_drift_mps)) * math.sqrt(dt)
                    if sigma > 0.0:
                        self._est[0] += self._ml_rng.gauss(0.0, sigma)
                        self._est[1] += self._ml_rng.gauss(0.0, sigma)
                        self._ml_drift_var += 2.0 * sigma * sigma
                        self._ml_drift_est_m = math.sqrt(self._ml_drift_var)
            else:
                self._true[0] += cmd[0] + self._wind[0] * dt
                self._true[1] += cmd[1] + self._wind[1] * dt
            if self._mode == "LANDING":
                self._landing_elapsed += dt
                if self._landing_elapsed >= LANDING_DURATION_S:
                    self._mode = "LANDED"

        moved = math.hypot(cmd[0], cmd[1])
        self._cmd_speed = moved / dt if dt > 0 else 0.0
        if moved > 0:
            self._heading = math.atan2(cmd[1], cmd[0])

        self._state = DroneState(
            ts=ts,
            drone_id=self._id,
            x=self._true[0],
            y=self._true[1],
            heading_rad=self._heading,
            speed_mps=self._cmd_speed,
            mode=self._mode,
            nav_mode=self._nav_mode,
            swarm_id=self._swarm_id,
        )
        self._bus.publish(Topics.state(self._id), self._state)
        return self._state

    def _navigate(self, dt: float) -> tuple[float, float]:
        """Move the estimate toward the current waypoint. Returns the commanded displacement."""
        tx, ty = self._waypoints[self._target]
        dx, dy = tx - self._est[0], ty - self._est[1]
        dist = math.hypot(dx, dy)
        eff_speed = (
            self._speed * max(0.1, float(self._cfg.ml_speed_factor))
            if self._nav_mode == "ML_NAV"
            else self._speed
        )
        step_len = eff_speed * dt
        if dist <= step_len:
            # Within one step: land exactly on the waypoint, no overshoot.
            disp = (dx, dy)
            self._est[0], self._est[1] = tx, ty
            self._advance_target()
        else:
            disp = (dx / dist * step_len, dy / dist * step_len)
            self._est[0] += disp[0]
            self._est[1] += disp[1]
        if self._mode == "MISSION":
            self._heading = self._bearing_to_target()
        return disp

    def _advance_target(self) -> None:
        nxt = self._target + 1
        if nxt >= len(self._waypoints):
            if self._loop:
                nxt = 0
            else:
                self._mode = "ARRIVED"
                return
        self._target = nxt

    def report(self, ts: float) -> Telemetry:
        """Publish and return Telemetry for ``ts`` (uses the GnssEpoch received for ``ts`` if any)."""
        epoch = self._epoch if self._epoch is not None and self._epoch.ts == ts else None
        fix_valid = False
        sat_count = 0
        avg = mn = std = None
        if epoch is not None:
            fix_valid = epoch.fix_valid
            vals = [s.cn0_dbhz for s in epoch.sats if s.tracked and s.cn0_dbhz is not None]
            sat_count = len(vals)
            if vals:
                avg = statistics.fmean(vals)
                mn = min(vals)
                std = statistics.pstdev(vals)
        telemetry = Telemetry(
            ts=ts,
            drone_id=self._id,
            x=self._est[0],
            y=self._est[1],
            fix_valid=fix_valid,
            mode=self._mode,
            avg_cn0=avg,
            min_cn0=mn,
            cn0_std=std,
            sat_count=sat_count,
            sats=list(epoch.sats) if epoch is not None else [],
            target_index=self.target_index,
            nav_mode=self._nav_mode,
            swarm_id=self._swarm_id,
            ml_drift_est_m=round(self._ml_drift_est_m, 2),
        )
        self._bus.publish(Topics.telemetry(self._id), telemetry)
        return telemetry
