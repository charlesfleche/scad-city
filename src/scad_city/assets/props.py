"""Shared bits of the small "prop" asset types (signals, crossings, shop signs, playground...).

`Prop` is an instanced point type matched by a tag table (`TAGS = {"amenity": {"telephone"}}`); ways
and areas with such tags become one prop at their centroid. Helpers read the OSM context around an
element while the osm layer is built (`to_guide`): the road or railway that passes through / near a
node (direction, width) and the nearest building facade (position + outward normal) for shop signs.

All props are modelled with the front on +Y, the base at the origin, z up.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

from ..palette import hex_color
from .base import AssetType, Param, Shape, shape_from_geom
from .road import PATHS, WIDTHS
from .street_util import facing_angle, lateral_angle

PLACEMENT = [
    Param("angle", float, 0.0, "Rotation around Z (deg): the front looks to +Y", from_osm=True, placement=True,
          range=(0, 360)),
    Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
]


def c(h: str):
    return hex_color(h)


def placement(extra=()):
    return [*extra, *PLACEMENT]


class Prop(AssetType):
    """Instanced point type for OSM nodes (and the centroid of ways/areas) carrying one of `TAGS`."""

    layer = "street_furniture"
    kind = "instanced"
    geometry = "point"
    guide_radius = 0.9
    tolerance = 0.2
    angular = 1.2
    TAGS: dict[str, set] = {}
    params = placement()

    def overpass(self):
        return [f'nwr["{k}"~"^({"|".join(sorted(v))})$"]' for k, v in self.TAGS.items()]

    def match(self, tags):
        return any(tags.get(k) in v for k, v in self.TAGS.items())

    def variant_for(self, tags: dict) -> str | None:
        """Variant name chosen from the OSM tags (None: random)."""
        return None

    def facing(self, el, osm, proj, x, y) -> tuple[float, float] | None:
        """Direction (dx, dy) the front must look to, or None for a random angle."""
        return None

    def to_guide(self, el, osm, proj):
        pt = locate(el, osm, proj)
        if pt is None:
            return []
        tags = el.get("tags", {})
        params = dict(self.osm_params(tags))
        v = self.variant_for(tags)
        if v:
            params["variant"] = v
        f = self.facing(el, osm, proj, pt.x, pt.y)
        if f:
            params["angle"] = facing_angle(*f)
        return [Shape("point", [[(round(pt.x, 2), round(pt.y, 2))]], params, f"{el['type']}/{el['id']}", self.name)]


def locate(el, osm, proj) -> Point | None:
    """Node position, polygon centroid or the middle of a line."""
    if el["type"] == "node":
        return Point(*proj.to_local(el["lat"], el["lon"]))
    g = osm.geometry(el, "polygon", proj)
    if g is None or g.is_empty:
        g = osm.geometry(el, "line", proj) if el["type"] == "way" else None
        if g is None or g.is_empty:
            return None
        return g.interpolate(0.5, normalized=True)
    return g.centroid


# ---- OSM context -------------------------------------------------------------------------------
def _index(osm, proj, key, build):
    store = osm.__dict__.setdefault("_scad_ctx", {})
    if key not in store:
        store[key] = build()
    return store[key]


def road_index(osm, proj):
    """[(LineString, highway, width, tags)] of every street / path way, plus an STRtree."""
    def build():
        items = []
        for w in osm.ways.values():
            t = w.get("tags", {})
            hw = t.get("highway")
            if hw in WIDTHS or hw in PATHS:
                pts = osm.way_points(w, proj)
                if len(pts) >= 2:
                    items.append((LineString(pts), hw, float(WIDTHS.get(hw, PATHS.get(hw, 2.0))), t))
        return items, STRtree([i[0] for i in items]) if items else None
    return _index(osm, proj, "roads", build)


def rail_index(osm, proj):
    def build():
        items = []
        for w in osm.ways.values():
            t = w.get("tags", {})
            if t.get("railway") in ("rail", "light_rail", "tram", "siding", "spur", "yard"):
                pts = osm.way_points(w, proj)
                if len(pts) >= 2:
                    items.append((LineString(pts), t.get("railway"), 3.0, t))
        return items, STRtree([i[0] for i in items]) if items else None
    return _index(osm, proj, "rails", build)


def nearest_line(index, x, y, maxd=12.0, prefer_wide=True):
    """(line, highway, width, tags, distance_along, tangent (dx,dy), side) of the closest line within
    maxd; `side` is +1 when the point lies left of the line direction. At ties the widest wins."""
    items, tree = index
    if tree is None:
        return None
    p = Point(x, y)
    best = None
    for i in tree.query(p.buffer(maxd)):
        line, hw, w, tags = items[int(i)]
        d = line.distance(p)
        if d > maxd:
            continue
        key = (round(d, 1), -w if prefer_wide else 0)
        if best is None or key < best[0]:
            best = (key, i, d)
    if best is None:
        return None
    line, hw, w, tags = items[int(best[1])]
    s = line.project(p)
    a, b = line.interpolate(max(0, s - 0.5)), line.interpolate(min(line.length, s + 0.5))
    tx, ty = b.x - a.x, b.y - a.y
    ln = math.hypot(tx, ty) or 1.0
    tx, ty = tx / ln, ty / ln
    q = line.interpolate(s)
    side = 1 if (p.x - q.x) * -ty + (p.y - q.y) * tx >= 0 else -1
    return line, hw, w, tags, s, (tx, ty), side, best[2]


def buildings(osm, proj):
    """(polygons, STRtree) of every building footprint."""
    def build():
        polys = []
        for group in (osm.ways, osm.relations):
            for el in group.values():
                if el.get("tags", {}).get("building") not in (None, "no"):
                    g = osm.geometry(el, "polygon", proj)
                    if g is not None:
                        polys += [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon"]
        return polys, STRtree(polys) if polys else None
    return _index(osm, proj, "buildings", build)


def facade(osm, proj, x, y, maxd=30.0, clear=1.6):
    """Nearest building wall to (x, y): (wall point, outward unit normal), or None. Walls shared
    with another building (party walls) are skipped."""
    polys, tree = buildings(osm, proj)
    if tree is None:
        return None
    p = Point(x, y)
    cand = [int(i) for i in tree.query(p.buffer(maxd))]
    if not cand:
        return None
    cand.sort(key=lambda i: polys[i].exterior.distance(p))
    for i in cand[:3]:
        poly = polys[i]
        pts = list(poly.exterior.coords)
        edges = []
        for a, b in zip(pts, pts[1:]):
            seg = LineString([a, b])
            if seg.length >= 2.0:
                edges.append((seg.distance(p), seg, a, b))
        edges.sort(key=lambda e: e[0])
        for dist, seg, a, b in edges:
            if dist > maxd:
                break
            q = seg.interpolate(seg.project(p))
            ex, ey = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(ex, ey)
            nx, ny = ey / ln, -ex / ln
            if poly.contains(Point(q.x + nx * 0.4, q.y + ny * 0.4)):
                nx, ny = -nx, -ny
            probe = Point(q.x + nx * clear, q.y + ny * clear)
            if any(polys[int(j)].contains(probe) for j in tree.query(probe)):
                continue
            return (q.x, q.y), (nx, ny)
    return None


def line_bearing(line_pts, i):
    """Unit direction of a polyline at vertex i (average of the two adjacent segments)."""
    def unit(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1.0
        return dx / ln, dy / ln
    parts = []
    if i > 0:
        parts.append(unit(line_pts[i - 1], line_pts[i]))
    if i < len(line_pts) - 1:
        parts.append(unit(line_pts[i], line_pts[i + 1]))
    dx, dy = sum(p[0] for p in parts), sum(p[1] for p in parts)
    ln = math.hypot(dx, dy) or 1.0
    return dx / ln, dy / ln


def node_way_dirs(osm, proj, el, keys=("highway", "railway", "power")):
    """For a node: [(way, index in way, unit direction)] of the ways through it carrying one of `keys`."""
    def build():
        idx: dict[int, list] = {}
        for w in osm.ways.values():
            if any(k in w.get("tags", {}) for k in keys):
                for k, nid in enumerate(w.get("nodes", [])):
                    idx.setdefault(nid, []).append((w, k))
        return idx
    store = _index(osm, proj, ("nodeways", keys), build)
    out = []
    for w, k in store.get(el["id"], []):
        pts = osm.way_points(w, proj)
        if len(pts) == len(w["nodes"]):
            out.append((w, k, line_bearing(pts, k), pts))
    return out
