"""Helpers for placing street furniture and utility poles from the (fetched) road shapes."""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from .road import NO_SIDEWALK, WIDTHS

CITY_STREETS = {"residential", "tertiary", "secondary", "primary", "unclassified", "living_street"}
BUSY = {"secondary", "tertiary", "primary"}
ROAD_STEP = 8.0  # m along a road used to measure the direction of a branch


def facing_angle(dx: float, dy: float) -> float:
    """`angle` param (deg) of an instance whose front (+Y) must look along (dx, dy)."""
    return round(math.degrees(math.atan2(-dx, dy)), 1)


def lateral_angle(dx: float, dy: float) -> float:
    """`angle` param (deg) of an instance whose +X axis must point along (dx, dy)."""
    return round(math.degrees(math.atan2(dy, dx)), 1)


def road_lines(shapes_by_asset):
    """(shape, LineString, highway, width) of every street with sidewalks."""
    out = []
    for r in shapes_by_asset.get("road", []):
        hw = r.params.get("highway")
        if r.kind != "polyline" or hw not in WIDTHS or hw in NO_SIDEWALK or hw == "service" or r.params.get("bridge"):
            continue
        line = LineString(r.rings[0])
        if line.length > 3:
            out.append((r, line, hw, float(r.params.get("width", WIDTHS[hw]))))
    return out


def intersections(shapes_by_asset):
    """Street junctions: [{"pos": (x, y), "branches": [(angle, (dx, dy), highway, width)] sorted CCW}]
    for points where >= 3 street ends meet (OSM splits ways at junctions)."""
    ends: dict[tuple[int, int], list] = {}
    for r, line, hw, w in road_lines(shapes_by_asset):
        step = min(ROAD_STEP, line.length / 2)
        for at, ahead in ((0.0, step), (line.length, line.length - step)):
            p, q = line.interpolate(at), line.interpolate(ahead)
            d = (q.x - p.x, q.y - p.y)
            ln = math.hypot(*d) or 1.0
            key = (round(p.x / 1.5), round(p.y / 1.5))
            ends.setdefault(key, []).append(((p.x, p.y), (d[0] / ln, d[1] / ln), hw, w))
    out = []
    for key in sorted(ends):
        items = ends[key]
        if len(items) < 3:
            continue
        pos = (sum(i[0][0] for i in items) / len(items), sum(i[0][1] for i in items) / len(items))
        br = sorted(((math.atan2(i[1][1], i[1][0]), i[1], i[2], i[3]) for i in items), key=lambda b: b[0])
        out.append({"pos": pos, "branches": br})
    return out


def corners(junction):
    """Sidewalk corners of a junction: [{"pos", "tangent", "toward" (unit vector to the junction center),
    "a", "b" (the two adjacent branches)}]; the pos is mid-sidewalk, on the bisector of two streets."""
    br = junction["branches"]
    px, py = junction["pos"]
    out = []
    for i, a in enumerate(br):
        b = br[(i + 1) % len(br)]
        theta = (b[0] - a[0]) % (2 * math.pi)
        if theta < 0.35 or theta > math.pi * 0.98:
            continue
        mid = a[0] + theta / 2
        t = min(14.0, (max(a[3], b[3]) / 2 + 1.2) / math.sin(theta / 2))
        bx, by = math.cos(mid), math.sin(mid)
        out.append({"pos": (px + bx * t, py + by * t), "tangent": (-by, bx), "toward": (-bx, -by),
                    "a": a, "b": b, "junction": (px, py)})
    return out


def near_any(pos, points, dist: float) -> bool:
    d2 = dist * dist
    return any((pos[0] - x) ** 2 + (pos[1] - y) ** 2 < d2 for x, y in points)


def existing_points(shapes_by_asset, name: str):
    return [s.rings[0][0] for s in shapes_by_asset.get(name, []) if s.kind == "point"]


def along(line: LineString, d: float, offset: float):
    """Point at distance d along the line, shifted `offset` m to its left (negative: right),
    with the unit tangent. Returns (x, y, tx, ty)."""
    d = max(0.0, min(line.length, d))
    p, q = line.interpolate(max(0.0, d - 0.5)), line.interpolate(min(line.length, d + 0.5))
    tx, ty = q.x - p.x, q.y - p.y
    ln = math.hypot(tx, ty) or 1.0
    tx, ty = tx / ln, ty / ln
    c = line.interpolate(d)
    return c.x - ty * offset, c.y + tx * offset, tx, ty
