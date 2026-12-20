"""Boats and ducks on the water (canal, basins): not in OpenStreetMap, invented at import time (`generate`).

Both types are instanced and flagged `on_water = True`, so `plan.drop_in_water` keeps them in the water
polygons. Models are authored with the waterline at `WATER_LEVEL` (z of the water surface, see water.py): hulls
reach ~0.12 m below it (they float instead of z-fighting with the thin foam / ripple slabs, up to +0.08 m)
and everything else sits above. Front = +Y. Boats float in open water (>= 3 m from the walls, along the local
axis of the canal) or are moored parallel to a quay; ducks swim in small groups near the banks.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from ..mesh import Model
from ..palette import hex_color, shade
from ..util import make_rng
from .base import AssetType, Shape
from .ground import rings_to_polygon
from .life_util import Scaled, context, heading, oriented_box, pick_weighted, placement_params
from .water import WATER_LEVEL

C = hex_color
SKIN, GLASS, DARK = C("#e8b890"), C("#27323f"), C("#2a2b30")
WHITE, NAVY = C("#f4f4ee"), C("#1f3f7a")


class Lift:
    """A Model wrapper adding `dz` to every z: models are written with the waterline at z = 0."""

    def __init__(self, m: Model, dz: float = WATER_LEVEL):
        self.m, self.dz = m, dz

    def box(self, color, x0, x1, y0, y1, z0, z1):
        self.m.box(color, x0, x1, y0, y1, z0 + self.dz, z1 + self.dz)

    def cyl(self, color, cx, cy, r0, r1, z0, z1, n=8, **kw):
        self.m.cyl(color, cx, cy, r0, r1, z0 + self.dz, z1 + self.dz, n=n, **kw)

    def tube(self, color, p0, p1, r0, r1=None, n=6, caps=True):
        self.m.tube(color, self._p(p0), self._p(p1), r0, r1, n=n, caps=caps)

    def blob(self, color, c, rx, ry=None, rz=None, n=8, rings=4, color_top=None):
        self.m.blob(color, self._p(c), rx, ry, rz, n=n, rings=rings, color_top=color_top)

    def prism(self, color, profile, y0, y1):
        self.m.prism(color, [(x, z + self.dz) for x, z in profile], y0, y1)

    def solid(self, color, pts, faces):
        self.m.solid(color, [self._p(p) for p in pts], faces)

    def _p(self, p):
        return (p[0], p[1], p[2] + self.dz)


# plan view of a hull: (t along the length 0 stern .. 1 bow, half-width fraction at the sheer, ... at the keel)
HULL = [(0.0, 0.80, 0.48), (0.2, 0.97, 0.62), (0.5, 1.0, 0.66), (0.78, 0.84, 0.5), (0.93, 0.45, 0.22), (1.0, 0.05, 0.03)]
POINTED = [(0.0, 0.05, 0.03), (0.15, 0.55, 0.3), (0.5, 1.0, 0.6), (0.85, 0.55, 0.3), (1.0, 0.05, 0.03)]
BARGE = [(0.0, 0.96, 0.9), (0.15, 1.0, 0.94), (0.75, 1.0, 0.94), (0.92, 0.7, 0.55), (1.0, 0.25, 0.2)]


def hull(m, color, L, W, z0, z1, zb=-0.12, zt=0.4, stations=HULL, grow=0.0):
    """Lofted hull from stern to bow, keel at `zb`, sheer at `zt`; only the band z0..z1 is emitted
    (stripes and two-tone hulls), widened by `grow` m. Convex, so one `solid`."""
    ring = []
    for t, ws, wk in stations:
        row = []
        for z in (z0, z1):
            f = (z - zb) / (zt - zb)
            row.append((W / 2 * (wk + (ws - wk) * f) + grow, z))
        ring.append((-L / 2 + t * L, row))
    pts, k = [], len(ring)
    for y, ((wa, za), (wb, zb2)) in ring:
        pts += [(-wa, y, za), (wa, y, za), (wb, y, zb2), (-wb, y, zb2)]
    faces = [[3, 2, 1, 0], [4 * (k - 1) + i for i in range(4)]]
    for s in range(k - 1):
        a, b = 4 * s, 4 * s + 4
        faces += [[a + i, a + (i + 1) % 4, b + (i + 1) % 4, b + i] for i in range(4)]
    m.solid(color, pts, faces)


def paddler(m, jacket, y, z, helmet=None, paddle_y=None):
    """Seated person from the waist up, double paddle across (kayak) when paddle_y is not None."""
    m.cyl(jacket, 0, y, 0.2, 0.17, z, z + 0.5, n=6)
    m.blob(SKIN, (0, y + 0.02, z + 0.68), 0.12, 0.12, 0.13, n=7, rings=3)
    if helmet:
        m.blob(helmet, (0, y + 0.02, z + 0.74), 0.135, 0.135, 0.09, n=7, rings=3)
    for sx in (-1, 1):
        m.tube(jacket, (sx * 0.2, y, z + 0.4), (sx * 0.42, y + 0.28, z + 0.12), 0.055, n=4)
    if paddle_y is not None:
        m.tube(C("#b5835a"), (-1.1, paddle_y, z + 0.18), (1.1, paddle_y + 0.2, z + 0.02), 0.03, n=4)
        for sx in (-1, 1):
            m.box(C("#f2f2ec"), sx * 1.1 - 0.12 if sx < 0 else sx * 0.98, sx * 1.22 if sx > 0 else -0.98, paddle_y - 0.04, paddle_y + 0.3, z - 0.02, z + 0.2)


def build_kayak(color):
    m = Lift(Model())
    body = C(color)
    hull(m, body, 3.6, 0.7, -0.1, 0.17, zb=-0.1, zt=0.17, stations=POINTED)
    hull(m, shade(body, 0.75), 3.6, 0.7, 0.16, 0.2, zb=-0.1, zt=0.17, stations=POINTED, grow=-0.05)
    m.box(DARK, -0.2, 0.2, -0.45, 0.35, 0.17, 0.22)  # cockpit rim
    paddler(m, C("#2f6fb8") if color != "#d33a2e" else C("#f0a020"), -0.05, 0.22, helmet=C("#f4f1e6"), paddle_y=0.0)
    return m.m.parts()


def build_canoe():
    m = Lift(Model())
    body = C("#2f8f6a")
    hull(m, body, 4.7, 1.0, -0.1, 0.34, zb=-0.1, zt=0.34, stations=POINTED)
    hull(m, C("#d8b878"), 4.7, 1.0, 0.33, 0.37, zb=-0.1, zt=0.34, stations=POINTED, grow=-0.05)  # wooden gunwale
    m.box(C("#8a6a3e"), -0.4, 0.4, -1.5, -1.0, 0.3, 0.4)  # thwart seats
    m.box(C("#8a6a3e"), -0.4, 0.4, 0.8, 1.2, 0.3, 0.4)
    paddler(m, C("#d9433a"), -1.2, 0.4, helmet=C("#e8c14a"))
    m.tube(C("#b5835a"), (0.3, -0.95, 0.9), (0.55, -1.3, -0.1), 0.03, n=4)
    m.box(C("#b5835a"), 0.5, 0.62, -1.45, -1.15, -0.15, 0.05)
    return m.m.parts()


def build_pedal_boat():
    m = Lift(Model())
    for sx in (-1, 1):  # two pontoon floats
        m.tube(WHITE, (sx * 0.5, -1.05, 0.05), (sx * 0.5, 0.95, 0.05), 0.24, n=8)
        m.cyl(WHITE, sx * 0.5, 1.1, 0.2, 0.0, 0.05, 0.05, n=8)
    hull(m, C("#f2c230"), 2.4, 1.5, 0.18, 0.4, zb=-0.1, zt=0.4, stations=BARGE)  # yellow deck tub
    m.box(C("#2a6fb8"), -0.4, 0.4, -0.7, -0.05, 0.4, 0.68)  # seat bench
    m.box(C("#2a6fb8"), -0.4, 0.4, -0.78, -0.62, 0.4, 1.0)
    for sx in (-1, 1):  # canopy posts + striped roof
        m.box(C("#8c8f96"), sx * 0.6 - 0.03, sx * 0.6 + 0.03, -0.85, -0.79, 0.4, 1.7)
        m.box(C("#8c8f96"), sx * 0.6 - 0.03, sx * 0.6 + 0.03, 0.05, 0.11, 0.4, 1.7)
    for i, col in enumerate(("#e0382e", "#f6f3ea", "#e0382e", "#f6f3ea")):
        m.box(C(col), -0.75 + i * 0.375, -0.75 + (i + 1) * 0.375, -0.95, 0.2, 1.7, 1.78)
    # swan figurehead at the bow
    m.blob(WHITE, (0, 0.78, 0.62), 0.28, 0.4, 0.26, n=8, rings=3)
    m.tube(WHITE, (0, 0.95, 0.7), (0, 1.15, 1.1), 0.09, 0.07, n=6)
    m.blob(WHITE, (0, 1.17, 1.16), 0.1, 0.12, 0.1, n=6, rings=3)
    m.box(C("#f08a24"), -0.03, 0.03, 1.27, 1.42, 1.1, 1.15)
    return m.m.parts()


def build_motorboat():
    m = Lift(Model())
    L, W = 5.2, 2.0
    hull(m, NAVY, L, W, -0.14, 0.08, zb=-0.14, zt=0.75)
    hull(m, WHITE, L, W, 0.08, 0.75, zb=-0.14, zt=0.75)
    hull(m, C("#d3342c"), L, W, 0.4, 0.5, zb=-0.14, zt=0.75, grow=0.012)  # red stripe
    hull(m, C("#e9e6dc"), L - 0.8, W - 0.5, 0.74, 0.8, zb=-0.14, zt=0.75, stations=BARGE, grow=0.0)  # deck
    m.box(C("#2a6fb8"), -0.6, 0.6, -1.7, -0.9, 0.78, 1.1)  # rear bench
    m.box(C("#2a6fb8"), -0.5, 0.5, 0.0, 0.5, 0.78, 1.0)  # helm seat
    m.box(WHITE, -0.55, 0.55, 0.55, 0.85, 0.78, 1.15)  # console
    m.prism(C("#9cc9dd"), [(-0.55, 1.15), (0.55, 1.15), (0.5, 1.65), (-0.5, 1.65)], 0.8, 0.88)  # windshield
    m.box(C("#8c8f96"), -0.55, 0.55, 0.77, 0.83, 1.15, 1.6)
    # outboard motor on the transom
    m.box(C("#2b2f36"), -0.2, 0.2, -L / 2 - 0.4, -L / 2 + 0.05, 0.1, 0.95)
    m.box(C("#2b2f36"), -0.12, 0.12, -L / 2 - 0.35, -L / 2 - 0.15, -0.35, 0.1)
    return m.m.parts()


def build_cruiser():
    m = Lift(Model())
    L, W = 9.6, 3.2
    hull(m, NAVY, L, W, -0.16, 0.12, zb=-0.16, zt=1.0)
    hull(m, WHITE, L, W, 0.12, 1.0, zb=-0.16, zt=1.0)
    hull(m, C("#2f78d0"), L, W, 0.45, 0.68, zb=-0.16, zt=1.0, grow=0.015)  # blue stripe
    hull(m, C("#e9e6dc"), L - 1.0, W - 0.5, 0.99, 1.04, zb=-0.16, zt=1.0, stations=BARGE)  # deck
    # cabin: white block with a dark glass band, roof, flybridge
    cab = (-1.35, 1.35, -2.4, 1.6)
    m.box(WHITE, cab[0], cab[1], cab[2], cab[3], 1.0, 2.1)
    for sx in (-1, 1):
        m.box(GLASS, min(sx * 1.34, sx * 1.38), max(sx * 1.34, sx * 1.38), -2.0, 1.1, 1.35, 1.85)
    m.box(GLASS, -1.1, 1.1, 1.58, 1.64, 1.35, 1.85)
    m.box(C("#2f78d0"), -1.5, 1.5, -2.6, 1.8, 2.1, 2.22)  # roof
    m.box(WHITE, -0.8, 0.8, -1.4, -0.2, 2.22, 2.9)  # flybridge
    m.box(GLASS, -0.7, 0.7, -0.22, -0.18, 2.4, 2.8)
    m.tube(C("#8c8f96"), (0, -0.9, 2.9), (0, -0.9, 3.7), 0.04, n=4)  # mast with a pennant
    m.box(C("#d3342c"), 0.0, 0.01, -0.9, -0.5, 3.4, 3.65)
    for sx in (-1, 1):  # bow rail
        m.tube(C("#c9ccd2"), (sx * 0.9, 2.2, 1.04), (sx * 0.9, 2.2, 1.5), 0.03, n=4)
        m.tube(C("#c9ccd2"), (sx * 0.9, 2.2, 1.5), (0, 3.9, 1.5), 0.03, n=4)
    m.box(C("#8a6a3e"), -1.0, 1.0, -4.0, -2.5, 1.04, 1.12)  # aft deck planks
    return m.m.parts()


def build_tour_boat():
    m = Lift(Model())
    L, W = 13.5, 4.0
    hull(m, NAVY, L, W, -0.18, 0.15, zb=-0.18, zt=1.0, stations=BARGE)
    hull(m, WHITE, L, W, 0.15, 1.0, zb=-0.18, zt=1.0, stations=BARGE)
    hull(m, C("#2f78d0"), L, W, 0.55, 0.85, zb=-0.18, zt=1.0, stations=BARGE, grow=0.015)
    m.box(WHITE, -1.7, 1.7, -5.8, 4.2, 1.0, 2.5)  # saloon
    for sx in (-1, 1):
        m.box(GLASS, 1.7 if sx > 0 else -1.74, 1.74 if sx > 0 else -1.7, -5.3, 3.7, 1.4, 2.2)
    m.box(GLASS, -1.4, 1.4, 4.18, 4.24, 1.4, 2.2)
    m.box(C("#f3f0e6"), -1.8, 1.8, -5.9, 4.3, 2.5, 2.6)  # upper deck floor
    for sx in (-1, 1):  # rail around the upper deck
        m.box(C("#c9ccd2"), sx * 1.75 - 0.03, sx * 1.75 + 0.03, -5.8, 4.2, 3.0, 3.1)
        for y in (-5.8, -2.8, 0.2, 3.2, 4.2):
            m.box(C("#c9ccd2"), sx * 1.75 - 0.03, sx * 1.75 + 0.03, y - 0.03, y + 0.03, 2.6, 3.0)
    m.box(WHITE, -1.2, 1.2, 1.2, 3.2, 2.6, 3.7)  # wheelhouse
    m.box(GLASS, -1.15, 1.15, 3.18, 3.24, 2.9, 3.5)
    m.box(C("#2f78d0"), -1.35, 1.35, 1.0, 3.4, 3.7, 3.82)
    m.box(C("#2f78d0"), -1.0, 1.0, -5.0, -2.6, 2.6, 4.3)  # shade canopy poles / awning
    m.box(C("#f6f3ea"), -1.7, 1.7, -5.8, -1.0, 4.3, 4.38)
    for sx in (-1, 1):
        for y in (-5.7, -1.1):
            m.box(C("#8c8f96"), sx * 1.6 - 0.04, sx * 1.6 + 0.04, y - 0.04, y + 0.04, 2.6, 4.3)
    m.cyl(C("#d3342c"), 0, -0.4, 0.3, 0.26, 2.6, 3.9, n=6)  # funnel
    m.cyl(DARK, 0, -0.4, 0.27, 0.27, 3.9, 4.05, n=6)
    return m.m.parts()


BOATS = {
    # name: (builder, length, width)
    "kayak_red": (lambda: build_kayak("#d33a2e"), 3.6, 0.7),
    "kayak_yellow": (lambda: build_kayak("#f2c230"), 3.6, 0.7),
    "canoe": (build_canoe, 4.7, 1.0),
    "pedal_boat": (build_pedal_boat, 2.6, 1.7),
    "small_motorboat": (build_motorboat, 5.6, 2.0),
    "pleasure_cruiser": (build_cruiser, 9.6, 3.2),
    "tour_boat": (build_tour_boat, 13.5, 4.0),
}
FREE_MIX = [("kayak_red", 3), ("kayak_yellow", 3), ("canoe", 3), ("pedal_boat", 1.5), ("small_motorboat", 3),
            ("pleasure_cruiser", 2), ("tour_boat", 0.6)]
MOORED_MIX = [("small_motorboat", 3), ("pleasure_cruiser", 3.5), ("canoe", 1.5), ("kayak_red", 0.7),
              ("kayak_yellow", 0.7), ("pedal_boat", 0.7), ("tour_boat", 0.8)]
WALL_CLEAR = 3.0  # free boats stay this far from the quay walls
AREA_PER_BOAT = 3000.0  # m2 of water per boat (a third of them moored)
MIN_WATER = 400.0


def tangent(poly: Polygon, x: float, y: float):
    """(point on the outline, unit tangent) of the water edge nearest to (x, y)."""
    p = Point(x, y)
    ring = min([poly.exterior, *poly.interiors], key=lambda r: r.distance(p))
    d, n = ring.project(p), ring.length
    a, b = ring.interpolate((d - 3.0) % n), ring.interpolate((d + 3.0) % n)
    tx, ty = b.x - a.x, b.y - a.y
    ln = math.hypot(tx, ty) or 1.0
    q = ring.interpolate(d)
    return (q.x, q.y), (tx / ln, ty / ln)


def inward_point(poly: Polygon, rng, d_lo: float, d_hi: float):
    """A random point d_lo..d_hi m inside the water edge: (x, y, tx, ty) with the edge tangent, or None."""
    rings = [poly.exterior, *poly.interiors]
    t = rng.uniform(0, sum(r.length for r in rings))
    for r in rings:
        if t <= r.length:
            break
        t -= r.length
    (px, py), (tx, ty) = tangent(poly, *r.interpolate(t).coords[0])
    d = rng.uniform(d_lo, d_hi)
    for sgn in (1, -1):
        x, y = px - ty * sgn * d, py + tx * sgn * d
        if poly.contains(Point(x, y)):
            return x, y, tx, ty
    return None


def focus_box(by_asset: dict):
    """Bounding box (+60 m) of the roads and buildings: the area that is actually imported."""
    xs, ys = [], []
    for name, shapes in by_asset.items():
        if name == "road" or name.startswith("building_"):
            for sh in shapes:
                for r in sh.rings:
                    xs += [p[0] for p in r]
                    ys += [p[1] for p in r]
    if not xs:
        return None
    return box(min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60)


def water_polygons(by_asset: dict) -> list[Polygon]:
    shapes = [rings_to_polygon(s.rings) for s in by_asset.get("water", []) if s.kind == "polygon"]
    if not shapes:
        return []
    u = unary_union(shapes).buffer(0)
    focus = focus_box(by_asset)
    if focus is not None:  # rivers / lakes run far past the imported area: only fill what the streets and buildings frame
        u = u.intersection(focus)
    polys = [u] if isinstance(u, Polygon) else [g for g in getattr(u, "geoms", []) if isinstance(g, Polygon)]
    return sorted((p for p in polys if p.area >= MIN_WATER), key=lambda p: (round(p.bounds[0]), round(p.bounds[1])))


def crossings(by_asset: dict, water):
    """Bridges over the water (roads, rails): boats and ducks keep away from their decks and piers."""
    zone = water.buffer(6)
    lines = []
    for name in ("road", "railway"):
        for r in by_asset.get(name, []):
            if r.kind == "polyline" and len(r.rings[0]) > 1:
                ln = LineString(r.rings[0])
                if ln.intersects(zone):
                    lines.append(ln.buffer(float(r.params.get("width", 7)) / 2 + 3.5))
    return unary_union(lines) if lines else Polygon()


class Boat(AssetType):
    name = "boat"
    layer = "boats"
    kind = "instanced"
    geometry = "point"
    on_water = True
    guide_color = "#3f8fd0"
    guide_radius = 1.5
    tolerance = 0.3
    angular = 1.4
    variant_names = list(BOATS)
    variant_count = len(BOATS)
    params = placement_params()

    def build(self, params, variant, rng):
        return BOATS[self.variant_names[variant % len(self.variant_names)]][0]()

    def generate(self, shapes_by_asset, seed):
        ctx = context(shapes_by_asset, seed)
        polys = water_polygons(shapes_by_asset)
        if not polys:
            return []
        bridges = crossings(shapes_by_asset, unary_union(polys))
        out: list[Shape] = []
        for pi, poly in enumerate(polys):
            c = poly.representative_point()
            key = f"{int(c.x)}/{int(c.y)}"
            rng = make_rng(seed, "boat", key)
            n = min(60, int(poly.area / AREA_PER_BOAT + rng.random()))
            n_moored = round(n / 3)
            open_water = poly.buffer(-WALL_CLEAR)
            placed = 0

            def put(x, y, ang, variant, sid, margin, region):
                nonlocal placed
                _, length, width = BOATS[variant]
                box = oriented_box(x, y, ang, width, length, margin)
                if not region.contains(box) or box.intersects(bridges) or not ctx.free(box):
                    return False
                ctx.claim(box)
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang, 1), "variant": variant},
                                 sid, self.name))
                placed += 1
                return True

            # moored: parallel to the quay, a hand's width off the wall
            rings = [poly.exterior, *poly.interiors]
            total = sum(r.length for r in rings)
            for k in range(n_moored * 12):
                if placed >= n_moored:
                    break
                v = pick_weighted(rng, MOORED_MIX)
                _, length, width = BOATS[v]
                t = rng.uniform(0, total)
                for r in rings:
                    if t <= r.length:
                        break
                    t -= r.length
                p, (tx, ty) = tangent(poly, *r.interpolate(t).coords[0])
                inward = None
                for sgn in (1, -1):
                    nx, ny = -ty * sgn, tx * sgn
                    if poly.contains(Point(p[0] + nx * 2.0, p[1] + ny * 2.0)):
                        inward = (nx, ny)
                        break
                if inward is None:
                    continue
                off = width / 2 + 0.45
                x, y = p[0] + inward[0] * off, p[1] + inward[1] * off
                hx, hy = (tx, ty) if rng.random() < 0.5 else (-tx, -ty)
                put(x, y, heading(hx, hy), v, f"gen/boat/{key}/moor/{k}", 0.6, poly.buffer(-0.1))
            # afloat: in open water, along the local axis of the canal
            if open_water.is_empty:
                continue
            minx, miny, maxx, maxy = open_water.bounds
            tries = 0
            while placed < n and tries < 300 * n + 300:
                tries += 1
                x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
                if not open_water.contains(Point(x, y)):
                    continue
                _, (tx, ty) = tangent(poly, x, y)
                if rng.random() < 0.5:
                    tx, ty = -tx, -ty
                ang = heading(tx, ty) + rng.uniform(-10, 10)
                put(x, y, ang, pick_weighted(rng, FREE_MIX), f"gen/boat/{key}/free/{tries}", 1.5, open_water)
        return out


# ---- ducks -------------------------------------------------------------------------------------------
DUCK_SCALE = 2.2
ORANGE, BEAK = C("#f08a24"), C("#e9b02a")


def build_duck(name: str):
    m = Lift(Model())
    k = DUCK_SCALE * (0.55 if name == "duckling" else 1.0)
    s = Scaled(m, k)
    white = name == "white_duck"
    drake = name in ("mallard_drake", "mallard_dabbling")
    body = WHITE if white else (C("#a9a99f") if drake else C("#a47a4d"))
    breast = WHITE if white else (C("#7b4a2c") if drake else C("#8a6339"))
    head = WHITE if white else (C("#1f7a4d") if drake else C("#6f4e30"))
    beak = BEAK if drake else ORANGE
    if name == "duckling":
        body = breast = head = C("#f2d34a")
        beak = ORANGE
    dab = name == "mallard_dabbling"
    tilt = 0.12 if dab else 0.0
    s.blob(body, (0, -0.05, 0.05 + tilt), 0.1, 0.19, 0.085, n=8, rings=3)
    s.blob(breast, (0, 0.1, 0.07), 0.09, 0.1, 0.08, n=8, rings=3)
    tail = C("#26262a") if drake else body
    s.blob(tail, (0, -0.22, 0.09 + tilt * 1.5), 0.05, 0.07, 0.04, n=6, rings=2)
    if dab:  # head down in the water, tail up
        s.tube(breast, (0, 0.14, 0.1), (0, 0.22, -0.06), 0.035, n=5)
        s.blob(head, (0, 0.23, -0.07), 0.05, 0.06, 0.05, n=6, rings=3)
        s.box(beak, -0.025, 0.025, 0.27, 0.34, -0.1, -0.07)
        return m.m.parts()
    s.tube(head if drake else breast, (0, 0.15, 0.1), (0, 0.19, 0.21), 0.035, n=5)
    if drake:
        s.tube(WHITE, (0, 0.15, 0.1), (0, 0.16, 0.13), 0.04, n=5)  # white neck ring
    s.blob(head, (0, 0.2, 0.245), 0.055, 0.06, 0.055, n=6, rings=3)
    s.box(beak, -0.03, 0.03, 0.24, 0.32, 0.215, 0.24)
    if name in ("mallard_drake", "mallard_hen"):
        s.box(C("#3b5fa8"), -0.101, 0.101, -0.05, 0.03, 0.08, 0.1)  # speculum
    return m.m.parts()


DUCKS = ["mallard_drake", "mallard_hen", "mallard_dabbling", "white_duck", "duckling"]


class Duck(AssetType):
    name = "duck"
    layer = "critters"
    kind = "instanced"
    geometry = "point"
    on_water = True
    guide_color = "#3a8f5a"
    guide_radius = 0.5
    tolerance = 0.2
    angular = 1.2
    variant_names = DUCKS
    variant_count = len(DUCKS)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_duck(self.variant_names[variant % len(self.variant_names)])

    def generate(self, shapes_by_asset, seed):
        """Groups of 2-5 near the banks (2-7 m off the wall); a white domestic duck now and then."""
        ctx = context(shapes_by_asset, seed)
        polys = water_polygons(shapes_by_asset)
        if not polys:
            return []
        bridges = crossings(shapes_by_asset, unary_union(polys))
        out: list[Shape] = []
        for poly in polys:
            c = poly.representative_point()
            key = f"{int(c.x)}/{int(c.y)}"
            rng = make_rng(seed, "duck", key)
            groups = min(40, int(poly.area / 6000 + rng.random() * 1.5))
            tries, made = 0, 0
            while made < groups and tries < 60 * groups + 60:
                tries += 1
                pt = inward_point(poly, rng, 2.0, 7.0)
                if pt is None:
                    continue
                gx, gy, tx, ty = pt
                if bridges.contains(Point(gx, gy)):
                    continue
                base = heading(tx, ty) + (180 if rng.random() < 0.5 else 0)
                n = rng.randint(2, 5)
                kinds = ["mallard_drake", "mallard_hen"] * 2 + ["white_duck"] * (1 if rng.random() < 0.2 else 0)
                spots = []
                for i in range(n):
                    for _ in range(8):
                        x, y = gx + rng.uniform(-1.3, 1.3), gy + rng.uniform(-1.3, 1.3)
                        if poly.buffer(-1.0).contains(Point(x, y)) and not ctx.near((x, y), spots, 0.8):
                            spots.append((x, y))
                            break
                if len(spots) < 2 or not all(ctx.free(oriented_box(x, y, 0, 0.6, 0.8)) for x, y in spots):
                    continue
                made += 1
                for i, (x, y) in enumerate(spots):
                    box = oriented_box(x, y, 0, 0.5, 0.7)
                    ctx.claim(box)
                    if i == 0 and rng.random() < 0.3:
                        var = "mallard_dabbling"
                    elif i == len(spots) - 1 and len(spots) > 2 and rng.random() < 0.35:
                        var = "duckling"
                    else:
                        var = rng.choice(kinds)
                    out.append(Shape("point", [[(round(x, 2), round(y, 2))]],
                                     {"angle": round(base + rng.uniform(-35, 35), 1), "variant": var},
                                     f"gen/duck/{key}/{made}/{i}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Boat())
