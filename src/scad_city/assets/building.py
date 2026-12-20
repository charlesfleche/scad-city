"""Shared logic of the building asset types: classification, footprint analysis, facade tools.

Pipeline of every building (`BuildingBase.build`):
  1. clean the footprint, list its edges (outward normals, whatever the polygon winding),
  2. pick the *front* edge (see `pick_front`),
  3. `body` (plinth + walls), `facade` (windows/doors/...), `roof` hooks, overridden per type,
  4. any exception in 3 falls back to the plain extrusion.

Walls/cornices are build123d extrusions (no booleans). Small details (windows, doors, awnings,
stairs, spires...) are composed from a tiny `Builder` that emits flat-shaded convex solids
directly as triangles: ~10x faster than build123d boxes and fully controls the triangle count.
"""

from __future__ import annotations

import math
import os
import re
from collections import namedtuple

from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from ..mesh import extrude_geom
from ..palette import hex_color, shade
from .base import AssetType, Param, Part

LEVEL_HEIGHT = 3.2
DEBUG = bool(os.environ.get("SCAD_CITY_DEBUG"))  # re-raise detail errors instead of swallowing

V = namedtuple("V", "X Y Z")
Edge = namedtuple("Edge", "a b t n L idx")


def classify(tags: dict) -> str | None:
    """OSM tags -> building asset type name (None if not a building)."""
    b = tags.get("building")
    if not b or b == "no":
        return None
    text = " ".join([b, tags.get("amenity", ""), tags.get("shop", ""), tags.get("office", ""),
                     tags.get("man_made", ""), tags.get("name", "")]).lower()
    if tags.get("amenity") in ("place_of_worship", "townhall", "school", "library", "fire_station",
                               "community_centre", "college", "university", "hospital") \
            or b in ("church", "cathedral", "chapel", "civic", "public", "school", "hospital",
                     "government", "religious", "temple", "mosque", "synagogue"):
        return "building_civic"
    if b in ("industrial", "warehouse", "manufacture", "factory", "hangar") or "industr" in text:
        return "building_industrial"
    if b in ("commercial", "retail", "office", "supermarket", "kiosk", "hotel") \
            or tags.get("shop") or tags.get("office"):
        return "building_commercial"
    return "building_residential"


def parse_height(tags: dict) -> float | None:
    """`height` (meters) or `building:levels` x 3.2 m, if present."""
    h = tags.get("height")
    if h:
        m = re.match(r"\s*([\d.]+)", h)
        if m:
            return float(m.group(1))
    lv = tags.get("building:levels")
    if lv:
        m = re.match(r"\s*([\d.]+)", lv)
        if m:
            return round(float(m.group(1)) * LEVEL_HEIGHT, 1)
    return None


def footprint_polygon(params: dict) -> Polygon:
    """Footprint (centered on its centroid) stored in params['footprint'], cleaned up:
    valid, single polygon (largest part), CCW exterior."""
    rings = params["footprint"]
    poly = Polygon(rings[0], rings[1:])
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.geom_type != "Polygon":
        parts = [g for g in getattr(poly, "geoms", []) if g.geom_type == "Polygon"]
        poly = max(parts, key=lambda g: g.area) if parts else Polygon([(-3, -3), (3, -3), (3, 3), (-3, 3)])
    poly = poly.simplify(0.05)
    if poly.is_empty or poly.area < 1.0:
        poly = Polygon([(-2, -2), (2, -2), (2, 2), (-2, 2)])
    return orient(poly, 1.0)


# ---------------------------------------------------------------------------------------
# triangle soup builder (flat colors, convex solids only)
# ---------------------------------------------------------------------------------------
class Raw:
    """Duck-types a build123d shape for `mesh.tessellate`: has `.tessellate(tol, ang)`."""

    def __init__(self):
        self.v: list[V] = []
        self.t: list[tuple[int, int, int]] = []

    def tessellate(self, tolerance=0.1, angular=0.5):
        return self.v, self.t

    def poly(self, pts):
        o = len(self.v)
        self.v += [V(*p) for p in pts]
        for i in range(1, len(pts) - 1):
            self.t.append((o, o + i, o + i + 1))


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _mean(pts):
    n = len(pts)
    return tuple(sum(p[i] for p in pts) / n for i in range(3))


class Builder:
    """Collects small solids, one `Raw` per color. Local frame of facade primitives:
    origin `o` (x, y), tangent `t`, outward normal `n` (2D unit vectors), z up."""

    def __init__(self):
        self.raw: dict[tuple, Raw] = {}

    def _r(self, color) -> Raw:
        key = tuple(round(float(c), 3) for c in color)
        return self.raw.setdefault(key, Raw())

    def solid(self, pts, faces, color):
        """Convex solid; face winding is fixed so normals point away from the center."""
        c = _mean(pts)
        r = self._r(color)
        for f in faces:
            P = [pts[i] for i in f]
            n = _cross(_sub(P[1], P[0]), _sub(P[2], P[0]))
            fc = _mean(P)
            d = _sub(fc, c)
            if n[0] * d[0] + n[1] * d[1] + n[2] * d[2] < 0:
                P.reverse()
            r.poly(P)

    def box(self, o, t, n, s0, s1, r0, r1, z0, z1, color, bottom=False):
        def p(s, r, z):
            return (o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z)
        pts = [p(s0, r0, z0), p(s1, r0, z0), p(s1, r1, z0), p(s0, r1, z0),
               p(s0, r0, z1), p(s1, r0, z1), p(s1, r1, z1), p(s0, r1, z1)]
        faces = [[4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
        if bottom:
            faces.append([0, 3, 2, 1])
        self.solid(pts, faces, color)

    def quad(self, o, t, n, s0, s1, r, z0, z1, color):
        """Single-sided panel on the facade plane (normal = n)."""
        def p(s, z):
            return (o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z)
        self._r(color).poly([p(s0, z0), p(s1, z0), p(s1, z1), p(s0, z1)])

    def prism(self, o, u, v, prof, w0, w1, color):
        """Convex profile `prof` [(a, z)] in the (u, z) plane at origin o, extruded along v."""
        k = len(prof)

        def p(a, z, w):
            return (o[0] + u[0] * a + v[0] * w, o[1] + u[1] * a + v[1] * w, z)
        pts = [p(a, z, w0) for a, z in prof] + [p(a, z, w1) for a, z in prof]
        faces = [list(range(k)), list(range(k, 2 * k))]
        faces += [[i, (i + 1) % k, k + (i + 1) % k, k + i] for i in range(k)]
        self.solid(pts, faces, color)

    def pyramid(self, base, apex, color):
        faces = [[0, 1, 2, 3]] + [[i, (i + 1) % 4, 4] for i in range(4)]
        self.solid(list(base) + [apex], faces, color)

    def parts(self) -> list[Part]:
        return [Part(r, k) for k, r in self.raw.items() if r.t]


# ---------------------------------------------------------------------------------------
# footprint analysis
# ---------------------------------------------------------------------------------------
def list_edges(poly: Polygon) -> list[Edge]:
    """Edges of exterior + holes with outward unit normals (poly is CCW-oriented, so the
    right-hand side of each edge is the outside of the building)."""
    edges = []
    for ring in [poly.exterior, *poly.interiors]:
        c = list(ring.coords)[:-1]
        for i in range(len(c)):
            a, b = c[i], c[(i + 1) % len(c)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            if L < 1e-6:
                continue
            t = (dx / L, dy / L)
            edges.append(Edge(a, b, t, (t[1], -t[0]), L, len(edges)))
    return edges


def mrr_info(poly: Polygon):
    """Oriented bounding rectangle: (center, u_long, u_short, long_len, short_len, fill_ratio).
    Axes are unit 2D vectors. None if degenerate."""
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return None
    c = list(r.exterior.coords)[:4]
    e0 = (c[1][0] - c[0][0], c[1][1] - c[0][1])
    e1 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
    l0, l1 = math.hypot(*e0), math.hypot(*e1)
    if min(l0, l1) < 0.5:
        return None
    if l0 >= l1:
        lo, sh, L, S = e0, e1, l0, l1
    else:
        lo, sh, L, S = e1, e0, l1, l0
    ctr = r.centroid
    return ((ctr.x, ctr.y), (lo[0] / L, lo[1] / L), (sh[0] / S, sh[1] / S), L, S, poly.area / r.area)


def pick_front(poly: Polygon, edges: list[Edge], prefer: str = "short") -> Edge:
    """Front facade heuristic (footprint only, deterministic, same for every variant).

    Take the oriented bounding rectangle. For `prefer="short"` (Montreal plexes: narrow
    frontage, deep lot) and a rectangle that is clearly elongated (ratio >= 1.3, short side
    <= 12 m) the front is on a SHORT side, otherwise on a LONG side. Which of the two opposite
    sides is chosen by a hash of the footprint area. The front is the longest polygon edge
    roughly parallel to (and on the side of) that rectangle side; fallback: longest edge."""
    longest = max(edges, key=lambda e: e.L)
    info = mrr_info(poly)
    if info is None:
        return longest
    ctr, ul, us, L, S, _ = info
    short_front = prefer == "short" and S <= 12 and L / S >= 1.3
    axis = ul if short_front else us  # outward normal direction of the chosen sides
    sign = 1 if int(poly.area * 100) % 2 == 0 else -1
    nx, ny = axis[0] * sign, axis[1] * sign
    best, best_score = None, 0.0
    for e in edges:
        if e.n[0] * nx + e.n[1] * ny < 0.9:
            continue
        # must lie on the chosen side of the rectangle center
        mx, my = (e.a[0] + e.b[0]) / 2 - ctr[0], (e.a[1] + e.b[1]) / 2 - ctr[1]
        if mx * nx + my * ny <= 0:
            continue
        if e.L > best_score:
            best, best_score = e, e.L
    return best or longest


def edge_point(e: Edge, s: float):
    return (e.a[0] + e.t[0] * s, e.a[1] + e.t[1] * s)


def bay_centers(L: float, pitch: float, w: float, margin: float = 1.0, max_n: int = 99) -> list[float]:
    """Evenly distributed window centers along an edge of length L."""
    avail = L - 2 * margin
    if avail < w:
        return []
    n = min(max_n, max(1, int(avail / pitch)))
    return [margin + avail * (i + 0.5) / n for i in range(n)]


class Style:
    """Bag of colors / numbers chosen per (footprint, variant). Plain attribute access."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


class Ctx:
    def __init__(self, poly, h, variant, rng, edges, front, floors, st):
        self.poly, self.h, self.variant, self.rng = poly, h, variant, rng
        self.edges, self.front, self.floors, self.st = edges, front, floors, st
        self.hf = h / floors
        self.win_budget = 260  # max windows per building (keeps huge factories bounded)


def window(b, e, s, z0, w, h, st, border=0.22, sill=True, mullion=True, rng=None, depth=0.3):
    """Framed window centered at distance s along edge e, bottom at z0. Proud of the wall."""
    o = edge_point(e, s)
    t, n = e.t, e.n
    hw = w / 2 + border
    b.box(o, t, n, -hw, hw, -0.1, depth, z0 - border, z0 + h + border, st.frame)
    glass = st.glass
    if rng is not None and st.glass_alt and rng.random() < 0.12:
        glass = st.glass_alt
    b.quad(o, t, n, -w / 2, w / 2, depth + 0.02, z0, z0 + h, glass)
    if mullion and h > 1.2:
        b.quad(o, t, n, -0.06, 0.06, depth + 0.04, z0, z0 + h, st.frame)
        b.quad(o, t, n, -w / 2, w / 2, depth + 0.04, z0 + h * 0.5 - 0.06, z0 + h * 0.5 + 0.06, st.frame)
    if sill:
        b.box(o, t, n, -hw - 0.15, hw + 0.15, -0.1, depth + 0.28, z0 - border - 0.22, z0 - border, st.trim)


def door(b, e, s, w, h, st, z0=0.0, color=None, border=0.25):
    o = edge_point(e, s)
    t, n = e.t, e.n
    hw = w / 2 + border
    b.box(o, t, n, -hw, hw, -0.1, 0.35, z0, z0 + h + border, st.trim)
    b.quad(o, t, n, -w / 2, w / 2, 0.37, z0, z0 + h, color or st.door)


class BuildingBase(AssetType):
    """Extruded footprint + facade details. Subclasses set palette/ranges and override hooks."""

    kind = "footprint"
    geometry = "polygon"
    height_range = (7.0, 12.0)
    palette: list[str] = []
    min_area = 12.0
    layer = ""
    variant_count = 3
    sample_scale = 1.0
    front_prefers = "short"

    def __init__(self):
        self.params = [Param("height", float, sum(self.height_range) / 2, "Wall height in meters",
                             range=self.height_range, from_svg=True)]

    def overpass(self):
        return ['way["building"]', 'relation["building"]']

    def match(self, tags):
        return classify(tags) == self.name

    def svg_params(self, tags):
        h = parse_height(tags)
        return {"height": h} if h else {}

    def to_svg(self, el, osm, proj):
        shapes = super().to_svg(el, osm, proj)
        out = []
        for s in shapes:
            poly = Polygon(s.rings[0], s.rings[1:]).simplify(0.3)
            if poly.is_empty or poly.geom_type != "Polygon" or poly.area < self.min_area:
                continue
            s.rings = [list(poly.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in poly.interiors]
            out.append(s)
        return out

    # -- geometry ---------------------------------------------------------------
    def style(self, poly, variant, rng) -> Style:
        raise NotImplementedError

    def floor_count(self, h: float) -> int:
        return max(1, round(h / 3.3))

    def build(self, params, variant, rng):
        poly = footprint_polygon(params)
        h = max(2.5, float(params["height"]))
        try:
            return self.build_detailed(poly, h, variant, rng)
        except Exception:  # never crash the pipeline: plain extrusion
            return self.build_plain(poly, h, variant)

    def build_plain(self, poly, h, variant):
        c = hex_color(self.palette[variant % len(self.palette)]) if self.palette else (0.7, 0.6, 0.5)
        parts = [Part(s, c) for s in extrude_geom(poly, 0, h)]
        parts += [Part(s, shade(c, 0.7)) for s in extrude_geom(poly.buffer(0.2, join_style=2), h, h + 0.4)]
        return parts

    def build_detailed(self, poly, h, variant, rng):
        edges = list_edges(poly)
        front = pick_front(poly, edges, self.front_prefers)
        st = self.style(poly, variant, rng)
        ctx = Ctx(poly, h, variant, rng, edges, front, self.floor_count(h), st)
        parts: list[Part] = []
        b = Builder()
        self.body(ctx, parts, b)
        try:
            self.facade(ctx, parts, b)
        except Exception:
            if DEBUG:
                raise
            # keep the body even if the details fail
        try:
            self.roof(ctx, parts, b)
        except Exception:
            if DEBUG:
                raise
        return parts + b.parts()

    # hooks ------------------------------------------------------------------------
    def body(self, ctx, parts, b):
        """Plinth + walls."""
        st, poly, h = ctx.st, ctx.poly, ctx.h
        for s in extrude_geom(poly.buffer(0.12, join_style=2), 0, 0.7):
            parts.append(Part(s, st.plinth))
        for s in extrude_geom(poly, 0.7, h):
            parts.append(Part(s, st.wall))

    def facade(self, ctx, parts, b):
        pass

    def roof(self, ctx, parts, b):
        self.flat_roof(ctx, parts)

    def roof_units(self, ctx, b, pitch=11.0, max_n=48, light=True):
        """Grid of HVAC boxes (with a fan disc on top) on big flat roofs; skips the border."""
        from shapely.geometry import box as sbox

        poly, h, rng = ctx.poly, ctx.h, ctx.rng
        if poly.area < 220:
            return
        inner = poly.buffer(-2.5)
        if inner.is_empty:
            return
        x0, y0, x1, y1 = poly.bounds
        while (x1 - x0) / pitch * (y1 - y0) / pitch > max_n * 1.6:
            pitch *= 1.25
        body, fan = hex_color("#d2d5da"), hex_color("#4a4f5a")
        n, x = 0, x0 + pitch / 2
        while x < x1 and n < max_n:
            y = y0 + pitch / 2
            while y < y1 and n < max_n:
                sx, sy = rng.uniform(1.8, 2.8), rng.uniform(1.6, 2.4)
                if inner.contains(sbox(x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2)):
                    hh = rng.uniform(0.9, 1.4)
                    b.box((x, y), (1, 0), (0, 1), -sx / 2, sx / 2, -sy / 2, sy / 2, h + 0.1, h + 0.1 + hh, body)
                    b.box((x, y), (1, 0), (0, 1), -sx / 3, sx / 3, -sy / 3, sy / 3, h + 0.1 + hh, h + 0.2 + hh, fan)
                    n += 1
                y += pitch
            x += pitch

    def flat_roof(self, ctx, parts, cornice=0.7, overhang=0.35, parapet=0.8, cap=True):
        """Thick cornice band + parapet ring + tar roof surface."""
        st, poly, h = ctx.st, ctx.poly, ctx.h
        for s in extrude_geom(poly.buffer(overhang, join_style=2, mitre_limit=2.5), h - cornice, h):
            parts.append(Part(s, st.cornice))
        outer = poly.buffer(overhang * 0.6, join_style=2, mitre_limit=2.5)
        inner = poly.buffer(-0.35, join_style=2)
        ring = outer.difference(inner) if not inner.is_empty else outer
        for s in extrude_geom(ring, h, h + parapet):
            parts.append(Part(s, st.parapet))
        if not inner.is_empty:
            for s in extrude_geom(inner, h, h + 0.12):
                parts.append(Part(s, st.roof))
