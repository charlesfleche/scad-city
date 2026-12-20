"""Shared helpers of the "life" types (cars, trucks, people, squirrels, cats): objects that are NOT in
OpenStreetMap and are invented at import time. One `LifeContext` per import run holds the street
network, buildings, parks and a collision grid, so the types do not overlap each other."""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.prepared import prep

from ..mesh import Model
from .base import Param, Shape
from .ground import PARKS, rings_to_polygon
from .street_util import intersections, road_lines

_CTX: tuple | None = None


def placement_params(extra=()):
    return [*extra,
            Param("angle", float, 0.0, "Rotation around Z (deg): the front looks to +Y", from_osm=True,
                  placement=True, range=(0, 360)),
            Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True,
                  placement=True)]


def heading(dx: float, dy: float) -> float:
    """`angle` param (deg) of an instance whose front (+Y) looks along (dx, dy)."""
    return round(math.degrees(math.atan2(-dx, dy)) % 360, 1)


def oriented_box(x: float, y: float, angle_deg: float, width: float, length: float, margin: float = 0.0) -> Polygon:
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    hw, hl = width / 2 + margin, length / 2 + margin
    pts = [(-hw, -hl), (hw, -hl), (hw, hl), (-hw, hl)]
    return Polygon([(x + px * c - py * s, y + px * s + py * c) for px, py in pts])


class LifeContext:
    """Street lines, junctions, buildings, parks and a collision grid shared by the life types."""

    def __init__(self, by_asset: dict, seed):
        self.by_asset = by_asset
        self.seed = seed
        self.roads = sorted(road_lines(by_asset), key=lambda r: r[0].id)
        self.junctions = [j["pos"] for j in intersections(by_asset)]
        self.hydrants = [s.rings[0][0] for s in by_asset.get("fire_hydrant", []) if s.kind == "point"]
        self.crossings = []
        for r in by_asset.get("road", []):
            if r.kind == "polyline" and r.params.get("footway") == "crossing":
                self.crossings.append(LineString(r.rings[0]).centroid.coords[0])
        self.buildings = [(n, s, rings_to_polygon(s.rings)) for n, shapes in sorted(by_asset.items())
                          if n.startswith("building_") or n == "silo" for s in shapes if s.kind == "polygon"]
        bpolys = [p for _, _, p in self.buildings if not p.is_empty]
        self.building_union = unary_union(bpolys) if bpolys else Polygon()
        self._bprep = prep(self.building_union.buffer(0.8)) if bpolys else None
        carriage = [line.buffer(w / 2 + 0.3, cap_style=2) for _, line, _, w in self.roads]
        for r in by_asset.get("road", []):  # service roads / alleys are driveable too
            if r.kind == "polyline" and r.params.get("highway") == "service":
                carriage.append(LineString(r.rings[0]).buffer(float(r.params.get("width", 3.2)) / 2, cap_style=2))
        self.road_union = unary_union(carriage) if carriage else Polygon()
        self.parks = [(g, rings_to_polygon(g.rings)) for g in by_asset.get("ground", [])
                      if g.params.get("landuse") in PARKS]
        self.parkings = [(g, rings_to_polygon(g.rings)) for g in by_asset.get("ground", [])
                         if g.params.get("landuse") == "parking"]
        self.grid: dict[tuple[int, int], list[Polygon]] = {}
        self._near_grids: dict = {}

    # ---- collision grid -----------------------------------------------------------------------
    def _cells(self, poly):
        x0, y0, x1, y1 = poly.bounds
        return [(i, j) for i in range(int(x0 // 10), int(x1 // 10) + 1) for j in range(int(y0 // 10), int(y1 // 10) + 1)]

    def free(self, poly) -> bool:
        return not any(poly.intersects(q) for c in self._cells(poly) for q in self.grid.get(c, ()))

    def claim(self, poly):
        for c in self._cells(poly):
            self.grid.setdefault(c, []).append(poly)

    def in_building(self, x: float, y: float) -> bool:
        return bool(self._bprep and self._bprep.contains(Point(x, y)))

    def near(self, pos, pts, dist: float) -> bool:
        """Is any of `pts` (append-only list of (x, y)) closer than `dist` to `pos`? Uses a 16 m hash
        grid kept per list (extended when the list grows), so it does not scan every point."""
        ent = self._near_grids.get(id(pts))
        if ent is None or ent[0] is not pts or ent[1] > len(pts):
            ent = self._near_grids[id(pts)] = [pts, 0, {}]
        grid = ent[2]
        for i in range(ent[1], len(pts)):
            x, y = pts[i]
            grid.setdefault((int(x // 16), int(y // 16)), []).append((x, y))
        ent[1] = len(pts)
        r = int(dist // 16) + 1
        cx, cy = int(pos[0] // 16), int(pos[1] // 16)
        d2 = dist * dist
        for i in range(cx - r, cx + r + 1):
            for j in range(cy - r, cy + r + 1):
                for x, y in grid.get((i, j), ()):
                    if (pos[0] - x) ** 2 + (pos[1] - y) ** 2 < d2:
                        return True
        return False


def context(by_asset: dict, seed) -> LifeContext:
    """One context per import run (identified by the shapes dict)."""
    global _CTX
    if _CTX is None or _CTX[0] is not by_asset or _CTX[1] != seed:
        _CTX = (by_asset, seed, LifeContext(by_asset, seed))
    return _CTX[2]


def pick_weighted(rng, items: list[tuple[str, float]]) -> str:
    total = sum(w for _, w in items)
    t = rng.uniform(0, total)
    for name, w in items:
        t -= w
        if t <= 0:
            return name
    return items[-1][0]


def tris(parts) -> int:
    return sum(len(p.shape.t) for p in parts)


# ---- modeling helpers --------------------------------------------------------------------------
def yz_prism(m: Model, color, profile, x0: float, x1: float):
    """Convex side profile [(y, z)] extruded along X from x0 to x1."""
    k = len(profile)
    pts = [(x0, y, z) for y, z in profile] + [(x1, y, z) for y, z in profile]
    faces = [list(range(k)), list(range(k, 2 * k))]
    faces += [[i, (i + 1) % k, k + (i + 1) % k, k + i] for i in range(k)]
    m.solid(color, pts, faces)


class Scaled:
    """A Model wrapper multiplying every coordinate by k (small people, big squirrels...)."""

    def __init__(self, m: Model, k: float):
        self.m, self.k = m, k

    def _p(self, p):
        return tuple(v * self.k for v in p)

    def box(self, color, x0, x1, y0, y1, z0, z1):
        k = self.k
        self.m.box(color, x0 * k, x1 * k, y0 * k, y1 * k, z0 * k, z1 * k)

    def cyl(self, color, cx, cy, r0, r1, z0, z1, n=8, **kw):
        k = self.k
        self.m.cyl(color, cx * k, cy * k, r0 * k, r1 * k, z0 * k, z1 * k, n=n, **kw)

    def tube(self, color, p0, p1, r0, r1=None, n=6, caps=True):
        self.m.tube(color, self._p(p0), self._p(p1), r0 * self.k, None if r1 is None else r1 * self.k, n=n, caps=caps)

    def blob(self, color, c, rx, ry=None, rz=None, n=8, rings=4, color_top=None):
        k = self.k
        self.m.blob(color, self._p(c), rx * k, (ry or rx) * k, (rz or rx) * k, n=n, rings=rings, color_top=color_top)

    def prism(self, color, profile, y0, y1):
        k = self.k
        self.m.prism(color, [(x * k, z * k) for x, z in profile], y0 * k, y1 * k)

    def solid(self, color, pts, faces):
        self.m.solid(color, [self._p(p) for p in pts], faces)
