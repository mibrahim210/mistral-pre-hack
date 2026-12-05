"""Route geometry: leaving and going around an avoid circle, back to a safe zone."""

import itertools
import math

from operator_station.planner import (
    BORDER_MARGIN_M,
    CLEARANCE_M,
    path_length,
    plan_detour,
    plan_return,
    route_is_clear,
)
from sim_core import SafeZoneInfo

W, H = 6000.0, 4000.0
ZONE = (2000.0, 2000.0, 400.0)


def clearance(start, route, zone, skip=1):
    """Smallest distance to the zone's centre over the legs after the first ``skip``."""
    pts = [start, *route][skip:]
    c = zone[:2]
    out = math.inf
    for a, b in itertools.pairwise(pts):
        for i in range(101):
            p = (a[0] + (b[0] - a[0]) * i / 100, a[1] + (b[1] - a[1]) * i / 100)
            out = min(out, math.dist(p, c))
    return out


def test_route_is_clear_basics():
    assert route_is_clear((0, 0), [(100, 0)])
    assert not route_is_clear((0, 0), [])  # nothing to fly
    assert not route_is_clear((0, 0), [(math.nan, 0)])
    assert not route_is_clear((0, 0), [(100, -5)], width=W, height=H)
    assert route_is_clear((-10, 0), [(100, 0)], width=W, height=H)  # the start is not checked
    # outside to outside: straight through is not clear, both end points being outside
    assert not route_is_clear((1000, 2000), [(3000, 2000)], ZONE)
    assert route_is_clear((1000, 2000), [(1000, 3000), (3000, 3000)], ZONE)
    # the margin counts
    assert route_is_clear((1000, 2420), [(3000, 2420)], ZONE, margin_m=0)
    assert not route_is_clear((1000, 2420), [(3000, 2420)], ZONE, margin_m=50)


def test_route_may_leave_the_zone_but_not_cross_it():
    start = (1700.0, 2000.0)  # 300 m west of the centre, inside
    assert route_is_clear(start, [(1000, 2000)], ZONE)  # straight out, away from the centre
    assert not route_is_clear(start, [(3000, 2000)], ZONE)  # out the far side, via the centre
    assert not route_is_clear(start, [(1800, 2000)], ZONE)  # never leaves
    assert not route_is_clear(start, [(1000, 2000), (1000, 3000), (2000, 2100)], ZONE)  # back in
    # from the centre every direction is a way out
    centre = (2000.0, 2000.0)
    assert route_is_clear(centre, [(3000, 2000)], ZONE)
    assert route_is_clear(centre, [(2000, 500)], ZONE)


def test_detour_from_inside_the_zone_exits_then_goes_around():
    start = (1650.0, 2000.0)  # just inside the western edge, heading east
    dest = (4000.0, 2000.0)
    route = plan_detour(start, [dest], ZONE, width=W, height=H)
    assert route is not None and route[-1] == dest and start not in route
    assert 2 <= len(route) <= 6
    assert route[0][0] < start[0]  # the first leg backs out of the circle, away from the centre
    assert route_is_clear(start, route, ZONE, width=W, height=H)
    assert clearance(start, route, ZONE) >= ZONE[2] + CLEARANCE_M - 1e-6
    assert path_length(start, route) < 2 * math.dist(start, dest)
    assert route == plan_detour(start, [dest], ZONE, width=W, height=H)  # deterministic


def test_detour_from_outside_and_straight_when_nothing_is_in_the_way():
    assert plan_detour((0.0, 0.0), [(500.0, 0.0), (500.0, 500.0)], ZONE) == [(500, 0), (500, 500)]
    assert plan_detour((0.0, 0.0), [(500.0, 0.0)], None) == [(500.0, 0.0)]
    route = plan_detour((1000.0, 2000.0), [(3000.0, 2000.0)], ZONE, width=W, height=H)
    assert route is not None and len(route) > 1 and route[-1] == (3000.0, 2000.0)
    assert clearance((1000.0, 2000.0), route, ZONE, skip=0) >= ZONE[2] + CLEARANCE_M - 1e-6


def test_start_at_the_centre_goes_straight_out():
    centre = (2000.0, 2000.0)
    assert plan_detour(centre, [(4000.0, 2000.0)], ZONE, width=W, height=H) == [(4000.0, 2000.0)]
    zone, route = plan_return(centre, [SafeZoneInfo(zone_id="base", x=500, y=500)], ZONE)
    assert zone.zone_id == "base" and route == [(500.0, 500.0)]


def test_zone_against_the_border_is_passed_on_the_open_side():
    zone = (2000.0, 200.0, 400.0)  # sticks out of the southern border
    start, dest = (1000.0, 100.0), (3000.0, 100.0)
    route = plan_detour(start, [dest], zone, width=W, height=H)
    assert route is not None and route[-1] == dest
    assert all(0 <= x <= W and 0 <= y <= H for x, y in route)
    assert all(y >= BORDER_MARGIN_M for _x, y in route[:-1])
    assert max(y for _x, y in route) > zone[1] + zone[2]  # over the top
    assert route_is_clear(start, route, zone, width=W, height=H)
    # held on the border itself, inside the zone: the exit may not leave the map
    start = (1650.0, 0.0)
    route = plan_detour(start, [(3000.0, 0.0)], zone, width=W, height=H)
    assert route is not None and all(0 <= x <= W and 0 <= y <= H for x, y in route)
    assert route_is_clear(start, route, zone, width=W, height=H)


def test_no_detour_when_the_map_leaves_no_way_around():
    zone = (2000.0, 500.0, 600.0)  # spans the whole height of a narrow map
    assert plan_detour((500.0, 500.0), [(3500.0, 500.0)], zone, width=4000.0, height=1000.0) is None
    assert plan_detour((500.0, 500.0), [(3500.0, 500.0)], zone) is not None  # no bounds, no limit


def test_destination_inside_the_zone_has_no_detour():
    assert plan_detour((1000.0, 2000.0), [(2100.0, 2000.0)], ZONE, width=W, height=H) is None
    assert plan_detour((1000.0, 2000.0), [(2430.0, 2000.0)], ZONE) is None  # within the margin
    assert plan_detour((1000.0, 2000.0), [], ZONE) is None
    assert plan_detour((1000.0, 2000.0), [(7000.0, 2000.0)], ZONE, width=W, height=H) is None


def test_waypoints_inside_the_zone_are_dropped():
    start = (1000.0, 2000.0)
    route = plan_detour(start, [(2000.0, 2100.0), (3000.0, 2000.0), (3000.0, 3500.0)], ZONE)
    assert route is not None and (2000.0, 2100.0) not in route
    assert (3000.0, 2000.0) in route and route[-1] == (3000.0, 3500.0)
    assert route_is_clear(start, route, ZONE)


def test_closest_safe_zone_is_by_clear_path_not_straight_line():
    start = (1500.0, 2000.0)  # inside, west of the centre
    near_behind_zone = SafeZoneInfo(zone_id="east", x=2600, y=2000)  # 1100 m, across the zone
    far_but_open = SafeZoneInfo(zone_id="west", x=300, y=2000)  # 1200 m, straight out
    zone, route = plan_return(start, [near_behind_zone, far_but_open], ZONE, width=W, height=H)
    assert zone.zone_id == "west" and route == [(300.0, 2000.0)]
    # with nothing to avoid, the nearer one wins
    zone, route = plan_return(start, [near_behind_zone, far_but_open], None)
    assert zone.zone_id == "east" and route == [(2600.0, 2000.0)]


def test_safe_zone_inside_the_avoid_circle_is_skipped():
    start = (1700.0, 2000.0)
    inside = SafeZoneInfo(zone_id="launch", x=1800, y=2000)
    outside = SafeZoneInfo(zone_id="base", x=500, y=500)
    zone, route = plan_return(start, [inside, outside], ZONE, width=W, height=H)
    assert zone.zone_id == "base" and route[-1] == (500.0, 500.0)
    assert route_is_clear(start, route, ZONE, width=W, height=H)
    assert plan_return(start, [inside], ZONE) is None
    assert plan_return(start, [], ZONE) is None
