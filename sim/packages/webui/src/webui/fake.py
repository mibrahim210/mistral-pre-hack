"""A stand-in for ``runner.Simulation`` so the UI can be built and demoed alone.

Honours the same interface as the real simulation (see ``webui.app.SimLike``) and produces
plausible snapshots: drones follow their waypoints, signal quality drops near jammers, and the
estimated position drifts from the truth when there is no fix. With ``operator.auto_hold`` a
drone that raises a fresh anomaly while flying its mission is held and an incident is opened;
the local stub agent "answers" a few ticks later.
"""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from operator_station.agent import (
    IncidentContext,
    StubAgent,
    SwarmDecisionContext,
    summarize_telemetry,
)
from operator_station.triangulator import (
    RFMapper,
    compute_bypass_waypoints,
    compute_fallback_waypoints,
    compute_ml_transit_info,
    compute_probe_waypoints,
    compute_retarget_waypoints,
    sort_emitters_for_swarm,
    summarize_rf_map,
)
from sim_core import (
    Anomaly,
    BandInterference,
    DroneConfig,
    DroneState,
    DroneView,
    EmitterEstimate,
    ForecastBand,
    Incident,
    Interference,
    JammerConfig,
    JammerInfo,
    NavMode,
    OperatorMode,
    Scenario,
    SpoofEffect,
    SpooferConfig,
    SpooferInfo,
    SwarmConfig,
    SwarmDecision,
    Telemetry,
    WorldSnapshot,
    expand_swarm,
    expand_swarms,
    load_scenario,
)

NOMINAL_CN0 = 39.5
N_SATS = 22
DEGRADE_FACTOR = 2.5  # degrade radius = deny radius * factor
LANDING_TICKS = 5
FORECAST_EVERY_S = 5.0
FORECAST_STEPS = 30
ALERT_LOG_MAX = 50
AGENT_TICKS = 3  # an incident stays "analyzing" this many ticks
HISTORY_ROWS = 120  # telemetry kept per drone for the stub agent
INCIDENTS_SHOWN = 20
# signal -> (nominal level, half width of the forecast band)
BASELINE = {"avg_cn0": (NOMINAL_CN0, 1.6), "cn0_std": (2.0, 0.8), "sat_count": (float(N_SATS), 3.0)}


@dataclass
class _Drone:
    cfg: DroneConfig
    route: list[tuple[float, float]]  # current waypoints (the configured ones until rerouted)
    x: float
    y: float
    est_x: float
    est_y: float
    rng: random.Random
    mode: str = "MISSION"
    nav_mode: NavMode = "GNSS"
    ml_drift_est_m: float = 0.0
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
    loop: bool = False
    rerouted: bool = False
    edge_streak: int = 0
    cleared: bool = False
    orig_route: list[tuple[float, float]] = field(default_factory=list)
    history: deque[Telemetry] = field(default_factory=lambda: deque(maxlen=HISTORY_ROWS))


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
        expanded = expand_swarms(scenario)
        for i, cfg in enumerate(expanded):
            self._drones[cfg.id] = self._make_drone(cfg, scenario.seed + i)
        self._spoofers: dict[str, SpooferConfig] = {s.id: s for s in scenario.spoofers}
        self._alerts: list[Anomaly] = []
        self._last: WorldSnapshot | None = None
        self._incidents: dict[str, Incident] = {}
        self._open: dict[str, str] = {}  # drone_id -> open incident id
        self._agent_wait: dict[str, int] = {}  # incident id -> ticks left "analyzing"
        self._mode: OperatorMode = scenario.operator.mode
        self._mapper = RFMapper(
            world_width_m=scenario.world.width_m,
            world_height_m=scenario.world.height_m,
            cell_size_m=scenario.operator.rf_cell_size_m,
        )
        self._emitters: list[EmitterEstimate] = []
        self._decisions: dict[str, SwarmDecision] = {}
        self._open_decisions: dict[str, str] = {}
        self._retargets: dict[str, str] = {}
        self._probe_drones: dict[str, set[str]] = {}

    @staticmethod
    def _make_drone(cfg: DroneConfig, seed: int) -> _Drone:
        rng = random.Random(seed)
        wx, wy = cfg.waypoints[0]
        ang = rng.uniform(0, 2 * math.pi)
        wps = [(float(x), float(y)) for x, y in cfg.waypoints]
        return _Drone(
            cfg,
            list(wps),
            wx,
            wy,
            wx,
            wy,
            rng,
            wind=(cfg.wind_mps * math.cos(ang), cfg.wind_mps * math.sin(ang)),
            target=1 if len(cfg.waypoints) > 1 else 0,
            loop=cfg.loop,
            orig_route=list(wps),
        )

    @classmethod
    def from_file(cls, path: str | Path) -> FakeSimulation:
        return cls(load_scenario(path))

    # ---- time ----------------------------------------------------------
    @property
    def now(self) -> float:
        return self.ticks * self.scenario.dt

    @property
    def finished(self) -> bool:
        """Same rule as the real simulation: a duration wins, else all drones done."""
        dur = self.scenario.duration_s
        if dur is not None:
            return self.now > dur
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

    def add_drone(self, config: DroneConfig) -> None:
        if config.id in self._drones:
            raise ValueError(f"drone id already used: {config.id}")
        d = self._make_drone(config, self.scenario.seed + len(self._drones))
        if len(d.route) == 1 and not d.loop:
            d.mode = "ARRIVED"  # only a start position: it waits for an itinerary
        self._drones[config.id] = d

    def remove_drone(self, drone_id: str) -> None:
        del self._drones[drone_id]  # KeyError when unknown
        incident_id = self._open.pop(drone_id, None)
        if incident_id is not None:
            inc = self._incidents[incident_id]
            inc.status, inc.resolved_ts = "dismissed", self.now
            self._agent_wait.pop(incident_id, None)

    def send_command(self, drone_id: str, action: str) -> None:
        d = self._drones[drone_id]  # KeyError when unknown
        if action == "HOLD" and d.mode == "MISSION":
            d.mode = "HOLD"
        elif action == "RESUME" and d.mode == "HOLD":
            d.mode = "MISSION"
            d.cleared = True
        elif action == "LAND" and d.mode in ("MISSION", "HOLD"):
            d.mode = "LANDING"
            d.landing_left = LANDING_TICKS

    def set_nav_mode(self, drone_id: str, nav_mode: NavMode) -> None:
        d = self._drones[drone_id]  # KeyError when unknown
        if d.mode not in ("LANDING", "LANDED"):
            d.nav_mode = nav_mode
            if nav_mode == "ML_NAV":
                d.cleared = True

    def add_swarm(self, config: SwarmConfig) -> list[str]:
        default_edge = (
            self._mode == "triangulate_map" or self.scenario.operator.immediate_edge_stop
        )
        members = expand_swarm(config, self.scenario.world, default_edge_stop=default_edge)
        for cfg in members:
            if cfg.id in self._drones:
                raise ValueError(f"drone id already used: {cfg.id}")
        added: list[str] = []
        for cfg in members:
            self.add_drone(cfg)
            added.append(cfg.id)
        return added

    def send_swarm_command(
        self, swarm_id: str, action: str, nav_mode: NavMode | None = None
    ) -> list[str]:
        members = [did for did, d in self._drones.items() if d.cfg.swarm_id == swarm_id]
        if not members:
            raise KeyError(swarm_id)
        if action == "SET_NAV_MODE":
            if nav_mode is None:
                raise ValueError("SET_NAV_MODE requires nav_mode")
            for did in members:
                self.set_nav_mode(did, nav_mode)
        else:
            for did in members:
                self.send_command(did, action)
        return members

    def set_mode(self, mode: OperatorMode) -> None:
        self._mode = mode
        if mode == "triangulate_map":
            self._emitters = self._mapper.triangulate(self.now)
        else:
            for d in self._drones.values():
                d.edge_streak = 0

    def execute_decision(self, decision_id: str, option_id: str) -> SwarmDecision:
        dec = self._decisions[decision_id]  # KeyError if unknown
        if dec.status not in ("mapping", "analyzing", "awaiting_decision"):
            raise ValueError(f"decision {decision_id} is already {dec.status}")
        opt = next((o for o in dec.options if o.option_id == option_id), None)
        if opt is None:
            raise KeyError(option_id)
        per = opt.per_drone_waypoints or {}
        dids = [did for did in opt.drone_ids if did in self._drones] or list(self._drones)
        if opt.kind in ("FALLBACK", "REROUTE_BYPASS"):
            for did in dids:
                wps = per.get(did) or opt.waypoints
                if wps:
                    self.set_nav_mode(did, "GNSS")
                    self.set_route(did, list(wps))
                    self._drones[did].cleared = True
        elif opt.kind == "RETARGET_EMITTER":
            eid = opt.target_emitter_id or (dec.emitters[0].emitter_id if dec.emitters else None)
            for did in dids:
                wps = per.get(did) or opt.waypoints
                if wps:
                    self.set_nav_mode(did, "ML_NAV")
                    self.set_route(did, list(wps))
                    self._drones[did].cleared = True
                    if eid:
                        self._retargets[did] = eid
        elif opt.kind == "PROCEED_ML_NAV":
            for did in dids:
                d = self._drones[did]
                self.set_nav_mode(did, "ML_NAV")
                d.cleared = True
                wps = per.get(did)
                if wps:
                    self.set_route(did, list(wps))
                elif d.mode == "ARRIVED" or (d.orig_route and d.route != d.orig_route):
                    fallback_wps = (d.orig_route[-1:] if d.orig_route else None) or opt.waypoints
                    if fallback_wps:
                        self.set_route(did, list(fallback_wps))
                elif d.mode == "HOLD":
                    self.send_command(did, "RESUME")
        elif opt.kind == "PROBE_TRIANGULATE":
            launched: set[str] = set()
            for did in dids:
                wps = per.get(did) or opt.waypoints
                if wps:
                    self.set_nav_mode(did, "GNSS")
                    self.set_route(did, list(wps))
                    self._drones[did].cleared = True
                    launched.add(did)
            dec.chosen_option_id = opt.option_id
            dec.status = "mapping"
            dec.updated_ts = self.now
            self._probe_drones[dec.decision_id] = launched
            return dec.model_copy(deep=True)
        dec.chosen_option_id = opt.option_id
        dec.status = "executed"
        dec.resolved_ts = self.now
        dec.updated_ts = self.now
        self._open_decisions.pop(dec.swarm_id, None)
        self._probe_drones.pop(dec.decision_id, None)
        return dec.model_copy(deep=True)

    def reanalyze_decision(self, decision_id: str) -> SwarmDecision:
        dec = self._decisions[decision_id]
        if dec.status not in ("mapping", "analyzing", "awaiting_decision"):
            raise ValueError(f"decision {decision_id} is already {dec.status}")
        self._analyze_decision(dec, self.now)
        return dec.model_copy(deep=True)

    def dismiss_decision(self, decision_id: str, resume: bool = True) -> SwarmDecision:
        dec = self._decisions[decision_id]
        if dec.status not in ("mapping", "analyzing", "awaiting_decision"):
            raise ValueError(f"decision {decision_id} is already {dec.status}")
        dec.status = "dismissed"
        dec.resolved_ts = self.now
        dec.updated_ts = self.now
        self._open_decisions.pop(dec.swarm_id, None)
        if resume:
            for did in dec.affected_drones:
                if did in self._drones:
                    self._drones[did].cleared = True
                    self.send_command(did, "RESUME")
        return dec.model_copy(deep=True)

    def set_route(self, drone_id: str, waypoints: list[tuple[float, float]]) -> None:
        d = self._drones[drone_id]  # KeyError when unknown
        if not waypoints:
            raise ValueError("a route needs at least one waypoint")
        if d.mode in ("LANDING", "LANDED"):
            raise ValueError(f"{drone_id} is {d.mode.lower()}: it cannot take a route")
        d.route = [(float(x), float(y)) for x, y in waypoints]
        d.loop, d.rerouted, d.target, d.mode = False, True, 0, "MISSION"
        incident_id = self._open.pop(drone_id, None)
        if incident_id is not None:
            inc = self._incidents[incident_id]
            inc.status, inc.resolved_ts, inc.new_route = "resolved", self.now, list(d.route)

    def dismiss_incident(self, incident_id: str, resume: bool = True) -> None:
        inc = self._incidents[incident_id]  # KeyError when unknown
        if inc.status not in ("analyzing", "awaiting_route"):
            raise ValueError(f"incident {incident_id} is already {inc.status}")
        inc.status, inc.resolved_ts = "dismissed", self.now
        self._open.pop(inc.drone_id, None)
        if resume:
            self.send_command(inc.drone_id, "RESUME")

    # ---- stepping ------------------------------------------------------
    def step(self) -> WorldSnapshot:
        dt = 0.0 if self.ticks == 0 else self.scenario.dt
        self._run_agent()
        self._last = self._build(self.now, dt)
        self.ticks += 1
        return self._last

    def snapshot(self) -> WorldSnapshot:
        if self._last is None:
            return self._build(0.0, 0.0, commit=False)
        # jammer and spoofer lists may have changed since the last step
        # so may routes and incidents
        # and so may the fleet: a drone added since has no view yet, a removed one is dropped
        last = {v.state.drone_id: v for v in self._last.drones}
        ts = self._last.ts
        jammers = [j for j in self._jammers.values() if self._jammer_active(j, ts)]
        drones = []
        for drone_id, d in self._drones.items():
            v = last.get(drone_id) or self._view(d, ts, 0.0, jammers, False)
            drones.append(
                v.model_copy(
                    update={
                        "state": v.state.model_copy(
                            update={
                                "mode": d.mode,
                                "nav_mode": d.nav_mode,
                                "swarm_id": d.cfg.swarm_id,
                            }
                        ),
                        "waypoints": list(d.route),
                        "target_index": _target(d),
                    }
                )
            )
        tri = self._mode == "triangulate_map"
        return self._last.model_copy(
            update={
                "jammers": self._jammer_info(self._last.ts),
                "spoofers": self._spoofer_info(self._last.ts),
                "drones": drones,
                "incidents": self._incident_list(),
                "mode": self._mode,
                "emitter_estimates": [e.model_copy(deep=True) for e in self._emitters] if tri else [],
                "rf_map": self._mapper.rf_map() if tri else [],
                "rf_cell_size_m": self.scenario.operator.rf_cell_size_m,
                "swarm_decisions": [x.model_copy(deep=True) for x in self._decisions.values()] if tri else [],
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
        wps = d.route
        if len(wps) == 1 and not d.rerouted and not d.loop:  # a start position: nowhere to go
            d.mode, d.speed = "ARRIVED", 0.0
            return
        eff_speed = (
            d.cfg.speed_mps * d.cfg.ml_speed_factor if d.nav_mode == "ML_NAV" else d.cfg.speed_mps
        )
        remaining = eff_speed * dt
        d.speed = eff_speed if dt > 0 else 0.0
        while remaining > 1e-9:
            tx, ty = wps[d.target]
            dist = math.hypot(tx - d.x, ty - d.y)
            if dist <= remaining:
                d.x, d.y = tx, ty
                remaining -= dist
                if d.target + 1 < len(wps):
                    d.target += 1
                elif d.loop and len(wps) > 1:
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
        if commit and self._mode == "triangulate_map":
            if int(ts) % max(1, int(self.scenario.operator.triangulate_every_s)) == 0:
                self._emitters = self._mapper.triangulate(ts)
            self._tick_decisions(ts)
        tri = self._mode == "triangulate_map"
        return WorldSnapshot(
            ts=ts,
            width_m=self.scenario.world.width_m,
            height_m=self.scenario.world.height_m,
            drones=views,
            jammers=self._jammer_info(ts),
            spoofers=self._spoofer_info(ts),
            alerts=list(self._alerts),
            incidents=self._incident_list(),
            store="memory",
            mode=self._mode,
            emitter_estimates=[e.model_copy(deep=True) for e in self._emitters] if tri else [],
            rf_map=self._mapper.rf_map() if tri else [],
            rf_cell_size_m=self.scenario.operator.rf_cell_size_m,
            swarm_decisions=[x.model_copy(deep=True) for x in self._decisions.values()] if tri else [],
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
            if d.nav_mode == "ML_NAV":
                if dt > 0 and d.mode == "MISSION":
                    sig = d.cfg.ml_drift_mps * math.sqrt(dt)
                    d.est_x = d.x + rng.gauss(0, sig)
                    d.est_y = d.y + rng.gauss(0, sig)
                    d.ml_drift_est_m = round(math.hypot(d.ml_drift_est_m, sig * math.sqrt(2.0)), 2)
                else:
                    d.est_x, d.est_y = d.x, d.y
            elif fix:
                ox, oy = d.spoof_offset
                d.est_x = d.x + ox + rng.gauss(0, cfg.pos_noise_m)
                d.est_y = d.y + oy + rng.gauss(0, cfg.pos_noise_m)
                d.ml_drift_est_m = 0.0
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
            target_index=_target(d),
            nav_mode=d.nav_mode,
            swarm_id=d.cfg.swarm_id,
            ml_drift_est_m=d.ml_drift_est_m,
        )
        state = DroneState(
            ts=ts,
            drone_id=d.cfg.id,
            x=d.x,
            y=d.y,
            heading_rad=d.heading,
            speed_mps=d.speed,
            mode=d.mode,  # type: ignore[arg-type]
            nav_mode=d.nav_mode,
            swarm_id=d.cfg.swarm_id,
        )
        if commit:
            d.telemetry = tel
            d.history.append(tel)
            self._mapper.ingest_one(tel)
            if self._mode == "triangulate_map":
                self._check_edge_stop(d, ts, tel)
            self._detect(d, ts, tel, drop)
            self._forecast(d, ts)
        return DroneView(
            state=state,
            telemetry=tel,
            interference=Interference(ts=ts, drone_id=d.cfg.id, bands=bands, spoof=spoof),
            waypoints=list(d.route),
            target_index=_target(d),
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
        fresh: list[Anomaly] = []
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
                fresh.append(a)
            d.raised[kind] = a
        if fresh:
            self._on_fresh(d, ts, tel, fresh)

    def _check_edge_stop(self, d: _Drone, ts: float, tel: Telemetry) -> None:
        if d.nav_mode == "ML_NAV" or d.mode != "MISSION":
            return
        baseline = self._mapper.drone_baseline(d.cfg.id)
        thresh = self.scenario.operator.edge_cn0_drop_db
        degraded = (not tel.fix_valid) or (tel.avg_cn0 is None) or (tel.avg_cn0 < baseline - thresh)
        spoofed = (
            tel.fix_valid
            and tel.avg_cn0 is not None
            and tel.cn0_std is not None
            and tel.cn0_std < 0.65
            and tel.avg_cn0 > baseline + 1.5
        )
        anomalous = degraded or spoofed
        if d.cleared:
            if not anomalous:
                d.cleared = False
            return
        if anomalous:
            d.edge_streak += 1
            if d.edge_streak >= self.scenario.operator.edge_persist_s:
                d.mode = "HOLD"
                d.edge_streak = 0
                self._open_swarm_decision(d, ts)
        else:
            d.edge_streak = 0

    def _open_swarm_decision(self, d: _Drone, ts: float) -> None:
        sid = d.cfg.swarm_id or "fleet"
        open_id = self._open_decisions.get(sid)
        if open_id is not None:
            dec = self._decisions[open_id]
            if d.cfg.id not in dec.affected_drones:
                dec.affected_drones = [*dec.affected_drones, d.cfg.id]
            dec.updated_ts = ts
            return
        self._emitters = self._mapper.triangulate(ts)
        dec_id = f"dec-{len(self._decisions) + 1}-{sid}"
        dec = SwarmDecision(
            decision_id=dec_id,
            swarm_id=sid,
            opened_ts=ts,
            updated_ts=ts,
            status="mapping",
            affected_drones=[d.cfg.id],
            emitters=[e.model_copy(deep=True) for e in self._emitters],
        )
        self._decisions[dec_id] = dec
        self._open_decisions[sid] = dec_id

    def _tick_decisions(self, ts: float) -> None:
        for did, eid in list(self._retargets.items()):
            d = self._drones.get(did)
            em = next((e for e in self._emitters if e.emitter_id == eid), None)
            if d is None or em is None:
                continue
            dist = math.hypot(d.est_x - em.x, d.est_y - em.y)
            if dist <= 120.0 or (d.mode == "ARRIVED" and dist <= 320.0):
                tel = d.telemetry
                baseline = self._mapper.drone_baseline(did)
                if em.kind == "spoofer":
                    confirmed = (
                        tel is not None
                        and tel.fix_valid
                        and tel.avg_cn0 is not None
                        and tel.cn0_std is not None
                        and tel.cn0_std < 0.65
                        and tel.avg_cn0 > baseline + 1.5
                    )
                else:
                    confirmed = (
                        tel is None
                        or (not tel.fix_valid)
                        or (tel.avg_cn0 is None)
                        or (tel.sat_count < 6)
                        or ((baseline - tel.avg_cn0) >= 8.0)
                    )
                if confirmed:
                    self._mapper.confirm_emitter(eid)
                    self._emitters = self._mapper.triangulate(ts)
                    for dec in self._decisions.values():
                        dec.emitters = [
                            e.model_copy(update={"status": "confirmed"})
                            if e.emitter_id == eid
                            else e
                            for e in dec.emitters
                        ]
                d.mode = "HOLD"
                del self._retargets[did]
        for dec_id in list(self._open_decisions.values()):
            dec = self._decisions[dec_id]
            dec.emitters = [e.model_copy(deep=True) for e in self._emitters]
            if dec.status == "mapping":
                probes = self._probe_drones.get(dec_id)
                if probes:
                    probes_done = all(
                        (pd := self._drones.get(pid)) is None
                        or pd.mode in ("HOLD", "ARRIVED", "LANDED")
                        for pid in probes
                    )
                    if probes_done or (ts - dec.updated_ts) >= 180.0:
                        self._probe_drones.pop(dec_id, None)
                        self._analyze_decision(dec, ts)
                elif (
                    ts - dec.opened_ts >= self.scenario.operator.decision_collect_s
                    or len(dec.affected_drones) >= 3
                ):
                    self._analyze_decision(dec, ts)

    def _analyze_decision(self, dec: SwarmDecision, ts: float) -> None:
        self._emitters = self._mapper.triangulate(ts)
        members = [
            d for d in self._drones.values() if (d.cfg.swarm_id or "fleet") == dec.swarm_id
        ] or list(self._drones.values())
        w, h = self.scenario.world.width_m, self.scenario.world.height_m
        drones_summary = [
            {
                "drone_id": d.cfg.id,
                "mode": d.mode,
                "nav_mode": d.nav_mode,
                "x": round(d.est_x, 1),
                "y": round(d.est_y, 1),
                "fix_valid": d.telemetry.fix_valid if d.telemetry else True,
                "avg_cn0": d.telemetry.avg_cn0 if d.telemetry else None,
            }
            for d in members
        ]
        ordered = sort_emitters_for_swarm(self._emitters, drones_summary)
        dec.emitters = [e.model_copy(deep=True) for e in ordered]
        target = (
            members[0].orig_route[-1]
            if members and members[0].orig_route
            else (members[0].route[-1] if members and members[0].route else None)
        )
        ml_per = {
            d.cfg.id: (list(d.orig_route[d.target :]) if d.route == d.orig_route and d.target < len(d.orig_route) else d.orig_route[-1:])
            for d in members
            if d.orig_route
        }
        rf = self._mapper.rf_map()
        ml_info = compute_ml_transit_info(drones_summary, ordered, target)
        if ml_per:
            ml_info["per_drone_waypoints"] = ml_per
        cand = {
            "fallback": compute_fallback_waypoints(drones_summary, ordered, w, h),
            "bypass": compute_bypass_waypoints(drones_summary, ordered, target, rf, w, h),
            "retargets": {
                e.emitter_id: compute_retarget_waypoints(e, drones_summary, w, h)
                for e in ordered
            },
            "ml_nav": ml_info,
            "probe": (
                compute_probe_waypoints(drones_summary, ordered[0], w, h)
                if ordered
                else None
            ),
        }
        ctx = SwarmDecisionContext(
            swarm_id=dec.swarm_id,
            ts=ts,
            world_width_m=w,
            world_height_m=h,
            mission_target=target,
            drones=drones_summary,
            emitters=list(ordered),
            rf_map_summary=summarize_rf_map(rf, ordered, w, h),
            candidate_actions=cand,
        )
        ans = StubAgent().analyze_swarm(ctx)
        dec.agent = "stub"
        dec.summary = ans.summary
        dec.analysis = ans.analysis
        dec.recommended_option_id = ans.recommended_option_id
        dec.options = ans.options
        dec.status = "awaiting_decision"
        dec.updated_ts = ts

    # ---- incidents -------------------------------------------------------
    def _on_fresh(self, d: _Drone, ts: float, tel: Telemetry, fresh: list[Anomaly]) -> None:
        """Hold the drone and open an incident, or add to the one already open."""
        if self._mode == "triangulate_map":
            return
        open_id = self._open.get(d.cfg.id)
        if open_id is not None:
            inc = self._incidents[open_id]
            inc.anomalies = [*inc.anomalies, *fresh]
            return
        if not self.scenario.operator.auto_hold or d.mode != "MISSION":
            return
        d.mode = "HOLD"
        incident_id = f"inc-{len(self._incidents) + 1}-{d.cfg.id}"
        self._incidents[incident_id] = Incident(
            incident_id=incident_id,
            drone_id=d.cfg.id,
            opened_ts=ts,
            status="analyzing",
            anomalies=list(fresh),
            hold_x=tel.x,
            hold_y=tel.y,
            route=list(d.route),
            target_index=tel.target_index,
        )
        self._open[d.cfg.id] = incident_id
        self._agent_wait[incident_id] = AGENT_TICKS

    def _run_agent(self) -> None:
        for incident_id, left in list(self._agent_wait.items()):
            if left > 1:
                self._agent_wait[incident_id] = left - 1
                continue
            del self._agent_wait[incident_id]
            inc = self._incidents[incident_id]
            d = self._drones[inc.drone_id]
            answer = StubAgent().analyze(
                IncidentContext(
                    drone_id=inc.drone_id,
                    ts=inc.opened_ts,
                    route=inc.route,
                    target_index=inc.target_index,
                    hold_x=inc.hold_x,
                    hold_y=inc.hold_y,
                    anomalies=inc.anomalies,
                    telemetry=summarize_telemetry(list(d.history)),
                )
            )
            inc.agent = "stub"
            for key, value in answer.model_dump().items():
                setattr(inc, key, value)
            if inc.status == "analyzing":
                inc.status = "awaiting_route"

    def _incident_list(self) -> list[Incident]:
        items = list(self._incidents.values())
        open_ids = {i.incident_id for i in items if i.status in ("analyzing", "awaiting_route")}
        closed = [i.incident_id for i in items if i.incident_id not in open_ids]
        keep = open_ids | set(closed[len(closed) - max(0, INCIDENTS_SHOWN - len(open_ids)) :])
        return [i.model_copy(deep=True) for i in items if i.incident_id in keep]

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


def _target(d: _Drone) -> int | None:
    return d.target if d.mode in ("MISSION", "HOLD") else None


def add_demo_spoofer(sim: FakeSimulation) -> None:
    """Put a spoofer on the first drone's route, about 1/4 of the way along it."""
    if not sim._drones or sim._spoofers:
        return
    first_route = next(iter(sim._drones.values())).route
    (x0, y0), (x1, y1) = (list(first_route) + [(0.0, 0.0)])[:2]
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
