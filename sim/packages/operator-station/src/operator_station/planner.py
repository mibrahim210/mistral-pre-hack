"""Route geometry for the incident agent: go around an avoid zone, or back to a safe zone.

Pure and deterministic, no I/O. Points are ``(x, y)`` in metres, x east, y north; the map is
``0..width`` by ``0..height``. An avoid zone is a circle ``(centre_x, centre_y, radius)``.

The start of a route is the drone's hold point, which usually lies inside the zone (the drone
was stopped after degradation began) or even at its centre (spoofing estimate). So a route may
begin with an *exit*: while it is still inside the circle every leg must head outward (within
``EXIT_MAX_ANGLE_DEG`` of straight away from the centre; from the centre itself any direction
is a way out), and once it has left the circle it must stay out.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Sequence

from sim_core import SafeZoneInfo

Point = tuple[float, float]
Circle = tuple[float, float, float]  # centre x, centre y, radius

CLEARANCE_M = 50.0  # how far outside the avoid circle a planned route stays
BORDER_MARGIN_M = 25.0  # how far inside the map the planner keeps the points it adds
# While inside the circle a leg may deviate this much from "straight away from the centre":
# enough to slide along a map border, not enough to skim around inside the zone.
EXIT_MAX_ANGLE_DEG = 75.0
EXIT_OFFSETS_DEG = (0.0, 20.0, -20.0, 40.0, -40.0, 60.0, -60.0)  # ways out the planner tries
RING_VERTICES = 8  # corners of the polygon a route follows around the circle
_PAD_M = 1.0  # planned corners sit this much beyond the clearance, to absorb rounding
_TOL = 1e-6


def path_length(start: Point, waypoints: Sequence[Point]) -> float:
    """Length in metres of the polyline ``start -> waypoints[0] -> ...``."""
    pts = [start, *waypoints]
    return sum(math.dist(a, b) for a, b in itertools.pairwise(pts))


def inside_map(p: Point, width: float | None, height: float | None, border_m: float = 0.0) -> bool:
    """True when ``p`` is on the map, at least ``border_m`` from its edge. A bound that is None
    is not checked."""
    x, y = p
    if width is not None and not (border_m - _TOL <= x <= width - border_m + _TOL):
        return False
    return height is None or (border_m - _TOL <= y <= height - border_m + _TOL)


def _segment_distance(c: Point, a: Point, b: Point) -> float:
    """Distance from ``c`` to the segment ``a-b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    if n2 <= 0.0:
        return math.dist(c, a)
    t = max(0.0, min(1.0, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / n2))
    return math.dist(c, (a[0] + t * dx, a[1] + t * dy))


def _exit_fraction(c: Point, r: float, a: Point, b: Point) -> float | None:
    """With ``a`` inside the circle: how far along ``a -> b`` (0..1) the segment leaves it, or
    None when ``b`` is still inside. A segment that starts inside a circle leaves it at most
    once."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - c[0], a[1] - c[1]
    qa = dx * dx + dy * dy
    if qa <= 0.0:
        return None
    qb = 2 * (fx * dx + fy * dy)
    qc = fx * fx + fy * fy - r * r
    disc = qb * qb - 4 * qa * qc
    if disc < 0.0:
        return None
    t = (-qb + math.sqrt(disc)) / (2 * qa)
    return t if t <= 1.0 else None


def route_is_clear(
    start: Point,
    waypoints: Sequence[Point],
    avoid: Circle | None = None,
    *,
    margin_m: float = CLEARANCE_M,
    width: float | None = None,
    height: float | None = None,
) -> bool:
    """Whether the polyline ``start -> waypoints`` is a flyable way out of / around ``avoid``.

    Every waypoint must be finite and on the map (``start`` is not checked: it is where the
    drone already is). Against the circle grown by ``margin_m``: a start outside it means no
    segment may enter it; a start inside it means the route may first leave it, each leg inside
    heading outward within ``EXIT_MAX_ANGLE_DEG`` of radial, and must then stay out.
    A route that never leaves the circle, or an empty one, is not clear.
    """
    if not waypoints:
        return False
    for p in waypoints:
        if not (math.isfinite(p[0]) and math.isfinite(p[1])) or not inside_map(p, width, height):
            return False
    if avoid is None:
        return True
    c, r = (avoid[0], avoid[1]), avoid[2] + margin_m
    inside = math.dist(start, c) < r - _TOL
    min_cos = math.cos(math.radians(EXIT_MAX_ANGLE_DEG))
    a = start
    for b in waypoints:
        if inside:
            out, leg = math.dist(a, c), math.dist(a, b)
            if out > 1.0 and leg > 0.0:
                dot = (b[0] - a[0]) * (a[0] - c[0]) + (b[1] - a[1]) * (a[1] - c[1])
                if dot < min_cos * out * leg - _TOL:
                    return False  # across or along the zone, not a way out of it
            inside = _exit_fraction(c, r, a, b) is None
        elif _segment_distance(c, a, b) < r - _TOL:
            return False
        a = b
    return not inside


def _shortest(
    start: Point,
    goal: Point,
    avoid: Circle | None,
    margin_m: float,
    width: float | None,
    height: float | None,
) -> list[Point] | None:
    """Shortest clear route from ``start`` to ``goal`` (start not included), or None.

    Straight when that is clear; otherwise along the corners of a regular polygon drawn around
    the circle. Corners off the map are not used, which is what sends the route around the
    other side when the circle sits against the border.
    """
    if not inside_map(goal, width, height):
        return None
    if avoid is None or route_is_clear(start, [goal], avoid, margin_m=margin_m):
        return [goal]
    c, r = (avoid[0], avoid[1]), avoid[2] + margin_m
    if math.dist(goal, c) < r - _TOL:
        return None
    d0 = math.dist(start, c)
    ref = start if d0 > 1.0 else goal
    a0 = math.atan2(ref[1] - c[1], ref[0] - c[0])
    rho = (r + _PAD_M) / math.cos(math.pi / RING_VERTICES)
    ring = []
    for k in range(RING_VERTICES):
        ang = a0 + 2 * math.pi * k / RING_VERTICES
        p = (round(c[0] + rho * math.cos(ang), 1), round(c[1] + rho * math.sin(ang), 1))
        if inside_map(p, width, height, BORDER_MARGIN_M):
            ring.append(p)
    exits = []
    if 1.0 < d0 < r - _TOL:
        # Ways out: where rays from the start, straight away from the centre and fanned to
        # either side, reach the polygon's circle. From there the corners are in sight.
        for off in EXIT_OFFSETS_DEG:
            ang = a0 + math.radians(off)
            far = (start[0] + 3 * rho * math.cos(ang), start[1] + 3 * rho * math.sin(ang))
            t = _exit_fraction(c, rho, start, far)
            if t is None:
                continue
            p = (
                round(start[0] + t * (far[0] - start[0]), 1),
                round(start[1] + t * (far[1] - start[1]), 1),
            )
            if inside_map(p, width, height, BORDER_MARGIN_M):
                exits.append(p)
    nodes = [start, *exits, *ring, goal]
    last = len(nodes) - 1
    best = {0: 0.0}
    prev: dict[int, int] = {}
    done: set[int] = set()
    queue = [(0.0, 0)]
    while queue:
        dist, i = heapq.heappop(queue)
        if i in done:
            continue
        done.add(i)
        if i == last:
            break
        for j in range(1, len(nodes)):
            if j in done or not route_is_clear(nodes[i], [nodes[j]], avoid, margin_m=margin_m):
                continue
            nd = dist + math.dist(nodes[i], nodes[j])
            if nd < best.get(j, math.inf) - _TOL:
                best[j], prev[j] = nd, i
                heapq.heappush(queue, (nd, j))
    if last not in prev:
        return None
    path, i = [], last
    while i != 0:
        path.append(nodes[i])
        i = prev[i]
    return path[::-1]


def plan_detour(
    start: Point,
    waypoints: Sequence[Point],
    avoid: Circle | None = None,
    *,
    margin_m: float = CLEARANCE_M,
    width: float | None = None,
    height: float | None = None,
) -> list[Point] | None:
    """A route from ``start`` through the remaining mission ``waypoints`` that goes around
    ``avoid``. ``start`` is not repeated in the result.

    Intermediate waypoints that lie in the zone (grown by ``margin_m``), off the map, or that
    cannot be reached are dropped. Returns None when there are no waypoints, when the last one
    (the destination) is in the zone or off the map, or when no route reaches it.
    """
    if not waypoints:
        return None
    route: list[Point] = []
    cur = start
    final = len(waypoints) - 1
    for i, raw in enumerate(waypoints):
        goal = (float(raw[0]), float(raw[1]))
        if i < final and math.dist(cur, goal) < 1.0:
            continue  # already there
        leg = _shortest(cur, goal, avoid, margin_m, width, height)
        if leg is None:
            if i == final:
                return None
            continue
        route.extend(leg)
        cur = goal
    return route


def plan_return(
    start: Point,
    safe_zones: Sequence[SafeZoneInfo],
    avoid: Circle | None = None,
    *,
    margin_m: float = CLEARANCE_M,
    width: float | None = None,
    height: float | None = None,
) -> tuple[SafeZoneInfo, list[Point]] | None:
    """The closest safe zone and the route to its centre (``start`` not repeated), or None.

    "Closest" is by length of the clear route, not as the crow flies. A zone whose centre is in
    the avoid circle (grown by ``margin_m``) or off the map is not safe; ties go to the zone
    listed first.
    """
    found: tuple[SafeZoneInfo, list[Point]] | None = None
    shortest = math.inf
    for zone in safe_zones:
        route = _shortest(start, (zone.x, zone.y), avoid, margin_m, width, height)
        if route is None:
            continue
        length = path_length(start, route)
        if length < shortest - _TOL:
            found, shortest = (zone, route), length
    return found
