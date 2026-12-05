"""A stand-in for ``runner.Simulation`` so the UI can be built and demoed alone.

Honours the same interface as the real simulation (see ``webui.app.SimLike``) and produces
plausible snapshots: drones follow their waypoints, signal quality drops near jammers, and the
estimated position drifts from the truth when there is no fix.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from pathlib import Path

from sim_core import (
    Anomaly,
    BandInterference,
    DroneConfig,
    DroneState,
    DroneView,
    ForecastBand,
    Interference,
    JammerConfig,
    JammerInfo,
    Scenario,
    SpoofEffect,
    SpooferConfig,
    SpooferInfo,
    Telemetry,
    WorldSnapshot,
    load_scenario,
)

NOMINAL_CN0 = 39.5
N_SATS = 22
DEGRADE_FACTOR = 2.5  # degrade radius = deny radius * factor
LANDING_TICKS = 5
FORECAST_EVERY_S = 5.0
FORECAST_STEPS = 30
ALERT_LOG_MAX = 50
# signal -> (nominal level, half width of the forecast band)
BASELINE = {"avg_cn0": (NOMINAL_CN0, 1.6), "cn0_std": (2.0, 0.8), "sat_count": (float(N_SATS), 3.0)}


@dataclass
class _Drone:
    cfg: DroneConfig
    x: float
    y: float
    est_x: float
    est_y: float
    rng: random.Random
    mode: str = "MISSION"
    heading: float = 0.0
    speed: float = 0.0
    target: int = 1
    landing_left: int = LANDING_TICKS
    wind: tuple[float, float] = (0.0, 0.0)
    telemetry: Telemetry | None = None
    interference: Interference | None = None
    extra: dict = field(default_factory=dict)
    spoof_walk: float = 0.0  # metres the false position has walked from the truth
    spoof_offset: tuple[float, float] = (0.0, 0.0)
    raised: dict[str, Anomaly] = field(default_factory=dict)  # kind -> current anomaly
    forecasts: list[ForecastBand] = field(default_factory=list)
    forecast_ts: float = -1e9


def _deny_radius(cfg: JammerConfig) -> float:
    if cfg.deny_radius_m is not None:
        return cfg.deny_radius_m
    return 400.0 * math.sqrt(cfg.power_w or 0.0) if cfg.power_w else 0.0


class FakeSimulation:
    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.ticks = 0
        self._jammers: dict[str, JammerConfig] = {j.id: j for j in scenario.jammers}
        self._drones: dict[str, _Drone] = {}
        for i, cfg in enumerate(scenario.drones):
            rng = random.Random(scenario.seed + i)
            wx, wy = cfg.waypoints[0]
            ang = rng.uniform(0, 2 * math.pi)
            self._drones[cfg.id] = _Drone(
                cfg,
                wx,
                wy,
                wx,
                wy,
                rng,
                wind=(cfg.wind_mps * math.cos(ang), cfg.wind_mps * math.sin(ang)),
                target=1 if len(cfg.waypoints) > 1 else 0,
            )
        self._spoofers: dict[str, SpooferConfig] = {s.id: s for s in scenario.spoofers}
        self._alerts: list[Anomaly] = []
        self._last: WorldSnapshot | None = None

    @classmethod
    def from_file(cls, path: str | Path) -> FakeSimulation:
        return cls(load_scenario(path))

    # ---- time ----------------------------------------------------------
    @property
    def now(self) -> float:
        return self.ticks * self.scenario.dt

    @property
    def finished(self) -> bool:
        dur = self.scenario.duration_s
        if dur is not None and self.now > dur:
            return True
        return bool(self._drones) and all(
            d.mode in ("ARRIVED", "LANDED") for d in self._drones.values()
        )

    # ---- world edits ---------------------------------------------------
    def add_jammer(self, config: JammerConfig) -> None:
        if config.id in self._jammers:
            raise ValueError(f"jammer id already used: {config.id}")
        self._jammers[config.id] = config

    def remove_jammer(self, jammer_id: str) -> None:
        if jammer_id not in self._jammers:
            raise KeyError(jammer_id)
        del self._jammers[jammer_id]

    def add_spoofer(self, config: SpooferConfig) -> None:
        if config.id in self._spoofers:
            raise ValueError(f"spoofer id already used: {config.id}")
        self._spoofers[config.id] = config

    def remove_spoofer(self, spoofer_id: str) -> None:
        if spoofer_id not in self._spoofers:
            raise KeyError(spoofer_id)
        del self._spoofers[spoofer_id]

    def send_command(self, drone_id: str, action: str) -> None:
        d = self._drones[drone_id]  # KeyError when unknown
        if action == "HOLD" and d.mode == "MISSION":
            d.mode = "HOLD"
        elif action == "RESUME" and d.mode == "HOLD":
            d.mode = "MISSION"
        elif action == "LAND" and d.mode in ("MISSION", "HOLD"):
            d.mode = "LANDING"
            d.landing_left = LANDING_TICKS

    # ---- stepping ------------------------------------------------------
    def step(self) -> WorldSnapshot:
        dt = 0.0 if self.ticks == 0 else self.scenario.dt
        self._last = self._build(self.now, dt)
        self.ticks += 1
        return self._last

    def snapshot(self) -> WorldSnapshot:
        if self._last is None:
            return self._build(0.0, 0.0, commit=False)
        # jammer and spoofer lists may have changed since the last step
        return self._last.model_copy(
            update={
                "jammers": self._jammer_info(self._last.ts),
                "spoofers": self._spoofer_info(self._last.ts),
            }
        )

    def _spoofer_active(self, s: SpooferConfig, ts: float) -> bool:
        return ts >= s.start_s and (s.end_s is None or ts < s.end_s)

    def _spoofer_info(self, ts: float) -> list[SpooferInfo]:
        return [
            SpooferInfo(
                spoofer_id=s.id,
                x=s.x,
                y=s.y,
                active=self._spoofer_active(s, ts),
                radius_m=s.radius_m,
            )
            for s in self._spoofers.values()
        ]

    def _jammer_active(self, j: JammerConfig, ts: float) -> bool:
        return ts >= j.start_s and (j.end_s is None or ts < j.end_s)

    def _jammer_info(self, ts: float) -> list[JammerInfo]:
        out = []
        for j in self._jammers.values():
            deny = _deny_radius(j)
            out.append(
                JammerInfo(
                    jammer_id=j.id,
                    x=j.x,
                    y=j.y,
                    active=self._jammer_active(j, ts),
                    bands=list(j.bands),
                    power_w=j.power_w if j.power_w is not None else 1.0,
                    deny_radius_m=deny,
                    degrade_radius_m=deny * DEGRADE_FACTOR,
                )
            )
        return out

    def _move(self, d: _Drone, dt: float) -> None:
        if d.mode == "LANDING":
            d.speed = 0.0
            d.landing_left -= 1
            if d.landing_left <= 0:
                d.mode = "LANDED"
            return
        if d.mode != "MISSION":
            d.speed = 0.0
            return
        wps = d.cfg.waypoints
        remaining = d.cfg.speed_mps * dt
        d.speed = d.cfg.speed_mps if dt > 0 else 0.0
        while remaining > 1e-9:
            tx, ty = wps[d.target]
            dist = math.hypot(tx - d.x, ty - d.y)
            if dist <= remaining:
                d.x, d.y = tx, ty
                remaining -= dist
                if d.target + 1 < len(wps):
                    d.target += 1
                elif d.cfg.loop and len(wps) > 1:
                    d.target = 0
                else:
                    d.mode, d.speed = "ARRIVED", 0.0
                    return
            else:
                d.heading = math.atan2(ty - d.y, tx - d.x)
                d.x += math.cos(d.heading) * remaining
                d.y += math.sin(d.heading) * remaining
                remaining = 0.0

    def _build(self, ts: float, dt: float, commit: bool = True) -> WorldSnapshot:
        jammers = [j for j in self._jammers.values() if self._jammer_active(j, ts)]
        views = []
        for d in self._drones.values():
            if commit:
                self._move(d, dt)
            views.append(self._view(d, ts, dt, jammers, commit))
        return WorldSnapshot(
            ts=ts,
            width_m=self.scenario.world.width_m,
            height_m=self.scenario.world.height_m,
            drones=views,
            jammers=self._jammer_info(ts),
            spoofers=self._spoofer_info(ts),
            alerts=list(self._alerts),
            store="memory",
        )

    def _view(
        self, d: _Drone, ts: float, dt: float, jammers: list[JammerConfig], commit: bool
    ) -> DroneView:
        cfg = self.scenario.gnss
        drop = 0.0
        bands: list[BandInterference] = []
        for j in jammers:
            deny = _deny_radius(j)
            dist = max(math.hypot(d.x - j.x, d.y - j.y), 1.0)
            if deny <= 0 or dist > deny * DEGRADE_FACTOR:
                continue
            # J/S in dB: 0 at the deny edge, rising 10*n dB per decade of distance closer
            js = 10.0 * j.path_loss_exponent * math.log10(deny / dist)
            for b in j.bands:
                bands.append(BandInterference(band=b, j_s_db=js, jammer_id=j.id))
            if dist <= deny:
                drop = max(drop, NOMINAL_CN0)  # everything lost
            else:
                frac = (deny * DEGRADE_FACTOR - dist) / (deny * (DEGRADE_FACTOR - 1))
                drop = max(drop, frac * 14.0)  # up to 14 dB just outside the deny edge
        rng = d.rng
        spoof = self._spoof_effect(d, ts, dt, commit)
        lost = drop >= NOMINAL_CN0
        if lost:
            n_sats, avg, mn, sd, fix = 0, None, None, None, False
        else:
            base = NOMINAL_CN0 - drop
            n_sats = max(0, round(N_SATS - drop * 0.6 + rng.uniform(-1, 1)))
            avg = base + rng.gauss(0, cfg.cn0_noise_db)
            mn = avg - rng.uniform(3, 6)
            sd = 2.0 + drop * 0.1
            fix = n_sats >= cfg.min_sats_for_fix and mn > 0
            if avg < 20:
                n_sats, fix = 0, False
            elif spoof is not None and drop < 1.0:
                # fake signals: slightly stronger and nearly identical on every satellite
                avg = spoof.cn0_dbhz + rng.gauss(0, 0.15)
                mn = avg - rng.uniform(0.2, 0.5)
                sd = 0.25 + abs(rng.gauss(0, 0.05))
                n_sats, fix = N_SATS, True
        if commit:
            if fix:
                ox, oy = d.spoof_offset
                d.est_x = d.x + ox + rng.gauss(0, cfg.pos_noise_m)
                d.est_y = d.y + oy + rng.gauss(0, cfg.pos_noise_m)
            elif dt > 0:  # dead reckoning with unmodelled wind
                dx = d.speed * math.cos(d.heading) * dt if d.mode == "MISSION" else 0.0
                dy = d.speed * math.sin(d.heading) * dt if d.mode == "MISSION" else 0.0
                d.est_x += dx + d.wind[0] * dt * 3
                d.est_y += dy + d.wind[1] * dt * 3
        tel = Telemetry(
            ts=ts,
            drone_id=d.cfg.id,
            x=d.est_x,
            y=d.est_y,
            fix_valid=fix,
            mode=d.mode,  # type: ignore[arg-type]
            avg_cn0=avg,
            min_cn0=mn,
            cn0_std=sd,
            sat_count=n_sats,
        )
        state = DroneState(
            ts=ts,
            drone_id=d.cfg.id,
            x=d.x,
            y=d.y,
            heading_rad=d.heading,
            speed_mps=d.speed,
            mode=d.mode,  # type: ignore[arg-type]
        )
        if commit:
            self._detect(d, ts, tel, drop)
            self._forecast(d, ts)
        return DroneView(
            state=state,
            telemetry=tel,
            interference=Interference(ts=ts, drone_id=d.cfg.id, bands=bands, spoof=spoof),
            waypoints=list(d.cfg.waypoints),
            anomalies=list(d.raised.values()),
            forecasts=list(d.forecasts),
        )

    def _spoof_effect(self, d: _Drone, ts: float, dt: float, commit: bool) -> SpoofEffect | None:
        """The strongest active spoofer holding this drone; moves its false position."""
        holder = None
        for s in self._spoofers.values():
            if self._spoofer_active(s, ts) and math.hypot(d.x - s.x, d.y - s.y) <= s.radius_m:
                holder = s
                break
        if holder is None:
            if commit and d.spoof_walk > 0:  # released: the false position falls back
                d.spoof_walk = max(0.0, d.spoof_walk - 20.0 * dt)
                self._set_offset(d, None)
            return None
        if commit:
            d.spoof_walk += holder.drift_mps * dt
            self._set_offset(d, holder)
        ox, oy = d.spoof_offset
        return SpoofEffect(
            spoofer_id=holder.id,
            capture=1.0,
            offset_x=ox,
            offset_y=oy,
            cn0_dbhz=NOMINAL_CN0 + holder.cn0_boost_db,
        )

    def _set_offset(self, d: _Drone, s: SpooferConfig | None) -> None:
        if s is None:
            ox, oy = d.spoof_offset
            n = math.hypot(ox, oy)
            k = d.spoof_walk / n if n > 1e-9 else 0.0
            d.spoof_offset = (ox * k, oy * k)
            return
        tx, ty = s.offset_x_m, s.offset_y_m
        n = math.hypot(tx, ty)
        k = min(1.0, d.spoof_walk / n) if n > 1e-9 else 0.0
        d.spoof_offset = (tx * k, ty * k)

    def _detect(self, d: _Drone, ts: float, tel: Telemetry, drop: float) -> None:
        """Raise anomalies the way a forecasting detector would, from simple rules."""
        found: dict[str, tuple[str, float | None]] = {}
        if ts >= FORECAST_EVERY_S:
            if tel.sat_count == 0:
                found["signal_loss"] = ("sat_count", float(tel.sat_count))
            elif drop > 6.0 and tel.avg_cn0 is not None:
                found["jamming_suspected"] = ("avg_cn0", tel.avg_cn0)
            if math.hypot(*d.spoof_offset) > 15.0 and tel.cn0_std is not None and tel.cn0_std < 1.0:
                found["spoofing_suspected"] = ("cn0_std", tel.cn0_std)
        for kind in list(d.raised):
            if kind not in found:
                del d.raised[kind]
        for kind, (signal, observed) in found.items():
            nominal, half = BASELINE[signal]
            lo, hi = nominal - half, nominal + half
            score = 0.0 if observed is None else max(lo - observed, observed - hi) / (hi - lo)
            msg = {
                "signal_loss": f"{d.cfg.id}: no satellites tracked, signal lost",
                "jamming_suspected": f"{d.cfg.id}: signal strength {observed:.1f} dB-Hz, "
                f"far below the forecast {nominal:.1f}",
                "spoofing_suspected": f"{d.cfg.id}: satellites suspiciously alike "
                f"(spread {observed:.2f} dB, forecast {nominal:.1f}) while position drifts",
            }[kind]
            a = Anomaly(
                ts=ts,
                drone_id=d.cfg.id,
                signal=signal,
                kind=kind,  # type: ignore[arg-type]
                score=round(score, 2),
                observed=observed,
                predicted=nominal,
                lo=lo,
                hi=hi,
                message=msg,
            )
            if kind not in d.raised:
                self._alerts.append(a)
                del self._alerts[:-ALERT_LOG_MAX]
            d.raised[kind] = a

    def _forecast(self, d: _Drone, ts: float) -> None:
        if ts < FORECAST_EVERY_S or ts - d.forecast_ts < FORECAST_EVERY_S:
            return
        d.forecast_ts = ts
        bands = []
        for i, (signal, (nominal, half)) in enumerate(BASELINE.items()):
            med = [
                nominal + 0.25 * half * math.sin((ts + k) / 11.0 + i) for k in range(FORECAST_STEPS)
            ]
            # the band widens with the horizon
            w = [half * (0.8 + 0.5 * k / FORECAST_STEPS) for k in range(FORECAST_STEPS)]
            bands.append(
                ForecastBand(
                    drone_id=d.cfg.id,
                    signal=signal,
                    issued_ts=ts,
                    start_ts=ts + 1.0,
                    step_s=1.0,
                    median=med,
                    lo=[m - x for m, x in zip(med, w, strict=True)],
                    hi=[m + x for m, x in zip(med, w, strict=True)],
                )
            )
        d.forecasts = bands


def add_demo_spoofer(sim: FakeSimulation) -> None:
    """Put a spoofer on the first drone's route, about 1/4 of the way along it."""
    if not sim._drones or sim._spoofers:
        return
    (x0, y0), (x1, y1) = (sim.scenario.drones[0].waypoints + [(0.0, 0.0)])[:2]
    sim.add_spoofer(
        SpooferConfig(
            id="spoof-demo",
            x=x0 + (x1 - x0) * 0.25,
            y=y0 + (y1 - y0) * 0.25,
            radius_m=450.0,
            offset_x_m=0.0,
            offset_y_m=350.0,
            drift_mps=6.0,
        )
    )
