"""Automatic camera framing for the scene (`plan` computes it, `usdio.write_scene` writes it).

Every camera is a plain spec `{"eye": [x, y, z], "target": [x, y, z], "focal": mm, "near", "far"}` in local
meters, chosen from scene data only (boundary polygon, building footprints + heights, water polygons):

  iso        overview: 3/4 view, long axis of the boundary (minimum rotated rectangle) along the image width
  top        map view straight down, same orientation
  canal      low shot from the water toward the tallest industrial building
  landmark   the most church-like civic building with its surroundings
  block      mid-altitude oblique of the densest residential block

`fit_view` solves distance + aim so that a point cloud fills `fill` of the frame (perspective, 36 mm film).
"""

from __future__ import annotations

import math

import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

HALF_W = 18.0  # half of the 36 mm horizontal aperture
ASPECT = 16 / 9
SLAB_Z = -8.0  # the slab below the ground


def _basis(az: float, el: float):
    """Forward, right, up of a camera looking down `el` deg from azimuth `az` (0 = camera south, CCW)."""
    a, e = math.radians(az), math.radians(el)
    f = np.array([-math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), -math.sin(e)])
    r = np.array([math.cos(a), math.sin(a), 0.0])
    return f, r, np.cross(r, f)


def fit_view(points, az: float, el: float, focal: float, fill: float = 0.9, iters: int = 12):
    """(eye, target) so that `points` (N,3) fit in `fill` of the frame (both axes) with minimum distance."""
    p = np.asarray(points, float)
    f, r, u = _basis(az, el)
    tx, ty = fill * HALF_W / focal, fill * HALF_W / ASPECT / focal
    pf, pr, pu = p @ f, p @ r, p @ u
    cr, cu, cf = (pr.min() + pr.max()) / 2, (pu.min() + pu.max()) / 2, (pf.min() + pf.max()) / 2
    d = 1.0
    for _ in range(iters):
        x, y, z = pr - cr, pu - cu, pf - cf
        d = max(float(np.max(np.abs(x) / tx - z)), float(np.max(np.abs(y) / ty - z)), 1.0)
        depth = d + z
        nx, ny = x / depth, y / depth  # where each point lands, relative to the frame centre
        cr += (nx.min() + nx.max()) / 2 * d  # recentre the aim on the projected bounding box
        cu += (ny.min() + ny.max()) / 2 * d
    target = cr * r + cu * u + cf * f
    return target - d * f, target


def _spec(eye, target, focal, pts=None):
    """`pts` (when given) lets the near plane move out to 40% of the closest point: only for far cameras."""
    eye, target = np.asarray(eye, float), np.asarray(target, float)
    near, far = 1.0, 40000.0
    if pts is not None:
        fwd = (target - eye) / np.linalg.norm(target - eye)
        depth = (np.asarray(pts, float) - eye) @ fwd
        near = max(1.0, 0.4 * float(depth.min()))
    return {"eye": [round(float(v), 2) for v in eye], "target": [round(float(v), 2) for v in target],
            "focal": round(float(focal), 1), "near": round(near, 2), "far": far}


def _ring_pts(poly: Polygon, z: float):
    return [(x, y, z) for x, y in list(poly.exterior.coords)[:-1]]


def _angle_axis(poly: Polygon) -> float:
    """Long axis direction (deg in [0, 180)) of the minimum rotated rectangle."""
    m = list(poly.minimum_rotated_rectangle.exterior.coords)
    e = max(((math.dist(m[i], m[i + 1]), m[i], m[i + 1]) for i in range(2)), key=lambda t: t[0])
    return math.degrees(math.atan2(e[2][1] - e[1][1], e[2][0] - e[1][0])) % 180


def _az_for_axis(ang: float) -> float:
    """Azimuth that puts the direction `ang` along the image width, camera on the southern side."""
    return ang - 180 if ang > 90 else ang


def _building_points(blds, poly=None):
    pts = []
    for b in blds:
        if poly is None or b["poly"].intersects(poly):
            pts += _ring_pts(b["poly"], b["height"] + (14 if b["type"] == "building_civic" else 0))
    return pts


def _blocked(blds, tree, eye, target, skip=()) -> int:
    """How many buildings (other than `skip`) stand in the way of the sight line eye -> target."""
    from shapely.geometry import LineString
    line = LineString([eye[:2], target[:2]])
    n = 0
    for i in tree.query(line):
        b = blds[int(i)]
        if b["id"] in skip:
            continue
        inter = b["poly"].intersection(line)
        if inter.is_empty:
            continue
        t = line.project(inter.centroid) / max(line.length, 1e-6)
        if b["height"] > eye[2] + (target[2] - eye[2]) * t:
            n += 1
    return n


def _inside_building(tree, blds, x, y, margin=2.0) -> bool:
    pt = Point(x, y)
    return any(blds[int(i)]["poly"].buffer(margin).contains(pt) for i in tree.query(pt.buffer(margin)))


def _angdiff(a, b):
    return abs((a - b + 180) % 360 - 180)


def plan_cameras(boundary: Polygon, blds: list[dict], water: list[Polygon]) -> dict:
    """`blds`: dicts {id, type, poly, height}; `water`: shapely polygons. Returns {name: spec}."""
    cams = {}
    bpoly = boundary.convex_hull if not boundary.is_valid else boundary
    mrr = bpoly.minimum_rotated_rectangle
    m = list(mrr.exterior.coords)
    s1, s2 = math.dist(m[0], m[1]), math.dist(m[1], m[2])
    elongated = max(s1, s2) > 1.3 * min(s1, s2)
    az = _az_for_axis(_angle_axis(bpoly)) if elongated else -12.0
    pts = np.array(_ring_pts(bpoly, 0.0) + _ring_pts(bpoly, SLAB_Z) + _building_points(blds, bpoly))
    for name, el, focal, fill in (("iso", 44.0, 65.0, 0.93), ("top", 89.9, 60.0, 0.95)):
        eye, tgt = fit_view(pts, az if name == "iso" or elongated else 0.0, el, focal, fill)
        cams[name] = _spec(eye, tgt, focal, pts)  # overview/map: far away, depth precision matters
    if not blds:
        return cams
    tree = STRtree([b["poly"] for b in blds])
    cams.update(_canal(bpoly, blds, tree, water))
    cams.update(_landmark(bpoly, blds, tree))
    cams.update(_block(bpoly, blds, tree))
    return cams


def _hero(blds):
    pool = [b for b in blds if b["type"] == "building_industrial"] or blds
    return max(pool, key=lambda b: (round(b["height"], 1), b["poly"].area, b["id"]))


def _canal(bpoly, blds, tree, water):
    """Low shot from over the water (or from open ground) toward the tallest industrial building."""
    hero = _hero(blds)
    hc = hero["poly"].centroid
    target = (hc.x, hc.y, hero["height"] * 0.1)
    size = math.sqrt(hero["poly"].area)
    lo, hi = max(110.0, 2.0 * size), max(380.0, 4.5 * size)
    axis = None
    cands = []
    water = [w for w in water if w.area > 400]
    if water:
        big = max(water, key=lambda w: w.area)
        axis = math.radians(_angle_axis(big))
        zone = unary_union(water).buffer(-15).intersection(bpoly.buffer(-25))
        if not zone.is_empty:
            x0, y0, x1, y1 = zone.bounds
            for x in np.arange(x0, x1, 20.0):
                for y in np.arange(y0, y1, 20.0):
                    if zone.contains(Point(x, y)) and bpoly.contains(Point(x, y)) and lo <= math.hypot(x - hc.x, y - hc.y) <= hi:
                        cands.append((x, y))
    clear = [c for c in cands if not _inside_building(tree, blds, c[0], c[1], 30.0)]  # keep off the banks' buildings
    cands = clear or cands
    if not cands:  # no usable water: open ground around the building
        for k in range(24):
            a = 2 * math.pi * k / 24
            for dist in (lo * 1.2, (lo + hi) / 2, hi * 0.9):
                x, y = hc.x + dist * math.cos(a), hc.y + dist * math.sin(a)
                if bpoly.buffer(-20).contains(Point(x, y)) and not _inside_building(tree, blds, x, y, 25.0):
                    cands.append((x, y))
    if not cands:
        return {}
    wunion = unary_union(water) if water else None
    best, best_s = None, -1e9
    for x, y in cands:
        eye = (x, y, 20.0)
        dx, dy = hc.x - x, hc.y - y
        dist = math.hypot(dx, dy)
        align = abs(math.cos(math.atan2(dy, dx) - axis)) if axis is not None else 0.5
        blk = _blocked(blds, tree, eye, target, skip=(hero["id"],))
        wet = 0.0  # share of the first 150 m of the sight line that runs over water
        if wunion is not None:
            from shapely.geometry import LineString
            ahead = LineString([(x, y), (x + dx / max(dist, 1) * min(150.0, dist), y + dy / max(dist, 1) * min(150.0, dist))])
            wet = ahead.intersection(wunion).length / max(ahead.length, 1.0)
        v = np.array([dx, dy]) / max(dist, 1.0)
        nearfield = _blocked(blds, tree, eye, (x + v[0] * 60, y + v[1] * 60, 3.0), skip=(hero["id"],))
        s = 2.0 * align - 0.8 * nearfield + 2.5 * wet - 0.6 * blk - abs(dist - 0.5 * (lo + hi)) / 400 - (3 if _inside_building(tree, blds, x, y, 12.0) else 0)
        if s > best_s + 1e-9:
            best, best_s = eye, s
    pts = _ring_pts(hero["poly"], 0.0) + _ring_pts(hero["poly"], hero["height"])
    if wunion is not None:  # keep some of the canal in the foreground
        v = np.array([hc.x - best[0], hc.y - best[1]])
        v /= np.linalg.norm(v)
        near_w = wunion.intersection(Point(best[0] + v[0] * 70, best[1] + v[1] * 70).buffer(60))
        for g in getattr(near_w, "geoms", [near_w]):
            if g.geom_type == "Polygon":
                pts += _ring_pts(g, 0.0)
    pts = np.array(pts)
    eye, tgt = np.array(best), np.array(target)
    f, r, u = _basis(math.degrees(math.atan2(eye[0] - tgt[0], -(eye[1] - tgt[1]))),
                     math.degrees(math.atan2(eye[2] - tgt[2], math.hypot(*(eye[:2] - tgt[:2])))))
    d = (pts - eye) @ f  # focal from the tightest axis at 55% fill
    nx = np.abs((pts - eye) @ r) / d
    ny = np.abs((pts - eye) @ u) / d
    focal = 0.92 * HALF_W / max(nx.max(), ny.max() * ASPECT)
    focal = float(min(max(focal, 20.0), 90.0))
    return {"canal": _spec(eye, tgt, focal)}


def _church_score(b):
    p = b["poly"]
    if p.area < 150 or p.area > 4000:
        return -1.0
    m = list(p.minimum_rotated_rectangle.exterior.coords)
    s1, s2 = math.dist(m[0], m[1]), math.dist(m[1], m[2])
    ratio = max(s1, s2) / max(min(s1, s2), 1e-6)
    return min(p.area, 1500.0) * (1.5 if 1.4 <= ratio <= 4.5 else 1.0)


def _landmark(bpoly, blds, tree):
    civic = [b for b in blds if b["type"] == "building_civic" and _church_score(b) > 0]
    if not civic:
        return {}
    c = max(civic, key=lambda b: (_church_score(b), b["id"]))
    cc = c["poly"].centroid
    h = c["height"] + 14
    base = _ring_pts(c["poly"], 0.0) + _ring_pts(c["poly"], h)
    ring = Point(cc.x, cc.y).buffer(55.0, 8)  # surroundings
    pts = np.array(base + _ring_pts(ring, 0.0) + _building_points(blds, ring))
    best, best_s = None, -1e9
    for k in range(16):
        a = -180 + 22.5 * k
        eye, tgt = fit_view(pts, a, 27.0, 50.0, 0.78)
        s = (-1.0 * _angdiff(a, -45) / 90 - 0.7 * _blocked(blds, tree, eye, (cc.x, cc.y, h * 0.5), skip=(c["id"],))
             - (4 if _inside_building(tree, blds, eye[0], eye[1]) else 0)
             - (1.0 if not bpoly.buffer(30).contains(Point(eye[0], eye[1])) else 0))
        if s > best_s + 1e-9:
            best, best_s = (eye, tgt), s
    return {"landmark": _spec(*best, 50.0)}


def _block(bpoly, blds, tree):
    res = [b for b in blds if b["type"] == "building_residential"]
    if not res:
        return {}
    W, step = 110.0, 55.0
    x0, y0, x1, y1 = bpoly.bounds
    from shapely.geometry import box
    best, best_s = None, 0.0
    for gx in np.arange(x0, x1, step):
        for gy in np.arange(y0, y1, step):
            win = box(gx, gy, gx + W, gy + W)
            if not bpoly.contains(win.centroid):
                continue
            s = sum(b["poly"].intersection(win).area for b in res if b["poly"].intersects(win))
            if s > best_s + 1e-6:
                best, best_s = win, s
    if best is None:
        return {}
    ins = [b for b in res if b["poly"].intersects(best)]
    # dominant street-grid direction: area-weighted mean of the footprints' long-axis angles (mod 90)
    sx = sum(b["poly"].area * math.cos(math.radians(4 * _angle_axis(b["poly"]))) for b in ins)
    sy = sum(b["poly"].area * math.sin(math.radians(4 * _angle_axis(b["poly"]))) for b in ins)
    th = (math.degrees(math.atan2(sy, sx)) / 4) % 90
    pts = np.array(_ring_pts(best, 0.0) + _building_points(blds, best))
    c = best.centroid
    pick, pick_s = None, -1e9
    for k in range(4):  # look along a street or across it, whichever side is open (sun side preferred)
        az = ((th + 90 * k + 180) % 360) - 180
        eye, tgt = fit_view(pts, az, 38.0, 60.0, 0.88)
        s = (-_blocked(blds, tree, eye, (c.x, c.y, 5.0)) - _angdiff(az, -45) / 180
             - (4 if _inside_building(tree, blds, eye[0], eye[1]) else 0))
        if s > pick_s + 1e-9:
            pick, pick_s = (eye, tgt), s
    return {"block": _spec(*pick, 60.0)}
