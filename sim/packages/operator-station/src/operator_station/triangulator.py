"""Multi-drone RF triangulation, 2D interference mapping, and geometric option generators.

Strict ground-truth isolation invariant: every input here is derived strictly from drone
``Telemetry`` (reported positions, C/N0, satellite counts, fix validity). This module never
reads ``DroneState`` or ``JammerConfig``.
"""

from __future__ import annotations

import base64
import math
import statistics
import struct
import zlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sim_core import EmitterEstimate, MapCell, Telemetry, physics

DEGRADED_DROP_DB = 1.5
BIN_SIZE_M = 40.0
CLEAN_BIN_SIZE_M = 120.0
PRIOR_N_MEAN = 3.5
PRIOR_N_STD = 1.0
PRIOR_A_MEAN = 130.0
PRIOR_A_STD = 80.0
CHI2_95_SCALE = 2.447746830680816  # sqrt(chi^2_{2, 0.95})
MIN_UNCERTAINTY_M = 35.0
MAX_UNCERTAINTY_M = 2500.0
CLUSTER_LINK_DIST_M = 1800.0
CLEAN_CHORD_MARGIN_M = 220.0


@dataclass
class _SpatialBin:
    drone_id: str
    kind: str  # "degraded" | "denied" | "clean"
    sum_x: float = 0.0
    sum_y: float = 0.0
    sum_cn0: float = 0.0
    sum_drop: float = 0.0
    sum_sats: float = 0.0
    count: int = 0
    last_ts: float = 0.0

    def add(self, x: float, y: float, cn0: float | None, drop: float, sats: int, ts: float) -> None:
        self.sum_x += x
        self.sum_y += y
        if cn0 is not None:
            self.sum_cn0 += cn0
        self.sum_drop += drop
        self.sum_sats += sats
        self.count += 1
        self.last_ts = max(self.last_ts, ts)

    @property
    def x(self) -> float:
        return self.sum_x / self.count

    @property
    def y(self) -> float:
        return self.sum_y / self.count

    @property
    def mean_cn0(self) -> float:
        return self.sum_cn0 / self.count

    @property
    def mean_drop(self) -> float:
        return self.sum_drop / self.count

    @property
    def mean_sats(self) -> float:
        return self.sum_sats / self.count


@dataclass
class _GridCellAcc:
    gx: int
    gy: int
    status: str = "clean"
    sum_drop: float = 0.0
    samples: int = 0
    sum_anom_drop: float = 0.0
    anom_samples: int = 0


@dataclass
class _DroneTrack:
    clean_cn0_samples: list[float] = field(default_factory=list)
    clean_sat_samples: list[int] = field(default_factory=list)
    baseline_cn0: float = physics.NOMINAL_CN0_DBHZ
    baseline_sats: float = 22.0
    last_clean_pos: tuple[float, float] | None = None
    last_valid_ts: float | None = None
    spoofed_until_ts: float = -1.0
    spoof_entry_pos: tuple[float, float] | None = None
    spoof_entry_ts: float | None = None


@dataclass
class _ObsPoint:
    x: float
    y: float
    kind: str  # "degraded" | "denied"
    js_db: float | None
    weight: float
    drone_id: str
    samples: int


_STATUS_PRIORITY = {"clean": 0, "degraded": 1, "denied": 2, "spoofed": 3}


class RFMapper:
    """Ingests drone telemetry to build a 2D RF interference map and triangulate emitters."""

    def __init__(
        self,
        world_width_m: float = 6000.0,
        world_height_m: float = 4000.0,
        cell_size_m: float = 150.0,
    ) -> None:
        self.world_width_m = float(world_width_m)
        self.world_height_m = float(world_height_m)
        self.cell_size_m = max(10.0, float(cell_size_m))
        self._tracks: dict[str, _DroneTrack] = {}
        self._degraded_bins: dict[tuple[str, int, int], _SpatialBin] = {}
        self._denied_bins: dict[tuple[str, int, int], _SpatialBin] = {}
        self._clean_bins: dict[tuple[str, int, int], _SpatialBin] = {}
        self._spoof_entries: dict[tuple[str, int, int], tuple[float, float]] = {}
        self._grid: dict[tuple[int, int], _GridCellAcc] = {}
        self._known_emitters: dict[str, tuple[float, float, str]] = {}  # id -> (x, y, kind)
        self._confirmed_emitters: set[str] = set()
        self._next_jam_num = 1
        self._next_spoof_num = 1
        self._last_estimates: list[EmitterEstimate] = []

    def drone_baseline(self, drone_id: str) -> float:
        tr = self._tracks.get(drone_id)
        return tr.baseline_cn0 if tr is not None else physics.NOMINAL_CN0_DBHZ

    def confirm_emitter(self, emitter_id: str) -> None:
        self._confirmed_emitters.add(emitter_id)
        for i, est in enumerate(self._last_estimates):
            if est.emitter_id == emitter_id:
                self._last_estimates[i] = est.model_copy(update={"status": "confirmed"})

    def _record_spoof_entry(self, drone_id: str, px: float, py: float) -> None:
        key = (drone_id, math.floor(px / CLEAN_BIN_SIZE_M), math.floor(py / CLEAN_BIN_SIZE_M))
        self._spoof_entries.setdefault(key, (px, py))
        self._update_grid(px, py, "spoofed", 0.0)

    def mark_spoofed(self, drone_id: str, ts: float, duration_s: float = 30.0) -> None:
        tr = self._tracks.setdefault(drone_id, _DroneTrack())
        tr.spoofed_until_ts = max(tr.spoofed_until_ts, ts + duration_s)
        if tr.spoof_entry_pos is None and tr.last_clean_pos is not None:
            tr.spoof_entry_pos = tr.last_clean_pos
            tr.spoof_entry_ts = ts
            self._record_spoof_entry(drone_id, tr.spoof_entry_pos[0], tr.spoof_entry_pos[1])

    def ingest(self, rows: list[Telemetry]) -> None:
        for row in rows:
            self.ingest_one(row)

    def ingest_one(self, t: Telemetry) -> None:
        tr = self._tracks.setdefault(t.drone_id, _DroneTrack())
        baseline = tr.baseline_cn0

        # Check spoofing flag or strong single-tick spoofing signature (elevated + uniform C/N0).
        spoof_sig = (
            t.fix_valid
            and t.avg_cn0 is not None
            and t.cn0_std is not None
            and t.cn0_std < 0.65
            and t.avg_cn0 > baseline + 1.5
        )
        if spoof_sig or t.ts <= tr.spoofed_until_ts:
            if spoof_sig:
                tr.spoofed_until_ts = max(tr.spoofed_until_ts, t.ts + 15.0)
            if tr.spoof_entry_pos is None:
                tr.spoof_entry_pos = tr.last_clean_pos or (t.x, t.y)
                tr.spoof_entry_ts = t.ts
            px, py = tr.spoof_entry_pos
            self._record_spoof_entry(t.drone_id, px, py)
            return
        if tr.spoof_entry_pos is not None and t.ts > tr.spoofed_until_ts + 10.0:
            tr.spoof_entry_pos = None
            tr.spoof_entry_ts = None

        if not t.fix_valid or t.avg_cn0 is None or t.sat_count < 4:
            # Denied observation: keep position only if ML_NAV or shortly after fix loss
            # (avoids feeding heavily wind-drifted dead-reckoning positions).
            recent_fix = tr.last_valid_ts is not None and (t.ts - tr.last_valid_ts) <= 15.0
            if t.nav_mode == "ML_NAV" or recent_fix or tr.last_valid_ts is None:
                drop_est = max(0.0, baseline - physics.TRACKING_THRESHOLD_DBHZ)
                bx = math.floor(t.x / BIN_SIZE_M)
                by = math.floor(t.y / BIN_SIZE_M)
                key = (t.drone_id, bx, by)
                b = self._denied_bins.get(key)
                if b is None:
                    b = _SpatialBin(drone_id=t.drone_id, kind="denied")
                    self._denied_bins[key] = b
                b.add(t.x, t.y, None, drop_est, t.sat_count, t.ts)
                self._update_grid(t.x, t.y, "denied", drop_est)
            return

        tr.last_valid_ts = t.ts
        # Update clean baseline only from strong full-constellation observations.
        if (
            len(tr.clean_cn0_samples) < 15
            and t.sat_count >= 12
            and t.avg_cn0 >= physics.NOMINAL_CN0_DBHZ - 3.5
            and (t.cn0_std is None or t.cn0_std >= 0.8)
        ):
            tr.clean_cn0_samples.append(t.avg_cn0)
            tr.clean_sat_samples.append(t.sat_count)
            tr.baseline_cn0 = statistics.median(tr.clean_cn0_samples)
            tr.baseline_sats = float(statistics.median(tr.clean_sat_samples))
            baseline = tr.baseline_cn0

        drop = max(0.0, baseline - t.avg_cn0)
        if drop >= DEGRADED_DROP_DB:
            bx = math.floor(t.x / BIN_SIZE_M)
            by = math.floor(t.y / BIN_SIZE_M)
            key = (t.drone_id, bx, by)
            b = self._degraded_bins.get(key)
            if b is None:
                b = _SpatialBin(drone_id=t.drone_id, kind="degraded")
                self._degraded_bins[key] = b
            b.add(t.x, t.y, t.avg_cn0, drop, t.sat_count, t.ts)
            self._update_grid(t.x, t.y, "degraded", drop)
        else:
            tr.last_clean_pos = (t.x, t.y)
            bx = math.floor(t.x / CLEAN_BIN_SIZE_M)
            by = math.floor(t.y / CLEAN_BIN_SIZE_M)
            key = (t.drone_id, bx, by)
            b = self._clean_bins.get(key)
            if b is None:
                b = _SpatialBin(drone_id=t.drone_id, kind="clean")
                self._clean_bins[key] = b
            b.add(t.x, t.y, t.avg_cn0, drop, t.sat_count, t.ts)
            self._update_grid(t.x, t.y, "clean", drop)

    def _update_grid(self, x: float, y: float, status: str, drop_db: float) -> None:
        gx = math.floor(x / self.cell_size_m)
        gy = math.floor(y / self.cell_size_m)
        acc = self._grid.get((gx, gy))
        if acc is None:
            acc = _GridCellAcc(gx=gx, gy=gy, status=status)
            self._grid[(gx, gy)] = acc
        if _STATUS_PRIORITY[status] > _STATUS_PRIORITY[acc.status]:
            acc.status = status
        acc.sum_drop += drop_db
        acc.samples += 1
        if status in ("degraded", "denied"):
            acc.sum_anom_drop += drop_db
            acc.anom_samples += 1

    def rf_map(self) -> list[MapCell]:
        out: list[MapCell] = []
        cs = self.cell_size_m
        for (gx, gy), acc in sorted(self._grid.items()):
            mean_drop = (
                acc.sum_anom_drop / acc.anom_samples
                if acc.status in ("degraded", "denied") and acc.anom_samples > 0
                else acc.sum_drop / max(1, acc.samples)
            )
            out.append(
                MapCell(
                    gx=gx,
                    gy=gy,
                    x=round((gx + 0.5) * cs, 1),
                    y=round((gy + 0.5) * cs, 1),
                    status=acc.status,  # type: ignore[arg-type]
                    mean_cn0_drop_db=round(mean_drop, 2),
                    samples=acc.samples,
                )
            )
        return out

    def _collect_observations(self) -> tuple[list[_ObsPoint], np.ndarray]:
        obs: list[_ObsPoint] = []
        # Count degraded bins per drone for balanced weighting.
        deg_per_drone: dict[str, int] = {}
        for b in self._degraded_bins.values():
            deg_per_drone[b.drone_id] = deg_per_drone.get(b.drone_id, 0) + 1

        for b in self._degraded_bins.values():
            tr = self._tracks.get(b.drone_id)
            base_cn0 = tr.baseline_cn0 if tr else physics.NOMINAL_CN0_DBHZ
            base_sats = tr.baseline_sats if tr else 22.0
            js = physics.safe_j_s_for_cn0(b.mean_cn0, base_cn0, min_drop_db=0.5)
            if js is None:
                continue
            # Full-constellation rim readings are uncensored; partial-constellation readings
            # carry slight upward bias so receive lower weight.
            censor_w = 1.0 if b.mean_sats >= 0.85 * base_sats else 0.4
            balance_w = min(1.0, 3.0 / max(1, deg_per_drone[b.drone_id]))
            obs.append(
                _ObsPoint(
                    x=b.x,
                    y=b.y,
                    kind="degraded",
                    js_db=js,
                    weight=censor_w * balance_w,
                    drone_id=b.drone_id,
                    samples=b.count,
                )
            )

        for b in self._denied_bins.values():
            obs.append(
                _ObsPoint(
                    x=b.x,
                    y=b.y,
                    kind="denied",
                    js_db=None,
                    weight=0.5,
                    drone_id=b.drone_id,
                    samples=b.count,
                )
            )

        clean_pts = np.array(
            [(b.x, b.y) for b in self._clean_bins.values()],
            dtype=float,
        )
        if clean_pts.size == 0:
            clean_pts = np.zeros((0, 2), dtype=float)
        return obs, clean_pts

    def _mean_baseline(self) -> float:
        vals = [tr.baseline_cn0 for tr in self._tracks.values() if tr.clean_cn0_samples]
        return float(statistics.median(vals)) if vals else physics.NOMINAL_CN0_DBHZ

    def _assign_emitter_id(self, x: float, y: float, kind: str, used: set[str]) -> str:
        best_id: str | None = None
        best_d = 1200.0
        for eid, (kx, ky, kkind) in self._known_emitters.items():
            if kkind != kind or eid in used:
                continue
            d = math.hypot(x - kx, y - ky)
            if d < best_d:
                best_d = d
                best_id = eid
        if best_id is None:
            if kind == "spoofer":
                best_id = f"EST-SPOOF-{self._next_spoof_num}"
                self._next_spoof_num += 1
            else:
                best_id = f"EST-JAM-{self._next_jam_num}"
                self._next_jam_num += 1
        self._known_emitters[best_id] = (x, y, kind)
        used.add(best_id)
        return best_id

    def triangulate(self, ts: float) -> list[EmitterEstimate]:
        obs, clean_pts = self._collect_observations()
        baseline = self._mean_baseline()
        estimates: list[EmitterEstimate] = []
        used_ids: set[str] = set()

        if obs:
            clusters = _cluster_observations(obs, clean_pts)
            # Refine clustering using residual-based split / merge so both wide single jammers
            # and closely spaced multi-jammer layouts resolve cleanly.
            solved = [
                _solve_jammer_cluster(
                    cl,
                    clean_pts,
                    baseline=baseline,
                    world_w=self.world_width_m,
                    world_h=self.world_height_m,
                )
                for cl in clusters
            ]
            # Try splitting any high-residual large cluster into 2 emitters.
            refined_clusters: list[tuple[list[_ObsPoint], _FitResult]] = []
            for cl, fit in zip(clusters, solved, strict=True):
                deg_cl = [p for p in cl if p.kind == "degraded"]
                if (
                    len(deg_cl) >= 6
                    and fit.rmse_db is not None
                    and (fit.rmse_db > 1.6 or fit.clean_violation_db > 1.8)
                    and _cluster_diameter(cl) > 1000.0
                ):
                    sub = _split_two_means(cl)
                    if sub is not None:
                        c1, c2 = sub
                        f1 = _solve_jammer_cluster(
                            c1,
                            clean_pts,
                            baseline=baseline,
                            world_w=self.world_width_m,
                            world_h=self.world_height_m,
                        )
                        f2 = _solve_jammer_cluster(
                            c2,
                            clean_pts,
                            baseline=baseline,
                            world_w=self.world_width_m,
                            world_h=self.world_height_m,
                        )
                        avg_sub_rmse = 0.5 * ((f1.rmse_db or 0.0) + (f2.rmse_db or 0.0))
                        sep = math.hypot(f1.x - f2.x, f1.y - f2.y)
                        if (
                            avg_sub_rmse < fit.rmse_db * 0.68
                            and (fit.rmse_db - avg_sub_rmse) >= 0.6
                            and sep > 600.0
                        ):
                            refined_clusters.append((c1, f1))
                            refined_clusters.append((c2, f2))
                            continue
                refined_clusters.append((cl, fit))

            # Merge fragments that actually belong to the same single jammer (e.g. opposite rims).
            merged = _merge_consistent_clusters(
                refined_clusters,
                clean_pts,
                baseline=baseline,
                world_w=self.world_width_m,
                world_h=self.world_height_m,
            )

            for cl, fit in merged:
                eid = self._assign_emitter_id(fit.x, fit.y, "jammer", used_ids)
                status = "confirmed" if eid in self._confirmed_emitters else "estimated"
                drones = sorted({p.drone_id for p in cl})
                samples = sum(p.samples for p in cl)
                estimates.append(
                    EmitterEstimate(
                        emitter_id=eid,
                        kind="jammer",
                        status=status,  # type: ignore[arg-type]
                        x=round(fit.x, 1),
                        y=round(fit.y, 1),
                        estimated_deny_radius_m=round(fit.deny_radius_m, 1),
                        estimated_degrade_radius_m=round(fit.degrade_radius_m, 1),
                        confidence=round(fit.confidence, 3),
                        uncertainty_radius_m=round(fit.major_m, 1),
                        ellipse_major_m=round(fit.major_m, 1),
                        ellipse_minor_m=round(fit.minor_m, 1),
                        ellipse_angle_rad=round(fit.angle_rad, 4),
                        contributing_drones=drones,
                        sample_count=samples,
                        residual_db=None if fit.rmse_db is None else round(fit.rmse_db, 2),
                        geometry_quality=fit.geometry_quality,  # type: ignore[arg-type]
                        azimuth_span_deg=round(fit.azimuth_span_deg, 1),
                        updated_ts=ts,
                    )
                )

        # Spoofer entry-rim estimates clustered spatially so multiple spoofers stay distinct.
        spoof_entries = [
            (did, pos) for (did, _, _), pos in self._spoof_entries.items()
        ]
        if spoof_entries:
            n_sp = len(spoof_entries)
            sp_parent = list(range(n_sp))

            def _sp_find(idx: int) -> int:
                while sp_parent[idx] != idx:
                    sp_parent[idx] = sp_parent[sp_parent[idx]]
                    idx = sp_parent[idx]
                return idx

            for i in range(n_sp):
                for j in range(i + 1, n_sp):
                    if math.hypot(
                        spoof_entries[i][1][0] - spoof_entries[j][1][0],
                        spoof_entries[i][1][1] - spoof_entries[j][1][1],
                    ) <= 1200.0:
                        ri, rj = _sp_find(i), _sp_find(j)
                        if ri != rj:
                            sp_parent[ri] = rj

            sp_groups: dict[int, list[tuple[str, tuple[float, float]]]] = {}
            for i, item in enumerate(spoof_entries):
                sp_groups.setdefault(_sp_find(i), []).append(item)

            for grp in sp_groups.values():
                sx = statistics.fmean(p[1][0] for p in grp)
                sy = statistics.fmean(p[1][1] for p in grp)
                drones = sorted({p[0] for p in grp})
                eid = self._assign_emitter_id(sx, sy, "spoofer", used_ids)
                status = "confirmed" if eid in self._confirmed_emitters else "estimated"
                conf = min(0.55, 0.25 + 0.15 * (len(drones) - 1))
                uncert = max(250.0, 500.0 - 75.0 * (len(drones) - 1))
                estimates.append(
                    EmitterEstimate(
                        emitter_id=eid,
                        kind="spoofer",
                        status=status,  # type: ignore[arg-type]
                        x=round(sx, 1),
                        y=round(sy, 1),
                        estimated_deny_radius_m=450.0,
                        estimated_degrade_radius_m=600.0,
                        confidence=round(conf, 3),
                        uncertainty_radius_m=round(uncert, 1),
                        ellipse_major_m=round(uncert, 1),
                        ellipse_minor_m=round(uncert * 0.85, 1),
                        ellipse_angle_rad=0.0,
                        contributing_drones=drones,
                        sample_count=len(grp),
                        residual_db=None,
                        geometry_quality="moderate" if len(drones) >= 2 else "poor",
                        azimuth_span_deg=0.0,
                        updated_ts=ts,
                    )
                )

        estimates.sort(key=lambda e: (-e.confidence, e.emitter_id))
        self._last_estimates = estimates
        return [e.model_copy(deep=True) for e in estimates]


# ---- clustering helpers -----------------------------------------------------
def _clean_separates(
    ax: float, ay: float, bx: float, by: float, clean_pts: np.ndarray
) -> bool:
    if clean_pts.shape[0] == 0:
        return False
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1.0:
        return False
    length = math.sqrt(l2)
    t = ((clean_pts[:, 0] - ax) * dx + (clean_pts[:, 1] - ay) * dy) / l2
    interior = (t >= 0.2) & (t <= 0.8)
    if not np.any(interior):
        return False
    px = ax + t[interior] * dx
    py = ay + t[interior] * dy
    perp = np.hypot(clean_pts[interior, 0] - px, clean_pts[interior, 1] - py)
    margin = min(CLEAN_CHORD_MARGIN_M, 0.25 * length)
    return bool(np.any(perp < margin))


def _cluster_observations(
    obs: list[_ObsPoint], clean_pts: np.ndarray
) -> list[list[_ObsPoint]]:
    n = len(obs)
    if n <= 1:
        return [list(obs)] if obs else []
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    # Pass 1: fast vectorized link of tightly adjacent points (<= 400 m) without chord checks.
    pts = np.array([(p.x, p.y) for p in obs], dtype=float)
    diff = pts[:, None, :] - pts[None, :, :]
    dist_mat = np.hypot(diff[:, :, 0], diff[:, :, 1])
    near_i, near_j = np.where(np.triu(dist_mat <= 400.0, k=1))
    for i, j in zip(near_i.tolist(), near_j.tolist(), strict=True):
        union(i, j)

    # Pass 2: connect distinct components within CLUSTER_LINK_DIST_M only if not separated by clean cells.
    mid_i, mid_j = np.where(np.triu((dist_mat > 400.0) & (dist_mat <= CLUSTER_LINK_DIST_M), k=1))
    for i, j in zip(mid_i.tolist(), mid_j.tolist(), strict=True):
        if find(i) == find(j):
            continue
        if _clean_separates(obs[i].x, obs[i].y, obs[j].x, obs[j].y, clean_pts):
            continue
        union(i, j)

    groups: dict[int, list[_ObsPoint]] = {}
    for i, p in enumerate(obs):
        groups.setdefault(find(i), []).append(p)
    return list(groups.values())


def _cluster_diameter(cl: list[_ObsPoint]) -> float:
    if len(cl) < 2:
        return 0.0
    pts = np.array([(p.x, p.y) for p in cl], dtype=float)
    diffs = pts[:, None, :] - pts[None, :, :]
    return float(np.sqrt(np.max(np.sum(diffs * diffs, axis=-1))))


def _split_two_means(cl: list[_ObsPoint]) -> tuple[list[_ObsPoint], list[_ObsPoint]] | None:
    pts = np.array([(p.x, p.y) for p in cl], dtype=float)
    # Initialize at the farthest pair of points.
    diffs = pts[:, None, :] - pts[None, :, :]
    d2 = np.sum(diffs * diffs, axis=-1)
    idx = int(np.argmax(d2))
    i0, i1 = divmod(idx, len(cl))
    c0, c1 = pts[i0].copy(), pts[i1].copy()
    labels = np.zeros(len(cl), dtype=int)
    for _ in range(15):
        dist0 = np.sum((pts - c0) ** 2, axis=1)
        dist1 = np.sum((pts - c1) ** 2, axis=1)
        new_labels = (dist1 < dist0).astype(int)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        if np.any(labels == 0):
            c0 = pts[labels == 0].mean(axis=0)
        if np.any(labels == 1):
            c1 = pts[labels == 1].mean(axis=0)
    g0 = [p for p, lb in zip(cl, labels, strict=True) if lb == 0]
    g1 = [p for p, lb in zip(cl, labels, strict=True) if lb == 1]
    if len(g0) < 2 or len(g1) < 2:
        return None
    return g0, g1


def _cluster_centroid(cl: list[_ObsPoint]) -> tuple[float, float]:
    return (
        statistics.fmean(p.x for p in cl),
        statistics.fmean(p.y for p in cl),
    )


def _merge_consistent_clusters(
    items: list[tuple[list[_ObsPoint], _FitResult]],
    clean_pts: np.ndarray,
    *,
    baseline: float,
    world_w: float,
    world_h: float,
) -> list[tuple[list[_ObsPoint], _FitResult]]:
    work = list(items)
    changed = True
    while changed and len(work) > 1:
        changed = False
        for i in range(len(work)):
            for j in range(i + 1, len(work)):
                cl_i, fit_i = work[i]
                cl_j, fit_j = work[j]
                ci = _cluster_centroid(cl_i)
                cj = _cluster_centroid(cl_j)
                if _clean_separates(ci[0], ci[1], cj[0], cj[1], clean_pts):
                    continue
                deg_i = sum(1 for p in cl_i if p.kind == "degraded")
                deg_j = sum(1 for p in cl_j if p.kind == "degraded")
                drones_i = len({p.drone_id for p in cl_i})
                drones_j = len({p.drone_id for p in cl_j})
                center_dist = math.hypot(fit_i.x - fit_j.x, fit_i.y - fit_j.y)
                # Guard 1: two clusters that each have >= 3 unique drones (no mirror ambiguity)
                # must have mutually consistent centers within their combined uncertainty ellipses.
                if (
                    drones_i >= 3
                    and drones_j >= 3
                    and center_dist > max(fit_i.major_m + fit_j.major_m, 700.0)
                ):
                    continue
                # Guard 2: never absorb a distant cluster far outside a confident >=3-drone lock.
                if (
                    drones_i >= 3
                    and fit_i.confidence >= 0.60
                    and math.hypot(cj[0] - fit_i.x, cj[1] - fit_i.y)
                    > fit_i.degrade_radius_m + fit_i.major_m + 500.0
                ):
                    continue
                if (
                    drones_j >= 3
                    and fit_j.confidence >= 0.60
                    and math.hypot(ci[0] - fit_j.x, ci[1] - fit_j.y)
                    > fit_j.degrade_radius_m + fit_j.major_m + 500.0
                ):
                    continue
                combined = cl_i + cl_j
                fit_m = _solve_jammer_cluster(
                    combined,
                    clean_pts,
                    baseline=baseline,
                    world_w=world_w,
                    world_h=world_h,
                )
                # Guard 3: clean cells must not lie between either cluster and the merged center.
                if _clean_separates(ci[0], ci[1], fit_m.x, fit_m.y, clean_pts) or _clean_separates(
                    cj[0], cj[1], fit_m.x, fit_m.y, clean_pts
                ):
                    continue
                # Guard 4: do not push an in-bounds pair of fits outside the world.
                both_in_bounds = (
                    0.0 <= fit_i.x <= world_w
                    and 0.0 <= fit_i.y <= world_h
                    and 0.0 <= fit_j.x <= world_w
                    and 0.0 <= fit_j.y <= world_h
                )
                if both_in_bounds and not (
                    -50.0 <= fit_m.x <= world_w + 50.0 and -50.0 <= fit_m.y <= world_h + 50.0
                ):
                    continue
                # Guard 5: merging must preserve tight residuals, clean compliance, and confidence.
                rmse_m = fit_m.rmse_db if fit_m.rmse_db is not None else 0.0
                avg_ind_rmse = 0.5 * ((fit_i.rmse_db or 0.0) + (fit_j.rmse_db or 0.0))
                if rmse_m > 2.2 or fit_m.clean_violation_db > 1.6:
                    continue
                if deg_i >= 2 and deg_j >= 2 and rmse_m > max(0.85, avg_ind_rmse * 1.5 + 0.30):
                    continue
                if fit_m.confidence < max(fit_i.confidence, fit_j.confidence) * 0.80:
                    continue
                if (
                    drones_i >= 3
                    and fit_i.confidence >= 0.60
                    and math.hypot(fit_m.x - fit_i.x, fit_m.y - fit_i.y) > fit_i.major_m + 400.0
                ):
                    continue
                if (
                    drones_j >= 3
                    and fit_j.confidence >= 0.60
                    and math.hypot(fit_m.x - fit_j.x, fit_m.y - fit_j.y) > fit_j.major_m + 400.0
                ):
                    continue
                work[i] = (combined, fit_m)
                del work[j]
                changed = True
                break
            if changed:
                break
    return work


# ---- per-cluster physics solver ---------------------------------------------
@dataclass
class _FitResult:
    x: float
    y: float
    a_db: float
    n_exp: float
    deny_radius_m: float
    degrade_radius_m: float
    major_m: float
    minor_m: float
    angle_rad: float
    confidence: float
    rmse_db: float | None
    azimuth_span_deg: float
    geometry_quality: str
    clean_violation_db: float = 0.0


def _azimuth_span_deg(pts_xy: np.ndarray, cx: float, cy: float) -> float:
    if pts_xy.shape[0] < 2:
        return 0.0
    angles = np.sort(np.arctan2(pts_xy[:, 1] - cy, pts_xy[:, 0] - cx))
    diffs = np.diff(angles)
    wrap = (2.0 * math.pi) - (angles[-1] - angles[0])
    max_gap = float(max(float(np.max(diffs)), float(wrap)))
    return max(0.0, 360.0 - math.degrees(max_gap))


def _radii_from_params(a_db: float, n_exp: float, baseline: float) -> tuple[float, float]:
    loss_1m = physics.path_loss_db(1.0, n_exp)
    power_dbm = float(np.clip(a_db + loss_1m + physics.GNSS_RX_POWER_DBM, -200.0, 200.0))
    power_w = physics.dbm_to_watts(power_dbm)
    deny = physics.radius_for_cn0(power_w, physics.TRACKING_THRESHOLD_DBHZ, baseline, n_exp)
    degrade = physics.radius_for_cn0(
        power_w, baseline - physics.DEGRADE_DROP_DB, baseline, n_exp
    )
    deny = float(np.clip(deny, 50.0, 3000.0))
    degrade = float(np.clip(degrade, deny * 1.15, 4500.0))
    return deny, degrade


def _solve_jammer_cluster(
    cluster: list[_ObsPoint],
    clean_pts: np.ndarray,
    *,
    baseline: float,
    world_w: float,
    world_h: float,
) -> _FitResult:
    deg = [p for p in cluster if p.kind == "degraded" and p.js_db is not None]
    den = [p for p in cluster if p.kind == "denied"]
    all_xy = np.array([(p.x, p.y) for p in cluster], dtype=float)
    n_drones = len({p.drone_id for p in cluster})
    cx = float(np.mean(all_xy[:, 0]))
    cy = float(np.mean(all_xy[:, 1]))

    js_deny = physics.j_s_for_cn0(physics.TRACKING_THRESHOLD_DBHZ, baseline)
    js_clear = physics.j_s_for_cn0(baseline - DEGRADED_DROP_DB, baseline)

    # Fallback when we only have denied points (no continuous C/N0 readings).
    if not deg:
        dists = np.hypot(all_xy[:, 0] - cx, all_xy[:, 1] - cy)
        deny_r = float(np.clip(float(np.max(dists)) + 150.0, 250.0, 1500.0))
        degrade_r = float(np.clip(deny_r * 2.2, 400.0, 3500.0))
        span = _azimuth_span_deg(all_xy, cx, cy)
        uncert = float(np.clip(deny_r * 1.1, 250.0, 1200.0))
        conf = min(0.35 if n_drones <= 1 else 0.55, 0.18 + 0.12 * n_drones)
        return _FitResult(
            x=cx,
            y=cy,
            a_db=js_deny + 35.0 * math.log10(max(deny_r, 10.0)),
            n_exp=3.5,
            deny_radius_m=deny_r,
            degrade_radius_m=degrade_r,
            major_m=uncert,
            minor_m=uncert * 0.85,
            angle_rad=0.0,
            confidence=conf,
            rmse_db=None,
            azimuth_span_deg=span,
            geometry_quality="moderate" if n_drones >= 2 and span >= 45.0 else "poor",
        )

    deg_xy = np.array([(p.x, p.y) for p in deg], dtype=float)
    deg_js = np.array([float(p.js_db) for p in deg], dtype=float)
    deg_w = np.array([p.weight for p in deg], dtype=float)
    deg_sw = np.sqrt(deg_w)

    den_xy = (
        np.array([(p.x, p.y) for p in den], dtype=float)
        if den
        else np.zeros((0, 2), dtype=float)
    )
    den_sw = np.sqrt(np.array([p.weight for p in den], dtype=float)) if den else np.zeros(0)

    # Filter clean points to a generous neighborhood around the cluster for speed.
    if clean_pts.shape[0] > 0:
        cd = np.hypot(clean_pts[:, 0] - cx, clean_pts[:, 1] - cy)
        near_clean = clean_pts[cd <= 4000.0]
        # Subsample if huge to stay < 5 ms.
        if near_clean.shape[0] > 80:
            step = max(1, near_clean.shape[0] // 80)
            near_clean = near_clean[::step]
    else:
        near_clean = np.zeros((0, 2), dtype=float)

    # ---- Stage 1: Coarse vectorized grid search ----
    pad = 1800.0
    x_lo = max(-600.0, float(np.min(all_xy[:, 0])) - pad)
    x_hi = min(world_w + 600.0, float(np.max(all_xy[:, 0])) + pad)
    y_lo = max(-600.0, float(np.min(all_xy[:, 1])) - pad)
    y_hi = min(world_h + 600.0, float(np.max(all_xy[:, 1])) + pad)

    xs = np.linspace(x_lo, x_hi, 25)
    ys = np.linspace(y_lo, y_hi, 25)
    gxx, gyy = np.meshgrid(xs, ys)
    cand_x = gxx.ravel()
    cand_y = gyy.ravel()

    d_deg = np.maximum(
        np.hypot(deg_xy[:, 0:1] - cand_x[None, :], deg_xy[:, 1:2] - cand_y[None, :]),
        15.0,
    )
    log_d_deg = np.log10(d_deg)
    d_den = (
        np.maximum(
            np.hypot(den_xy[:, 0:1] - cand_x[None, :], den_xy[:, 1:2] - cand_y[None, :]),
            15.0,
        )
        if den_xy.shape[0] > 0
        else None
    )
    log_d_den = np.log10(d_den) if d_den is not None else None
    d_cln = (
        np.maximum(
            np.hypot(near_clean[:, 0:1] - cand_x[None, :], near_clean[:, 1:2] - cand_y[None, :]),
            15.0,
        )
        if near_clean.shape[0] > 0
        else None
    )
    log_d_cln = np.log10(d_cln) if d_cln is not None else None

    w_sum = float(np.sum(deg_w))
    grid_starts: list[tuple[float, float, float, float, float]] = []  # (cost, x, y, A, n)
    for n_try in (2.0, 3.0, 4.0):
        a_opt = np.sum(deg_w[:, None] * (deg_js[:, None] + 10.0 * n_try * log_d_deg), axis=0) / w_sum
        pred_deg = a_opt[None, :] - 10.0 * n_try * log_d_deg
        cost = np.sum(deg_w[:, None] * (pred_deg - deg_js[:, None]) ** 2, axis=0)
        if log_d_den is not None:
            pred_den = a_opt[None, :] - 10.0 * n_try * log_d_den
            viol = np.maximum(0.0, js_deny - pred_den)
            cost = cost + np.sum((den_sw[:, None] * viol) ** 2, axis=0)
        if log_d_cln is not None:
            pred_cln = a_opt[None, :] - 10.0 * n_try * log_d_cln
            viol = np.maximum(0.0, pred_cln - js_clear)
            cost = cost + 2.25 * np.sum(viol**2, axis=0)
        cost = cost + ((n_try - PRIOR_N_MEAN) / PRIOR_N_STD) ** 2
        cost = cost + ((a_opt - PRIOR_A_MEAN) / PRIOR_A_STD) ** 2
        order = np.argsort(cost)
        for idx in order[:8]:
            i_int = int(idx)
            grid_starts.append(
                (float(cost[i_int]), float(cand_x[i_int]), float(cand_y[i_int]), float(a_opt[i_int]), n_try)
            )

    grid_starts.sort(key=lambda item: item[0])
    chosen_starts: list[np.ndarray] = []
    for _, sx, sy, sa, sn in grid_starts:
        if all(math.hypot(sx - p[0], sy - p[1]) >= 250.0 for p in chosen_starts):
            chosen_starts.append(np.array([sx, sy, sa, sn], dtype=float))
        if len(chosen_starts) >= 3:
            break
    if not chosen_starts:
        chosen_starts.append(np.array([cx, cy, 130.0, PRIOR_N_MEAN], dtype=float))

    # ---- Stage 2: Damped Levenberg-Marquardt refinement ----
    ln10 = math.log(10.0)

    def eval_res_jac(theta: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        xj, yj, a_val, n_val = float(theta[0]), float(theta[1]), float(theta[2]), float(theta[3])
        r_parts: list[np.ndarray] = []
        j_parts: list[np.ndarray] = []

        # Degraded equality residuals
        dx = deg_xy[:, 0] - xj
        dy = deg_xy[:, 1] - yj
        dist = np.maximum(np.hypot(dx, dy), 10.0)
        logd = np.log10(dist)
        pred = a_val - 10.0 * n_val * logd
        r_deg = deg_sw * (pred - deg_js)
        coeff = (10.0 * n_val / ln10) / (dist * dist)
        j_deg = np.column_stack(
            [
                deg_sw * coeff * dx,
                deg_sw * coeff * dy,
                deg_sw,
                -deg_sw * 10.0 * logd,
            ]
        )
        r_parts.append(r_deg)
        j_parts.append(j_deg)

        # Denied inequality hinge: pred >= js_deny
        if den_xy.shape[0] > 0:
            dx_d = den_xy[:, 0] - xj
            dy_d = den_xy[:, 1] - yj
            dist_d = np.maximum(np.hypot(dx_d, dy_d), 10.0)
            logd_d = np.log10(dist_d)
            pred_d = a_val - 10.0 * n_val * logd_d
            active = pred_d < js_deny
            if np.any(active):
                sw_a = den_sw[active]
                c_a = (10.0 * n_val / ln10) / (dist_d[active] ** 2)
                r_parts.append(sw_a * (pred_d[active] - js_deny))
                j_parts.append(
                    np.column_stack(
                        [
                            sw_a * c_a * dx_d[active],
                            sw_a * c_a * dy_d[active],
                            sw_a,
                            -sw_a * 10.0 * logd_d[active],
                        ]
                    )
                )

        # Clean negative-evidence inequality hinge: pred <= js_clear
        if near_clean.shape[0] > 0:
            dx_c = near_clean[:, 0] - xj
            dy_c = near_clean[:, 1] - yj
            dist_c = np.maximum(np.hypot(dx_c, dy_c), 10.0)
            logd_c = np.log10(dist_c)
            pred_c = a_val - 10.0 * n_val * logd_c
            active = pred_c > js_clear
            if np.any(active):
                sw_c = 1.5
                c_a = (10.0 * n_val / ln10) / (dist_c[active] ** 2)
                r_parts.append(sw_c * (pred_c[active] - js_clear))
                j_parts.append(
                    np.column_stack(
                        [
                            sw_c * c_a * dx_c[active],
                            sw_c * c_a * dy_c[active],
                            np.full(int(np.sum(active)), sw_c),
                            -sw_c * 10.0 * logd_c[active],
                        ]
                    )
                )

        # Priors on n and A
        r_parts.append(
            np.array(
                [(n_val - PRIOR_N_MEAN) / PRIOR_N_STD, (a_val - PRIOR_A_MEAN) / PRIOR_A_STD],
                dtype=float,
            )
        )
        j_parts.append(
            np.array(
                [[0.0, 0.0, 0.0, 1.0 / PRIOR_N_STD], [0.0, 0.0, 1.0 / PRIOR_A_STD, 0.0]],
                dtype=float,
            )
        )
        return np.concatenate(r_parts), np.vstack(j_parts)

    best_theta = chosen_starts[0]
    best_cost = float("inf")
    for start in chosen_starts:
        theta = start.copy()
        lam = 1e-2
        r, j_mat = eval_res_jac(theta)
        cost = float(np.dot(r, r))
        for _ in range(30):
            jtj = j_mat.T @ j_mat
            g = j_mat.T @ r
            diag = np.maximum(np.diag(jtj), 1e-6)
            lhs = jtj + lam * np.diag(diag)
            try:
                delta = -np.linalg.solve(lhs, g)
            except np.linalg.LinAlgError:
                lam *= 10.0
                continue
            # Step clamping for numerical stability
            pos_step = math.hypot(float(delta[0]), float(delta[1]))
            if pos_step > 500.0:
                scale = 500.0 / pos_step
                delta[0] *= scale
                delta[1] *= scale
            cand = theta + delta
            cand[0] = float(np.clip(cand[0], -800.0, world_w + 800.0))
            cand[1] = float(np.clip(cand[1], -800.0, world_h + 800.0))
            cand[2] = float(np.clip(cand[2], -50.0, 350.0))
            cand[3] = float(np.clip(cand[3], 2.0, 5.0))
            r_new, j_new = eval_res_jac(cand)
            cost_new = float(np.dot(r_new, r_new))
            if cost_new < cost:
                theta, r, j_mat, cost = cand, r_new, j_new, cost_new
                lam = max(lam / 3.0, 1e-7)
                if pos_step < 0.5 and abs(float(delta[2])) < 1e-3:
                    break
            else:
                lam = min(lam * 5.0, 1e8)
        if cost < best_cost:
            best_cost = cost
            best_theta = theta

    xj, yj, a_val, n_val = (
        float(best_theta[0]),
        float(best_theta[1]),
        float(best_theta[2]),
        float(best_theta[3]),
    )
    # Clamp reported center slightly inside extended map bounds
    xj = float(np.clip(xj, -200.0, world_w + 200.0))
    yj = float(np.clip(yj, -200.0, world_h + 200.0))

    # ---- Stage 3: Covariance, 95% error ellipse & calibrated confidence ----
    _, j_final = eval_res_jac(np.array([xj, yj, a_val, n_val]))
    dist_final = np.maximum(np.hypot(deg_xy[:, 0] - xj, deg_xy[:, 1] - yj), 10.0)
    pred_final = a_val - 10.0 * n_val * np.log10(dist_final)
    rmse_db = float(np.sqrt(np.sum(deg_w * (pred_final - deg_js) ** 2) / max(w_sum, 1e-9)))

    clean_viol = 0.0
    if near_clean.shape[0] > 0:
        dc = np.maximum(np.hypot(near_clean[:, 0] - xj, near_clean[:, 1] - yj), 10.0)
        pc = a_val - 10.0 * n_val * np.log10(dc)
        clean_viol = float(np.max(np.maximum(0.0, pc - js_clear)))

    sigma_r = max(0.65, rmse_db)
    h_mat = j_final.T @ j_final + np.diag([1e-8, 1e-8, 1e-6, 1e-6])
    try:
        cov = (sigma_r**2) * np.linalg.inv(h_mat)
        cov_xy = 0.5 * (cov[:2, :2] + cov[:2, :2].T)
        eigvals, eigvecs = np.linalg.eigh(cov_xy)
        major = float(
            np.clip(CHI2_95_SCALE * math.sqrt(max(float(eigvals[1]), 1.0)), MIN_UNCERTAINTY_M, MAX_UNCERTAINTY_M)
        )
        minor = float(
            np.clip(CHI2_95_SCALE * math.sqrt(max(float(eigvals[0]), 1.0)), MIN_UNCERTAINTY_M, major)
        )
        angle_rad = float(math.atan2(float(eigvecs[1, 1]), float(eigvecs[0, 1])))
    except np.linalg.LinAlgError:
        major, minor, angle_rad = 1200.0, 900.0, 0.0

    # Single-drone observations inherently suffer from mirror/exponent ambiguity.
    if n_drones <= 1:
        major = max(major, 380.0)
        minor = min(major, max(minor, 180.0))

    span_deg = _azimuth_span_deg(all_xy, xj, yj)
    drone_cap = 0.35 if n_drones <= 1 else (0.70 if n_drones == 2 else 1.0)
    geom_factor = min(1.0, 0.30 + 0.70 * (span_deg / 100.0))
    cov_factor = math.exp(-major / 1100.0)
    fit_factor = math.exp(-max(0.0, rmse_db - 2.0) / 6.0)
    confidence = min(drone_cap, max(0.05, drone_cap * geom_factor * cov_factor * fit_factor))

    if n_drones >= 3 and span_deg >= 70.0 and major <= 450.0:
        geom_quality = "good"
    elif n_drones >= 2 and span_deg >= 30.0:
        geom_quality = "moderate"
    else:
        geom_quality = "poor"

    deny_r, degrade_r = _radii_from_params(a_val, n_val, baseline)
    return _FitResult(
        x=xj,
        y=yj,
        a_db=a_val,
        n_exp=n_val,
        deny_radius_m=deny_r,
        degrade_radius_m=degrade_r,
        major_m=major,
        minor_m=minor,
        angle_rad=angle_rad,
        confidence=confidence,
        rmse_db=rmse_db,
        azimuth_span_deg=span_deg,
        geometry_quality=geom_quality,
        clean_violation_db=clean_viol,
    )


# ---- candidate tactical route generators ------------------------------------
def _clamp_pt(x: float, y: float, world_w: float, world_h: float, margin: float = 80.0) -> tuple[float, float]:
    mx = min(margin, world_w * 0.1)
    my = min(margin, world_h * 0.1)
    return (
        round(min(max(x, mx), world_w - mx), 1),
        round(min(max(y, my), world_h - my), 1),
    )


def summarize_rf_map(
    rf_map: list[MapCell],
    emitters: list[EmitterEstimate],
    world_w: float,
    world_h: float,
) -> dict[str, Any]:
    counts = {"clean": 0, "degraded": 0, "denied": 0, "spoofed": 0}
    for cell in rf_map:
        counts[cell.status] = counts.get(cell.status, 0) + 1
    sectors: dict[str, str] = {}
    if emitters:
        primary = emitters[0]
        for name, (dx, dy) in (("north", (0, 1)), ("south", (0, -1)), ("east", (1, 0)), ("west", (-1, 0))):
            bad = 0
            clean = 0
            for cell in rf_map:
                vx, vy = cell.x - primary.x, cell.y - primary.y
                if vx * dx + vy * dy > 300.0:
                    if cell.status == "clean":
                        clean += 1
                    else:
                        bad += 1
            if bad == 0 and clean > 0:
                sectors[name] = "clear"
            elif bad > clean:
                sectors[name] = "jammed"
            else:
                sectors[name] = "mixed"
    return {
        "total_mapped_cells": len(rf_map),
        "counts": counts,
        "world_bounds_m": [world_w, world_h],
        "sector_clearance_around_primary": sectors,
    }


def compute_fallback_waypoints(
    drones: list[dict[str, Any]],
    emitters: list[EmitterEstimate],
    world_w: float,
    world_h: float,
) -> dict[str, Any]:
    """Safe rally coordinates backing away from the nearest emitter(s)."""
    if not drones:
        return {"waypoints": [], "per_drone_waypoints": {}}
    cx = statistics.fmean(float(d["x"]) for d in drones)
    cy = statistics.fmean(float(d["y"]) for d in drones)
    if emitters:
        primary = min(emitters, key=lambda e: math.hypot(e.x - cx, e.y - cy))
        vx, vy = cx - primary.x, cy - primary.y
        norm = math.hypot(vx, vy)
        ux, uy = (vx / norm, vy / norm) if norm > 1.0 else (-1.0, 0.0)
        safe_dist = primary.estimated_degrade_radius_m + min(primary.uncertainty_radius_m, 450.0) + 250.0
        rx, ry = _clamp_pt(primary.x + ux * safe_dist, primary.y + uy * safe_dist, world_w, world_h)
    else:
        rx, ry = _clamp_pt(cx - 500.0, cy, world_w, world_h)

    per_drone: dict[str, list[tuple[float, float]]] = {}
    for d in drones:
        dx, dy = float(d["x"]) - cx, float(d["y"]) - cy
        pt = _clamp_pt(rx + dx * 0.5, ry + dy * 0.5, world_w, world_h)
        per_drone[str(d["drone_id"])] = [pt]
    return {"waypoints": [(rx, ry)], "per_drone_waypoints": per_drone}


def _segment_emitter_penalty(
    a: tuple[float, float], b: tuple[float, float], emitters: list[EmitterEstimate]
) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    pen = 0.0
    for e in emitters:
        t = 0.0 if l2 < 1.0 else max(0.0, min(1.0, ((e.x - a[0]) * dx + (e.y - a[1]) * dy) / l2))
        px, py = a[0] + t * dx, a[1] + t * dy
        d = math.hypot(px - e.x, py - e.y)
        safe = e.estimated_degrade_radius_m + min(e.uncertainty_radius_m, 350.0)
        if d < safe:
            pen += (safe - d)
    return pen


def sort_emitters_for_swarm(
    emitters: list[EmitterEstimate], drones: list[dict[str, Any]]
) -> list[EmitterEstimate]:
    """Order ``emitters`` by tactical relevance to ``drones`` (nearest rim distance first)."""
    if len(emitters) <= 1 or not drones:
        return list(emitters)
    halted = [d for d in drones if d.get("mode") == "HOLD"] or drones
    cx = statistics.fmean(float(d["x"]) for d in halted)
    cy = statistics.fmean(float(d["y"]) for d in halted)

    def _key(e: EmitterEstimate) -> tuple[int, float, float, str]:
        rim_d = max(0.0, math.hypot(e.x - cx, e.y - cy) - e.estimated_degrade_radius_m)
        # Prefer unconfirmed emitters blocking this swarm; tie-break by proximity and confidence.
        confirmed_rank = 1 if e.status == "confirmed" else 0
        return (confirmed_rank, round(rim_d / 100.0), -e.confidence, e.emitter_id)

    return sorted(emitters, key=_key)


def _compass_label(nx: float, ny: float) -> str:
    if abs(ny) >= abs(nx):
        return "north" if ny >= 0.0 else "south"
    return "east" if nx >= 0.0 else "west"


def compute_bypass_waypoints(
    drones: list[dict[str, Any]],
    emitters: list[EmitterEstimate],
    mission_target: tuple[float, float] | None,
    rf_map: list[MapCell],
    world_w: float,
    world_h: float,
) -> dict[str, Any]:
    """Compute a flank corridor skirting outside estimated zone + uncertainty."""
    if not drones:
        return {"corridor": "none", "waypoints": [], "per_drone_waypoints": {}}
    cx = statistics.fmean(float(d["x"]) for d in drones)
    cy = statistics.fmean(float(d["y"]) for d in drones)
    tx, ty = mission_target if mission_target is not None else (world_w - 300.0, cy)

    if not emitters:
        tgt = _clamp_pt(tx, ty, world_w, world_h)
        return {
            "corridor": "direct",
            "waypoints": [tgt],
            "per_drone_waypoints": {str(d["drone_id"]): [tgt] for d in drones},
        }

    primary = min(emitters, key=lambda e: math.hypot(e.x - cx, e.y - cy))
    clearance = primary.estimated_degrade_radius_m + min(primary.uncertainty_radius_m, 350.0) + 180.0
    vx, vy = tx - cx, ty - cy
    norm = math.hypot(vx, vy)
    ux, uy = (vx / norm, vy / norm) if norm > 1.0 else (1.0, 0.0)
    # Perpendiculars: left (-uy, ux) and right (uy, -ux), named by actual compass bearing.
    best_side = "flank"
    best_score = float("inf")
    best_wps: list[tuple[float, float]] = []

    for sign in (1.0, -1.0):
        nx, ny = -uy * sign, ux * sign
        side = _compass_label(nx, ny)
        # Two smooth tangent waypoints skirting around the primary emitter
        wp1_raw = (primary.x - ux * clearance * 0.45 + nx * clearance, primary.y - uy * clearance * 0.45 + ny * clearance)
        wp2_raw = (primary.x + ux * clearance * 0.55 + nx * clearance, primary.y + uy * clearance * 0.55 + ny * clearance)
        oob_pen = 0.0
        for wx, wy in (wp1_raw, wp2_raw):
            if wx < 100 or wx > world_w - 100 or wy < 100 or wy > world_h - 100:
                oob_pen += 1500.0
        wp1 = _clamp_pt(wp1_raw[0], wp1_raw[1], world_w, world_h)
        wp2 = _clamp_pt(wp2_raw[0], wp2_raw[1], world_w, world_h)
        tgt = _clamp_pt(tx, ty, world_w, world_h)
        pts = [(cx, cy), wp1, wp2, tgt]
        em_pen = sum(_segment_emitter_penalty(pts[k], pts[k + 1], emitters) for k in range(len(pts) - 1))
        map_pen = 0.0
        for cell in rf_map:
            if cell.status in ("degraded", "denied", "spoofed"):
                for wp in (wp1, wp2):
                    if math.hypot(cell.x - wp[0], cell.y - wp[1]) < 350.0:
                        map_pen += 200.0
        path_len = sum(math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) for k in range(len(pts) - 1))
        score = oob_pen + em_pen * 3.0 + map_pen + path_len * 0.2
        if score < best_score:
            best_score = score
            best_side = side
            best_wps = [wp1, wp2, tgt]

    # Formation-staggered bypass per drone (compact spacing so everyone stays clear)
    per_drone: dict[str, list[tuple[float, float]]] = {}
    for idx, d in enumerate(drones):
        lat = (idx - (len(drones) - 1) / 2.0) * 60.0
        # Keep offset perpendicular to travel
        ox, oy = -uy * lat, ux * lat
        per_drone[str(d["drone_id"])] = [
            _clamp_pt(wp[0] + ox, wp[1] + oy, world_w, world_h) for wp in best_wps
        ]
    return {
        "corridor": best_side,
        "waypoints": best_wps,
        "per_drone_waypoints": per_drone,
        "clearance_m": round(clearance, 1),
    }


def compute_retarget_waypoints(
    emitter: EmitterEstimate,
    drones: list[dict[str, Any]],
    world_w: float,
    world_h: float,
) -> dict[str, Any]:
    """Direct retarget route to the triangulated emitter coordinates (with tight inspection spread)."""
    ex, ey = _clamp_pt(emitter.x, emitter.y, world_w, world_h, margin=30.0)
    per_drone: dict[str, list[tuple[float, float]]] = {}
    n = len(drones)
    for i, d in enumerate(drones):
        if n <= 1:
            pt = (ex, ey)
        else:
            ang = 2.0 * math.pi * i / n
            r = 45.0
            pt = _clamp_pt(ex + r * math.cos(ang), ey + r * math.sin(ang), world_w, world_h, margin=30.0)
        per_drone[str(d["drone_id"])] = [pt]
    return {
        "emitter_id": emitter.emitter_id,
        "waypoints": [(ex, ey)],
        "per_drone_waypoints": per_drone,
    }


def compute_probe_waypoints(
    drones: list[dict[str, Any]],
    emitter: EmitterEstimate,
    world_w: float,
    world_h: float,
) -> dict[str, Any] | None:
    """Select up to 2 flanking wingmen to fly stand-off arcs at ±65° around the emitter."""
    if len(drones) < 2:
        return None
    # Prefer drones still in MISSION (clean) or farthest from emitter center
    ranked = sorted(
        drones,
        key=lambda d: (
            0 if d.get("mode") == "MISSION" and d.get("fix_valid", False) else 1,
            -math.hypot(float(d["x"]) - emitter.x, float(d["y"]) - emitter.y),
        ),
    )
    probes = ranked[:2]
    cx = statistics.fmean(float(d["x"]) for d in drones)
    cy = statistics.fmean(float(d["y"]) for d in drones)
    base_ang = math.atan2(cy - emitter.y, cx - emitter.x)
    # Stand off near outer degraded rim (~1.05 * degrade_radius) so fix stays valid while C/N0 drops
    standoff = float(np.clip(emitter.estimated_degrade_radius_m * 1.05, 500.0, 2000.0))

    # Match each probe to the closer flank angle so paths never cross.
    flank_angles = [base_ang + math.radians(65.0), base_ang - math.radians(65.0)]
    flank_mids = [base_ang + math.radians(32.5), base_ang - math.radians(32.5)]
    if len(probes) == 2:
        p0, p1 = probes[0], probes[1]
        a0 = (emitter.x + standoff * math.cos(flank_angles[0]), emitter.y + standoff * math.sin(flank_angles[0]))
        a1 = (emitter.x + standoff * math.cos(flank_angles[1]), emitter.y + standoff * math.sin(flank_angles[1]))
        direct_cost = math.hypot(float(p0["x"]) - a0[0], float(p0["y"]) - a0[1]) + math.hypot(
            float(p1["x"]) - a1[0], float(p1["y"]) - a1[1]
        )
        swap_cost = math.hypot(float(p0["x"]) - a1[0], float(p0["y"]) - a1[1]) + math.hypot(
            float(p1["x"]) - a0[0], float(p1["y"]) - a0[1]
        )
        if swap_cost < direct_cost:
            probes = [p1, p0]

    per_drone: dict[str, list[tuple[float, float]]] = {}
    rep_wps: list[tuple[float, float]] = []
    for d, mid_ang, ang in zip(probes, flank_mids, flank_angles, strict=False):
        wp_mid = _clamp_pt(
            emitter.x + standoff * 1.25 * math.cos(mid_ang),
            emitter.y + standoff * 1.25 * math.sin(mid_ang),
            world_w,
            world_h,
        )
        wp_end = _clamp_pt(
            emitter.x + standoff * math.cos(ang),
            emitter.y + standoff * math.sin(ang),
            world_w,
            world_h,
        )
        per_drone[str(d["drone_id"])] = [wp_mid, wp_end]
        rep_wps.append(wp_end)

    return {
        "emitter_id": emitter.emitter_id,
        "drone_ids": [str(d["drone_id"]) for d in probes],
        "waypoints": rep_wps,
        "per_drone_waypoints": per_drone,
    }


def compute_ml_transit_info(
    drones: list[dict[str, Any]],
    emitters: list[EmitterEstimate],
    mission_target: tuple[float, float] | None,
    *,
    ml_drift_mps: float = 0.12,
    ml_speed_factor: float = 0.75,
    speed_mps: float = 15.0,
) -> dict[str, Any]:
    """Estimate transit distance, time, and expected ML-nav odometry drift through the zone."""
    if not drones:
        return {"transit_distance_m": 0.0, "estimated_ml_drift_m": 0.0, "effective_speed_mps": 0.0}
    cx = statistics.fmean(float(d["x"]) for d in drones)
    cy = statistics.fmean(float(d["y"]) for d in drones)
    tx, ty = mission_target if mission_target is not None else (cx + 1500.0, cy)
    total_dist = math.hypot(tx - cx, ty - cy)
    # Approximate distance spent inside denied cores along straight path
    denied_dist = 0.0
    for e in emitters:
        # Chord length of line segment through circle (e.x, e.y, r=estimated_deny_radius_m)
        dx, dy = tx - cx, ty - cy
        l2 = dx * dx + dy * dy
        if l2 < 1.0:
            continue
        t = max(0.0, min(1.0, ((e.x - cx) * dx + (e.y - cy) * dy) / l2))
        perp = math.hypot(cx + t * dx - e.x, cy + t * dy - e.y)
        r = e.estimated_deny_radius_m
        if perp < r:
            denied_dist += 2.0 * math.sqrt(max(0.0, r * r - perp * perp))
    eff_speed = max(1.0, speed_mps * ml_speed_factor)
    transit_s = total_dist / eff_speed
    est_drift = ml_drift_mps * math.sqrt(max(0.0, 2.0 * transit_s))
    return {
        "mission_target": [round(tx, 1), round(ty, 1)],
        "transit_distance_m": round(total_dist, 1),
        "estimated_denied_chord_m": round(denied_dist, 1),
        "effective_speed_mps": round(eff_speed, 2),
        "estimated_transit_s": round(transit_s, 1),
        "estimated_ml_drift_m": round(est_drift, 2),
    }


# ---- optional operator-only tactical map PNG renderer -----------------------
def _encode_png(rgb: np.ndarray) -> bytes:
    """Minimal pure-Python PNG encoder for an ``(H, W, 3)`` uint8 RGB array."""
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[row].tobytes() for row in range(h))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=6))
        + chunk(b"IEND", b"")
    )


def render_operator_map_png(
    world_w: float,
    world_h: float,
    drones: list[dict[str, Any]],
    emitters: list[EmitterEstimate],
    rf_map: list[MapCell],
    rf_cell_size_m: float,
    mission_target: tuple[float, float] | None = None,
    width_px: int = 360,
    height_px: int = 240,
) -> str:
    """Render an operator-only 2D tactical map PNG (base64) with zero ground-truth data."""
    img = np.full((height_px, width_px, 3), (18, 23, 31), dtype=np.uint8)
    sx = (width_px - 1) / max(world_w, 1.0)
    sy = (height_px - 1) / max(world_h, 1.0)

    def to_px(wx: float, wy: float) -> tuple[int, int]:
        px = round(float(np.clip(wx * sx, 0, width_px - 1)))
        py = round(float(np.clip((world_h - wy) * sy, 0, height_px - 1)))
        return px, py

    # 1. RF map grid cells
    status_rgb = {
        "clean": (34, 110, 62),
        "degraded": (190, 128, 24),
        "denied": (195, 52, 52),
        "spoofed": (132, 68, 210),
    }
    half_x = max(2, round(0.5 * rf_cell_size_m * sx))
    half_y = max(2, round(0.5 * rf_cell_size_m * sy))
    for cell in rf_map:
        px, py = to_px(cell.x, cell.y)
        col = status_rgb.get(cell.status, (80, 80, 80))
        img[max(0, py - half_y) : min(height_px, py + half_y + 1), max(0, px - half_x) : min(width_px, px + half_x + 1)] = col

    # 2. Estimated emitter rings & centers (NEVER ground truth)
    yy, xx = np.ogrid[:height_px, :width_px]
    for em in emitters:
        cx, cy = to_px(em.x, em.y)
        r_deny = max(3.0, em.estimated_deny_radius_m * sx)
        r_deg = max(5.0, em.estimated_degrade_radius_m * sx)
        dist = np.hypot(xx - cx, yy - cy)
        img[np.abs(dist - r_deg) < 1.2] = (245, 180, 50)
        img[np.abs(dist - r_deny) < 1.4] = (245, 80, 80)
        img[max(0, cy - 4) : min(height_px, cy + 5), max(0, cx - 1) : min(width_px, cx + 2)] = (80, 235, 255)
        img[max(0, cy - 1) : min(height_px, cy + 2), max(0, cx - 4) : min(width_px, cx + 5)] = (80, 235, 255)

    # 3. Mission target marker
    if mission_target is not None:
        tx, ty = to_px(mission_target[0], mission_target[1])
        img[max(0, ty - 4) : min(height_px, ty + 5), max(0, tx - 4) : min(width_px, tx + 5)] = (80, 160, 255)

    # 4. Drone reported positions
    for d in drones:
        dx, dy = to_px(float(d["x"]), float(d["y"]))
        col = (60, 220, 255) if d.get("nav_mode") == "ML_NAV" else (
            (240, 240, 240) if d.get("fix_valid", True) else (255, 90, 90)
        )
        img[max(0, dy - 3) : min(height_px, dy + 4), max(0, dx - 3) : min(width_px, dx + 4)] = col

    return base64.b64encode(_encode_png(img)).decode("ascii")
