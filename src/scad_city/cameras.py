"""Automatic camera framing for the scene (`plan` computes it, `usdio.write_scene` writes it).

Every camera is a plain spec `{"eye": [x, y, z], "target": [x, y, z], "focal": mm, "near", "far"}` in local
meters, chosen from scene data only (boundary polygon, building footprints + heights, water polygons):

  iso        overview: 3/4 view, long axis of the boundary (minimum rotated rectangle) along the image width
  top        map view straight down, same orientation
  canal      postcard shot: eye low over the water looking along it, a waterside industrial building at one side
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
EYE_Z = 10.0  # canal camera height over the water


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
    near, far = 1.0, max(40000.0, 2.0 * float(np.linalg.norm(target - eye)))  # an island is seen from 80 km
    if pts is not None:
        fwd = (target - eye) / np.linalg.norm(target - eye)
        depth = (np.asarray(pts, float) - eye) @ fwd
        near = max(1.0, 0.4 * float(depth.min()))
    return {"eye": [round(float(v), 2) for v in eye], "target": [round(float(v), 2) for v in target],
            "focal": round(float(focal), 1), "near": round(near, 2), "far": far}


_TERRAIN = None  # set by plan_cameras: the terrain the scene stands on (None: flat, z = 0)


def _g(x, y) -> float:
    """Terrain height under a point."""
    return float(_TERRAIN.height(x, y)) if _TERRAIN is not None else 0.0


def _ring_pts(poly: Polygon, z: float, absolute: bool = False):
    """Ring vertices at z above the terrain (`absolute`: at z)."""
    return [(x, y, z + (0.0 if absolute else _g(x, y))) for x, y in list(poly.exterior.coords)[:-1]]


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
        if "_z" not in b:
            b["_z"] = _g(*b["poly"].centroid.coords[0])  # base of the building on the terrain
        if b["_z"] + b["height"] > eye[2] + (target[2] - eye[2]) * t:
            n += 1
    return n


def _inside_building(tree, blds, x, y, margin=2.0) -> bool:
    pt = Point(x, y)
    return any(blds[int(i)]["poly"].buffer(margin).contains(pt) for i in tree.query(pt.buffer(margin)))


def _angdiff(a, b):
    return abs((a - b + 180) % 360 - 180)


def plan_cameras(boundary: Polygon, blds: list[dict], water: list[Polygon], terrain=None) -> dict:
    """`blds`: dicts {id, type, poly, height}; `water`: shapely polygons; `terrain`: a `terrain.Terrain` (cameras
    aim at the ground, not at z = 0). Returns {name: spec}."""
    global _TERRAIN
    _TERRAIN = terrain
    cams = {}
    bpoly = boundary.convex_hull if not boundary.is_valid else boundary
    mrr = bpoly.minimum_rotated_rectangle
    if mrr.geom_type != "Polygon":  # degenerate boundary (point / collinear): no cameras
        return {}
    m = list(mrr.exterior.coords)
    s1, s2 = math.dist(m[0], m[1]), math.dist(m[1], m[2])
    elongated = max(s1, s2) > 1.3 * min(s1, s2)
    az = _az_for_axis(_angle_axis(bpoly)) if elongated else -12.0
    pts = np.array(_ring_pts(bpoly, 0.0) + _ring_pts(bpoly, SLAB_Z, True) + _building_points(blds, bpoly))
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


def _hero(blds, water):
    """Tallest industrial building within ~150 m of the water (else the best height-minus-distance one)."""
    pool = [b for b in blds if b["type"] == "building_industrial"] or blds
    wu = unary_union(water) if water else None

    def dist(b):
        return b["poly"].distance(wu) if wu is not None else 0.0
    near = [b for b in pool if dist(b) <= 150.0]
    if near:
        return max(near, key=lambda b: (round(b["height"], 1), b["poly"].area, b["id"]))
    return max(pool, key=lambda b: (b["height"] - dist(b) / 10, b["poly"].area, b["id"]))


def _ray_len(geom, x, y, a, cap):
    """Length of the ray from (x, y) along bearing `a` (rad) that runs inside `geom`, up to `cap`."""
    from shapely.geometry import LineString
    return geom.intersection(LineString([(x, y), (x + cap * math.cos(a), y + cap * math.sin(a))])).length


def _canal(bpoly, blds, tree, water):
    """Postcard shot: eye low over the water, looking along it, the waterside industrial hero on one side."""
    from shapely.geometry import LineString
    water = [w for w in water if w.area > 400]
    hero = _hero(blds, water)
    hc = hero["poly"].centroid
    hh = hero["height"]
    focal = 34.0
    if not water:  # no water: open ground around the hero, looking at it from a distance
        size = math.sqrt(hero["poly"].area)
        lo, hi = max(110.0, 2.0 * size), max(380.0, 4.5 * size)
        best, best_s = None, -1e9
        for k in range(24):
            a = 2 * math.pi * k / 24
            for dist in (lo * 1.2, (lo + hi) / 2, hi * 0.9):
                x, y = hc.x + dist * math.cos(a), hc.y + dist * math.sin(a)
                if not bpoly.buffer(-20).contains(Point(x, y)) or _inside_building(tree, blds, x, y, 25.0):
                    continue
                s = -_blocked(blds, tree, (x, y, _g(x, y) + EYE_Z), (hc.x, hc.y, _g(hc.x, hc.y) + hh * 0.3), skip=(hero["id"],)) - abs(dist - (lo + hi) / 2) / 400
                if s > best_s:
                    best, best_s = (x, y, math.atan2(hc.y - y, hc.x - x)), s
        if best is None:
            return {}
        x, y, aim = best
        return {"canal": _canal_spec(x, y, aim, hero, hc, focal)}
    wunion = unary_union(water)
    zone = wunion.buffer(-5)
    if zone.is_empty:
        zone = wunion
    zone = zone.intersection(bpoly.buffer(-5))
    if zone.is_empty:
        return {}
    x0, y0, x1, y1 = zone.bounds
    step = max(3.0, min(20.0, math.sqrt(zone.area) / 25))
    hfov = math.atan(HALF_W / focal)
    hpts = np.array(_ring_pts(hero["poly"], 0.0) + _ring_pts(hero["poly"], hh))
    best, best_s = None, -1e9
    for x in np.arange(x0, x1, step):
        for y in np.arange(y0, y1, step):
            if not zone.contains(Point(x, y)):
                continue
            dist = math.hypot(hc.x - x, hc.y - y)
            if not 70.0 <= dist <= 450.0:
                continue
            bear = math.atan2(hc.y - y, hc.x - x)
            eye = (x, y, _g(x, y) + EYE_Z)
            blk = _blocked(blds, tree, eye, (hc.x, hc.y, _g(hc.x, hc.y) + hh * 0.6), skip=(hero["id"],))
            for aim in [math.radians(10.0 * k) for k in range(36)] + [bear - 0.35 * hfov, bear + 0.35 * hfov]:
                off = (bear - aim + math.pi) % (2 * math.pi) - math.pi
                if abs(off) > 0.62 * hfov or abs(off) < 0.12 * hfov:  # hero on one side, well inside the frame
                    continue
                f_need, _ = _canal_pose(np.array(eye), aim, hpts, 34.0)
                if f_need <= 0.0:  # the eye is inside the hero's depth range
                    continue
                wet = _ray_len(wunion, x, y, aim, 220.0) / 220.0
                ax, ay = math.cos(aim), math.sin(aim)
                flank = max(_ray_len(wunion, x, y, aim + d, 120.0) for d in (-0.35, 0.35)) / 120.0
                s = (4.0 * wet - max(0.0, 28.0 - f_need) / 6.0 + 0.8 * flank - 1.2 * blk - abs(dist - 220.0) / 500.0 - abs(abs(off) - 0.4 * hfov) / hfov
                     - (3 if _inside_building(tree, blds, x, y, 12.0) else 0))
                if s > best_s + 1e-9 - 3.0:  # a building crowding the near field spoils the shot
                    wedge = Polygon([(x, y), (x + 60 * math.cos(aim - hfov), y + 60 * math.sin(aim - hfov)),
                                     (x + 60 * math.cos(aim + hfov), y + 60 * math.sin(aim + hfov))])
                    crowd = sum(blds[int(i)]["poly"].intersection(wedge).area for i in tree.query(wedge)
                                if blds[int(i)]["id"] != hero["id"]) / wedge.area
                    s -= 4.0 * crowd
                if s > best_s + 1e-9:
                    best, best_s = (x, y, aim), s
    if best is None:
        return {}
    x, y, aim = best
    return {"canal": _canal_spec(x, y, aim, hero, hc, focal)}


def _canal_pose(eye, aim, pts, focal):
    """(focal, forward) for an eye looking along `aim`, pitched so the horizon sits one third from the top of
    the frame; the focal length (<= `focal`) is the longest that keeps `pts` within 90% of the frame."""
    for _ in range(3):  # the pitch depends on the focal length, the fit on the pitch
        pitch = math.atan((HALF_W / ASPECT / focal) / 3.0)
        fwd = np.array([math.cos(aim) * math.cos(pitch), math.sin(aim) * math.cos(pitch), -math.sin(pitch)])
        right = np.array([math.sin(aim), -math.cos(aim), 0.0])
        up = np.cross(right, fwd)
        rel = pts - eye
        d = rel @ fwd
        if d.min() <= 1.0:
            return 0.0, fwd
        need = 0.9 * HALF_W / max(float(np.max(np.abs(rel @ right) / d)), float(np.max(np.abs(rel @ up) / d)) * ASPECT)
        focal = min(focal, need)
    return focal, fwd


def _canal_spec(x, y, aim, hero, hc, focal):
    eye = np.array([x, y, _g(x, y) + EYE_Z])
    pts = np.array(_ring_pts(hero["poly"], 0.0) + _ring_pts(hero["poly"], hero["height"]))
    focal, fwd = _canal_pose(eye, aim, pts, focal)
    focal = min(max(focal, 22.0), 40.0)
    f2, fwd = _canal_pose(eye, aim, pts, focal)  # pitch for the final focal length
    return _spec(eye, eye + 100.0 * fwd, focal)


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
        s = (-1.0 * _angdiff(a, -45) / 90 - 0.7 * _blocked(blds, tree, eye, (cc.x, cc.y, _g(cc.x, cc.y) + h * 0.5), skip=(c["id"],))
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
    rtree = STRtree([b["poly"] for b in res])
    for gx in np.arange(x0, x1, step):
        for gy in np.arange(y0, y1, step):
            win = box(gx, gy, gx + W, gy + W)
            if not bpoly.contains(win.centroid):
                continue
            hits = sorted(rtree.query(win, predicate="intersects"))  # original order: identical float sums
            s = sum(res[i]["poly"].intersection(win).area for i in hits)
            if s > best_s + 1e-6:
                best, best_s = win, s
    if best is None:
        return {}
    ins = [res[i] for i in sorted(rtree.query(best, predicate="intersects"))]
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
        s = (-_blocked(blds, tree, eye, (c.x, c.y, _g(c.x, c.y) + 5.0)) - _angdiff(az, -45) / 180
             - (4 if _inside_building(tree, blds, eye[0], eye[1]) else 0))
        if s > pick_s + 1e-9:
            pick, pick_s = (eye, tgt), s
    return {"block": _spec(*pick, 60.0)}
