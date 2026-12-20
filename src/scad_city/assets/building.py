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
import random
import re
from collections import namedtuple

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient

from ..mesh import extrude_geom, flat_parts
from ..trim import extrude_geom_nb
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
    if b == "silo" or tags.get("man_made") == "silo":
        return "silo"
    text = " ".join([b, tags.get("amenity", ""), tags.get("shop", ""), tags.get("office", ""),
                     tags.get("man_made", ""), tags.get("name", "")]).lower()
    if tags.get("amenity") in ("place_of_worship", "townhall", "school", "library", "fire_station",
                               "community_centre", "college", "university", "hospital") \
            or b in ("church", "cathedral", "chapel", "civic", "public", "school", "hospital",
                     "government", "religious", "temple", "mosque", "synagogue"):
        return "building_civic"
    if b in ("industrial", "warehouse", "manufacture", "factory", "hangar") or "industr" in text \
            or "nordelec" in text or "northern electric" in text:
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


LIT_COLOR = (1.0, 0.75, 0.35)
LIT_FRACTION = 0.4  # share of window panes lit at dusk / dawn
LIT_OFFSET = 0.03  # m in front of the wall (glass is at 0.02, mullions at 0.04 from `depth`)


class Builder:
    """Collects small solids, one `Raw` per color. Local frame of facade primitives:
    origin `o` (x, y), tangent `t`, outward normal `n` (2D unit vectors), z up."""

    def __init__(self):
        self.raw: dict[tuple, Raw] = {}
        self.lit = Raw()  # night-lit window panes (own mesh, see Part.lit)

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

    def box(self, o, t, n, s0, s1, r0, r1, z0, z1, color, bottom=False, skip=()):
        """Box in the (o, t, n) frame, no bottom unless asked. `skip` drops hidden faces by name:
        top, back (r0 side, usually buried in a wall), right (s1), front (r1), left (s0)."""
        def p(s, r, z):
            return (o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z)
        pts = [p(s0, r0, z0), p(s1, r0, z0), p(s1, r1, z0), p(s0, r1, z0),
               p(s0, r0, z1), p(s1, r0, z1), p(s1, r1, z1), p(s0, r1, z1)]
        faces = {"top": [4, 5, 6, 7], "back": [0, 1, 5, 4], "right": [1, 2, 6, 5], "front": [2, 3, 7, 6], "left": [3, 0, 4, 7]}
        fl = [f for k, f in faces.items() if k not in skip]
        if bottom:
            fl.append([0, 3, 2, 1])
        self.solid(pts, fl, color)

    def quad(self, o, t, n, s0, s1, r, z0, z1, color):
        """Single-sided panel on the facade plane (normal = n)."""
        def p(s, z):
            return (o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z)
        self._r(color).poly([p(s0, z0), p(s1, z0), p(s1, z1), p(s0, z1)])

    def prism(self, o, u, v, prof, w0, w1, color, back=True):
        """Convex profile `prof` [(a, z)] in the (u, z) plane at origin o, extruded along v.
        `back=False` drops the side from the last profile point to the first (e.g. the face against a wall)."""
        k = len(prof)

        def p(a, z, w):
            return (o[0] + u[0] * a + v[0] * w, o[1] + u[1] * a + v[1] * w, z)
        pts = [p(a, z, w0) for a, z in prof] + [p(a, z, w1) for a, z in prof]
        faces = [list(range(k)), list(range(k, 2 * k))]
        faces += [[i, (i + 1) % k, k + (i + 1) % k, k + i] for i in range(k if back else k - 1)]
        self.solid(pts, faces, color)

    def poly(self, pts, color, up=None):
        """Single-sided polygon; with `up` True/False the winding is fixed so the normal points up/down."""
        if up is not None:
            n = _cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0]))
            if (n[2] > 0) != up:
                pts = list(reversed(pts))
        self._r(color).poly(pts)

    def column(self, c, r0, r1, z0, z1, color, n=8, rot=0.0, bottom=False):
        """Round column / frustum (n-gon) centered on 2D point c."""
        pts = []
        for z, r in ((z0, r0), (z1, r1)):
            for i in range(n):
                a = rot + 2 * math.pi * i / n
                pts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a), z))
        faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
        if r1 > 1e-6:
            faces.append(list(range(n, 2 * n)))
        if bottom:
            faces.append(list(range(n)))
        self.solid(pts, faces, color)

    def bar(self, p0, p1, w, color, wz=None, ends=True):
        """Square-section rod between two 3D points (w across, wz vertical thickness)."""
        d = _sub(p1, p0)
        L = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
        if L < 1e-6:
            return
        d = (d[0] / L, d[1] / L, d[2] / L)
        up = (0.0, 0.0, 1.0) if abs(d[2]) < 0.95 else (1.0, 0.0, 0.0)
        u = _cross(d, up)
        ul = math.sqrt(u[0] ** 2 + u[1] ** 2 + u[2] ** 2)
        u = (u[0] / ul, u[1] / ul, u[2] / ul)
        v = _cross(u, d)
        hw, hv = w / 2, (wz if wz is not None else w) / 2
        pts = []
        for p in (p0, p1):
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                pts.append(tuple(p[k] + u[k] * hw * su + v[k] * hv * sv for k in range(3)))
        faces = [[i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)]
        if ends:
            faces += [[0, 1, 2, 3], [4, 5, 6, 7]]
        self.solid(pts, faces, color)

    def pyramid(self, base, apex, color):
        faces = [[0, 1, 2, 3]] + [[i, (i + 1) % 4, 4] for i in range(4)]
        self.solid(list(base) + [apex], faces, color)

    def parts(self) -> list[Part]:
        parts = [Part(r, k) for k, r in self.raw.items() if r.t]
        if self.lit.t:
            parts.append(Part(self.lit, LIT_COLOR, lit=True))
        return parts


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


def street_front_edge(poly: Polygon, edges: list[Edge], params: dict) -> Edge | None:
    """Edge nearest to `front_pt` (the midpoint of the street-facing edge computed by `plan`)."""
    fp = params.get("front_pt")
    if not fp or not edges:
        return None
    pt = Point(*fp)
    best = min(edges, key=lambda e: (LineString([e.a, e.b]).distance(pt), -e.L))
    return best if LineString([best.a, best.b]).distance(pt) < 1.5 else None


def street_side_edge(poly: Polygon, edges: list[Edge], params: dict, front: Edge) -> Edge | None:
    """Corner lots: the second street-facing edge (`side_pt` from `plan`), None when absent or when it
    is the front itself / nearly parallel to it."""
    sp = params.get("side_pt")
    if not sp or not edges:
        return None
    pt = Point(*sp)
    e = min(edges, key=lambda e: (LineString([e.a, e.b]).distance(pt), -e.L))
    if LineString([e.a, e.b]).distance(pt) >= 1.5 or e.idx == front.idx or e.L < 4.0:
        return None
    return e if e.n[0] * front.n[0] + e.n[1] * front.n[1] < 0.5 else None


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
        self.side = None  # secondary street edge of a corner lot (see street_side_edge)
        self.taken = []  # shapely footprints of roof props already placed (see roof_props)
        self.win_budget = 260  # max windows per building (keeps huge factories bounded)


def window(b, e, s, z0, w, h, st, border=0.22, sill=True, mullion=True, rng=None, depth=0.3, lintel=False):
    """Framed window centered at distance s along edge e, bottom at z0. Proud of the wall."""
    o = edge_point(e, s)
    t, n = e.t, e.n
    hw = w / 2 + border
    b.box(o, t, n, -hw, hw, -0.1, depth, z0 - border, z0 + h + border, st.frame,
          skip=("back", "top") if lintel else ("back",))  # back is in the wall; the lintel sits on the top
    glass = st.glass
    if rng is not None and st.glass_alt and rng.random() < 0.12:
        glass = st.glass_alt
    b.quad(o, t, n, -w / 2, w / 2, depth + 0.02, z0, z0 + h, glass)
    if random.Random(f"{o[0]:.2f},{o[1]:.2f},{z0:.2f}").random() < LIT_FRACTION:  # deterministic per pane
        p = lambda s, z: (o[0] + t[0] * s + n[0] * (depth + LIT_OFFSET), o[1] + t[1] * s + n[1] * (depth + LIT_OFFSET), z)  # noqa: E731
        b.lit.poly([p(-w / 2, z0), p(w / 2, z0), p(w / 2, z0 + h), p(-w / 2, z0 + h)])
    if mullion and h > 1.2:
        b.quad(o, t, n, -0.06, 0.06, depth + 0.04, z0, z0 + h, st.frame)
        b.quad(o, t, n, -w / 2, w / 2, depth + 0.04, z0 + h * 0.5 - 0.06, z0 + h * 0.5 + 0.06, st.frame)
    if sill:
        b.box(o, t, n, -hw - 0.15, hw + 0.15, -0.1, depth + 0.28, z0 - border - 0.22, z0 - border, st.trim, skip=("back",))
    if lintel:
        b.box(o, t, n, -hw - 0.2, hw + 0.2, -0.1, depth + 0.2, z0 + h + border, z0 + h + border + 0.24, st.trim, skip=("back",))


def door(b, e, s, w, h, st, z0=0.0, color=None, border=0.25):
    o = edge_point(e, s)
    t, n = e.t, e.n
    hw = w / 2 + border
    b.box(o, t, n, -hw, hw, -0.1, 0.35, z0, z0 + h + border, st.trim, skip=("back",))
    b.quad(o, t, n, -w / 2, w / 2, 0.37, z0, z0 + h, color or st.door)


def _pt(o, u, v):
    return lambda a, w, z: (o[0] + u[0] * a + v[0] * w, o[1] + u[1] * a + v[1] * w, z)


def iron_flight(b, o, u, v, n, run, rise, z0, width, color, tread=None, rail_sides=(1.0,), rail_h=0.95,
                baluster_every=2):
    """Open wrought-iron straight flight. Local frame: o origin (2D), u = ascent direction,
    v = side direction; the flight spans w in [0, width]. `n` steps of `run` x `rise`;
    first tread top at z0 + rise. Railings on the sides given as 0.0 / 1.0 (fractions of width)."""
    P = _pt(o, u, v)
    tread = tread or shade(color, 1.25)
    for i in range(n):
        top = z0 + (i + 1) * rise
        b.box(P(i * run, 0, 0), u, v, 0, run + 0.01, 0, width, top - 0.07, top, tread, skip=("back", "right", "front"))  # sides: stringers
    L = n * run
    # stringers: slanted plates under the treads
    for w in (0.0, width - 0.09):
        b.prism(P(0, w, 0), u, v, [(0, z0 + rise - 0.25), (L, z0 + n * rise - 0.25), (L, z0 + n * rise - 0.06),
                                   (0, z0 + rise - 0.06)], 0, 0.09, color)
    for f in rail_sides:
        w = f * (width - 0.04) + 0.02
        for i in range(0, n, baluster_every):
            top = z0 + (i + 1) * rise
            a = (i + 0.5) * run
            b.box(P(a, w, 0), u, v, -0.035, 0.035, -0.035, 0.035, top, top + rail_h - 0.06, color, skip=("top",))
        b.bar(P(0, w, z0 + rise + rail_h), P(L, w, z0 + n * rise + rail_h), 0.13, color, 0.1, ends=False)
        b.bar(P(0, w, z0 + rise + 0.3), P(L, w, z0 + n * rise + 0.3), 0.08, color, 0.06, ends=False)
        for a in (0.1, L - 0.1):
            zt = z0 + rise + a / run * rise
            b.box(P(a, w, 0), u, v, -0.07, 0.07, -0.07, 0.07, zt, zt + rail_h + 0.05, color)


def iron_spiral(b, c, o, u, v, R, n, rise, z0, a_start, a_end, color, rail_h=0.95, tread=None):
    """Helical iron stair around the axis `c=(a, w)` in frame (o,u,v): steps sweep the angle from
    a_start to a_end (degrees, measured in the (u, v) plane), climbing from z0."""
    P = _pt(o, u, v)
    tread = tread or shade(color, 1.25)
    ca, cw = c
    r_in = 0.16
    prev_top = None
    ang = [math.radians(a_start + (a_end - a_start) * i / n) for i in range(n + 1)]
    for i in range(n):
        z1 = z0 + (i + 1) * rise
        a0, a1 = ang[i], ang[i + 1]
        pts = []
        for z in (z1 - 0.07, z1):
            for a in (a0, a1):
                for r in (r_in, R):
                    pts.append(P(ca + r * math.cos(a), cw + r * math.sin(a), z))
        # order: z-low: (a0,rin),(a0,R),(a1,rin),(a1,R) ; z-high same
        faces = [[4, 5, 7, 6], [1, 3, 7, 5]]  # top + outer edge (ends touch the neighbours, the inner edge is in the pole)
        b.solid(pts, faces, tread)
        if i % 2 == 0 or i == n - 1:  # a baluster every other step
            aa = (a0 + a1) / 2
            x, y = ca + (R - 0.04) * math.cos(aa), cw + (R - 0.04) * math.sin(aa)
            b.box(P(x, y, 0), u, v, -0.035, 0.035, -0.035, 0.035, z1, z1 + rail_h - 0.05, color, skip=("top",))
        # handrail segment
        z_a, z_b = z0 + i * rise + rail_h + rise, z1 + rail_h
        b.bar(P(ca + (R - 0.04) * math.cos(a0), cw + (R - 0.04) * math.sin(a0), z_a),
              P(ca + (R - 0.04) * math.cos(a1), cw + (R - 0.04) * math.sin(a1), z_b), 0.13, color, 0.1, ends=False)
    zt = z0 + n * rise + rail_h
    b.column(P(ca, cw, 0)[:2], 0.17, 0.17, z0, zt, color, n=6)


def iron_rail(b, o, t, nrm, s0, s1, r0, r1, z, color, h=0.95, sides=("front", "left", "right"), gap=0.9):
    """Balcony railing on the rectangle s in [s0,s1], r in [r0,r1] (r = outward), standing at height z."""
    P = _pt(o, t, nrm)

    def run(pa, pb):
        L = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        k = max(1, int(L / gap))
        for i in range(k + 1):
            f = i / k
            x, y = pa[0] + (pb[0] - pa[0]) * f, pa[1] + (pb[1] - pa[1]) * f
            b.box((x, y), t, nrm, -0.03, 0.03, -0.03, 0.03, z, z + h, color, skip=("top",))
        b.bar((pa[0], pa[1], z + h), (pb[0], pb[1], z + h), 0.12, color, 0.1, ends=False)

    pf0, pf1 = P(s0, r1, 0), P(s1, r1, 0)
    if "front" in sides:
        run(pf0, pf1)
    if "left" in sides:
        run(P(s0, r0, 0), pf0)
    if "right" in sides:
        run(pf1, P(s1, r0, 0))


def brick_patches(b, e, st, rng, count, z_lo, z_hi, base, spread=0.07):
    """Random slightly different brick-colored patches on a facade (2 triangles each)."""
    if count <= 0 or e.L < 1.5:
        return
    o = edge_point(e, 0)
    for _ in range(count):
        s = rng.uniform(0.2, e.L - 0.2)
        z = rng.uniform(z_lo, z_hi)
        w, hh = rng.uniform(0.35, 1.1), rng.uniform(0.2, 0.55)
        c = shade(base, 1 + rng.uniform(-spread, spread))
        b.quad(o, e.t, e.n, s, min(e.L - 0.05, s + w), 0.012, z, z + hh, c)


def brackets(b, e, st, h, depth=0.55, pitch=1.5, color=None, z_drop=0.95, margin=0.4):
    """Cornice brackets under the roof line along edge e (wide at the wall, tapering outward)."""
    n = max(0, int((e.L - 2 * margin) / pitch))
    if n < 1:
        return
    o = edge_point(e, 0)
    pitch = (e.L - 2 * margin) / n
    for i in range(n + 1):
        s = margin + pitch * i
        b.prism(o, e.n, e.t, [(0.0, h - 0.5), (depth, h - 0.5), (0.0, h - 0.5 - z_drop)], s - 0.08, s + 0.08, color or st.trim,
                back=False)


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
                             range=self.height_range, from_osm=True),
                       Param("levels", int, 0, "Number of storeys (0 = derive from height)", from_osm=True)]
        self.params += self.extra_params()

    variant_names: list[str] = []

    def extra_params(self) -> list[Param]:
        return []

    def overpass(self):
        return ['way["building"]', 'relation["building"]']

    def match(self, tags):
        return classify(tags) == self.name

    def osm_params(self, tags):
        out = {}
        h = parse_height(tags)
        if h:
            out["height"] = h
        m = re.match(r"\s*(\d+)", tags.get("building:levels", ""))
        if m:
            out["levels"] = int(m.group(1))
        return out

    def to_guide(self, el, osm, proj):
        shapes = super().to_guide(el, osm, proj)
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

    def pick_floors(self, h: float) -> int:
        return max(1, min(60, self.levels)) if self.levels else self.floor_count(h)

    def build(self, params, variant, rng):
        poly = footprint_polygon(params)
        h = max(2.5, float(params["height"]))
        self.levels = int(params.get("levels") or 0)
        self.params_now = params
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
        front = street_front_edge(poly, edges, getattr(self, "params_now", {})) \
            or pick_front(poly, edges, self.front_prefers)
        st = self.style(poly, variant, rng)
        ctx = Ctx(poly, h, variant, rng, edges, front, self.pick_floors(h), st)
        ctx.side = street_side_edge(poly, edges, getattr(self, "params_now", {}), front)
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
    flat_roofed = False  # True: the wall top is never seen (flat_roof covers it), so it is not modeled

    def body(self, ctx, parts, b):
        """Plinth + walls."""
        st, poly, h = ctx.st, ctx.poly, ctx.h
        for s in extrude_geom_nb(poly.buffer(0.12, join_style=2), 0, 0.7):  # no bottoms: on the ground / in the plinth
            parts.append(Part(s, st.plinth))
        wall = poly.buffer(-0.07, join_style=2).buffer(0.07, join_style=3)
        wall = wall if (not wall.is_empty and wall.geom_type == "Polygon") else poly
        for s in extrude_geom_nb(wall, 0.7, h, top=not self.flat_roofed):  # the flat roof covers the wall top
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
                    ctx.taken.append(sbox(x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2))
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
        for s in extrude_geom_nb(ring, h, h + parapet, top=False):  # the coping covers its top
            parts.append(Part(s, st.parapet))
        cap = outer.buffer(0.05, join_style=2).difference(inner) if not inner.is_empty else None
        if cap is not None and not cap.is_empty:  # stone/trim coping on the parapet
            for s in extrude_geom_nb(cap, h + parapet, h + parapet + 0.1):
                parts.append(Part(s, shade(st.trim, 0.97)))
        if not inner.is_empty and poly.area > 150:  # coloured edge band just inside the parapet (breaks up big roofs)
            band = inner.difference(inner.buffer(-1.0, join_style=2))
            parts += flat_parts(band, h + 0.16, shade(st.parapet, 0.9))  # decal
        if not inner.is_empty:
            parts += flat_parts(inner, h + 0.12, st.roof)  # sides are the parapet's inner face
            if poly.area > 450:
                self.roof_bands(ctx, parts, inner)

    def roof_bands(self, ctx, parts, inner):
        """Alternating tar-paper / gravel strips along the long axis: big roofs are not plain slabs."""
        info = mrr_info(ctx.poly)
        if info is None:
            return
        (cx, cy), ul, us, L, S, _ = info
        w = max(2.6, S / 18)
        n = int(S / w)
        for k in range(0, n, 2):
            r0 = -S / 2 + k * w
            pts = [(cx + ul[0] * s + us[0] * r, cy + ul[1] * s + us[1] * r)
                   for s, r in ((-L, r0), (L, r0), (L, r0 + w), (-L, r0 + w))]
            g = inner.intersection(Polygon(pts))
            if g.is_empty:
                continue
            for part in getattr(g, "geoms", [g]):
                if part.geom_type == "Polygon" and part.area > 2.0:
                    parts += flat_parts(part, ctx.h + 0.17, shade(ctx.st.roof, 0.88))
