"""People, squirrels and cats: not in OpenStreetMap, invented at import time (`generate`).

Chunky chibi proportions (big heads, ~1.7 m people); squirrels and cats are exaggerated in size so they read
in the diorama. All face +Y with their feet / paws on z = 0. Variants carry clothing / fur colors because
instanced libraries share their parameters.
"""

from __future__ import annotations

import math

import shapely
from shapely.geometry import LineString, Point

from ..mesh import Model
from ..trim import blob_up
from ..palette import hex_color, shade
from ..util import make_rng
from .base import AssetType, Shape
from .life_util import Scaled, context, heading, oriented_box, pick_weighted, placement_params
from .street_util import along

C = hex_color
SKINS = ["#f2cba7", "#dca57a", "#a9714a", "#6e4630"]
EYE = C("#25252b")

# variant -> (kind, jacket, trousers, hair, skin index)
PEOPLE = {
    "walker_red_coat": ("walker", "#c8433b", "#33384a", "#4a3426", 0),
    "walker_teal_coat": ("walker", "#2f9aa0", "#2b2d33", "#1f1a17", 1),
    "walker_mustard": ("walker", "#e0a92e", "#46506a", "#7a4a2a", 2),
    "walker_grey_parka": ("walker", "#8a8f98", "#23262b", "#2a2420", 3),
    "jogger_orange": ("jogger", "#f07a24", "#23262b", "#3b2a20", 1),
    "kid_yellow": ("kid", "#f4d03f", "#3b6fb0", "#6b4426", 0),
    "kid_blue": ("kid", "#3f7fd8", "#2b2d33", "#1f1a17", 2),
    "elder_with_cane": ("elder", "#b9a98a", "#5a5360", "#d9d9d6", 0),
    "cyclist": ("cyclist", "#2f8f5a", "#23262b", "#3a2a1e", 1),
    "dog_walker": ("dogwalker", "#7f4aa8", "#33384a", "#2a2420", 0),
    "sitting_blue": ("sitting", "#3f6fb0", "#33384a", "#4a3426", 1),
    "sitting_orange": ("sitting", "#e07a2e", "#46506a", "#1f1a17", 2),
}
PEDESTRIAN_MIX = [("walker_red_coat", 10), ("walker_teal_coat", 10), ("walker_mustard", 8), ("walker_grey_parka", 12),
                  ("jogger_orange", 5), ("kid_yellow", 4), ("kid_blue", 4), ("elder_with_cane", 7),
                  ("dog_walker", 8)]


def _eye(m, x0, x1, y, z0, z1):
    """Eye: one front-facing (+Y) quad (a box would cost 10 triangles for a 3 cm feature)."""
    getattr(m, "m", m).raw(EYE).poly([(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)])


def _head(m, kind, hair, skin, y=0.0, z=1.5, r=0.22, lean=0.0):
    blob_up(m, skin, (0, y + lean, z), r, r, r * 1.05, n=8, rings=4)
    blob_up(m, hair, (0, y + lean - 0.03, z + 0.05), r * 1.08, r * 1.08, r * 0.95, n=8, rings=3, color_top=hair)
    _eye(m, -0.1, -0.05, y + lean + r + 0.02, z + 0.0, z + 0.06)
    _eye(m, 0.05, 0.1, y + lean + r + 0.02, z + 0.0, z + 0.06)


def _dog(m, ox, oy, coat):
    dark = shade(coat, 0.6)
    m.blob(coat, (ox, oy, 0.33), 0.14, 0.3, 0.16, n=6, rings=3)
    m.blob(coat, (ox, oy + 0.3, 0.47), 0.11, 0.12, 0.12, n=6, rings=3)
    m.box(dark, ox - 0.05, ox + 0.05, oy + 0.37, oy + 0.46, 0.4, 0.46)
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.box(dark, ox + sx * 0.08 - 0.03, ox + sx * 0.08 + 0.03, oy + sy * 0.2 - 0.03, oy + sy * 0.2 + 0.03, 0.0, 0.25)
    m.tube(coat, (ox, oy - 0.28, 0.4), (ox, oy - 0.42, 0.55), 0.04, n=4)


def build_person(variant: str) -> list:
    kind, jacket, trousers, hair, si = PEOPLE[variant]
    jc, tc, hc, sk = C(jacket), C(trousers), C(hair), C(SKINS[si])
    shoe = C("#2a2420")
    m = Model()
    if kind == "kid":
        s = Scaled(m, 0.62)
        _kid(s, jc, tc, hc, sk, shoe)
        return m.parts()
    if kind == "sitting":
        # hips at seat height (0.45), thighs forward, feet down; seat back at y ~ -0.1
        m.box(tc, -0.2, 0.2, -0.22, 0.12, 0.43, 0.6)
        for sx in (-1, 1):
            m.tube(tc, (sx * 0.1, -0.05, 0.52), (sx * 0.1, 0.4, 0.52), 0.085, n=5)
            m.tube(tc, (sx * 0.1, 0.4, 0.5), (sx * 0.1, 0.45, 0.07), 0.07, n=5)
            m.box(shoe, sx * 0.1 - 0.07, sx * 0.1 + 0.07, 0.38, 0.6, 0.0, 0.08)
        m.cyl(jc, 0, -0.08, 0.24, 0.21, 0.55, 1.2, n=6)
        for sx in (-1, 1):
            m.tube(jc, (sx * 0.27, -0.08, 1.12), (sx * 0.22, 0.3, 0.72), 0.06, n=4)
            m.blob(sk, (sx * 0.22, 0.32, 0.7), 0.055, n=5, rings=2)
        _head(m, kind, hc, sk, y=-0.05, z=1.45)
        return m.parts()
    # standing / walking / jogging
    stride = {"walker": 0.13, "dogwalker": 0.12, "elder": 0.07, "jogger": 0.24, "cyclist": 0.0}[kind]
    lean = {"jogger": 0.12, "elder": 0.14}.get(kind, 0.0)
    if kind == "cyclist":
        return _cyclist(m, jc, tc, hc, sk, shoe)
    hip_z = 0.8 if kind != "elder" else 0.74
    for sx in (-1, 1):
        f = stride * sx
        m.tube(tc, (sx * 0.1, 0, hip_z), (sx * 0.1, f, 0.08), 0.085, 0.07, n=5, caps=False)
        m.box(shoe, sx * 0.1 - 0.075, sx * 0.1 + 0.075, f - 0.1, f + 0.17, 0.0, 0.1)
    top = 1.3 if kind != "elder" else 1.22
    m.tube(jc, (0, 0, hip_z - 0.02), (0, lean, top), 0.22, 0.19, n=6)
    for sx in (-1, 1):
        sw = -stride * sx * (1.6 if kind == "jogger" else 1.0)
        if kind == "jogger":
            m.tube(jc, (sx * 0.26, lean, top - 0.08), (sx * 0.3, lean + 0.2 + sw * 0.5, top - 0.35), 0.055, n=4, caps=False)
            m.blob(sk, (sx * 0.3, lean + 0.24 + sw * 0.5, top - 0.38), 0.055, n=5, rings=2)
        else:
            m.tube(jc, (sx * 0.26, lean, top - 0.08), (sx * 0.28, lean + sw, top - 0.55), 0.06, n=4, caps=False)
            m.blob(sk, (sx * 0.28, lean + sw, top - 0.58), 0.055, n=5, rings=2)
    _head(m, kind, hc, sk, z=top + 0.2, lean=lean)
    if kind == "jogger":
        m.box(C("#f4f1e6"), -0.2, 0.2, lean + 0.0, lean + 0.23, top + 0.28, top + 0.34)  # headband
    if kind == "elder":
        m.tube(C("#7a5230"), (0.3, lean + 0.12, top - 0.55), (0.3, lean + 0.2, 0.0), 0.025, n=4)  # cane
        m.box(C("#c9c3b0"), -0.25, 0.25, lean - 0.02, lean + 0.2, top - 0.1, top + 0.0)  # scarf
    if kind == "dogwalker":
        _dog(m, 0.85, 0.7, C("#b98a52"))
        m.tube(C("#d3202e"), (-0.28, 0.12, 0.85), (0.8, 0.45, 0.5), 0.012, n=3)
    return m.parts()


def _kid(s, jc, tc, hc, sk, shoe):
    for sx in (-1, 1):
        s.tube(tc, (sx * 0.1, 0, 0.8), (sx * 0.1, 0.1 * sx, 0.08), 0.1, 0.08, n=5, caps=False)
        s.box(shoe, sx * 0.1 - 0.08, sx * 0.1 + 0.08, 0.1 * sx - 0.1, 0.1 * sx + 0.18, 0.0, 0.1)
    s.tube(jc, (0, 0, 0.78), (0, 0, 1.28), 0.26, 0.22, n=6)
    for sx in (-1, 1):
        s.tube(jc, (sx * 0.29, 0, 1.2), (sx * 0.4, 0.2 * sx, 0.95), 0.07, n=4, caps=False)
        s.blob(sk, (sx * 0.4, 0.2 * sx, 0.92), 0.065, n=5, rings=2)
    blob_up(s, sk, (0, 0, 1.62), 0.3, 0.3, 0.32, n=8, rings=4)
    blob_up(s, hc, (0, -0.04, 1.68), 0.325, 0.325, 0.29, n=8, rings=3, color_top=hc)
    s.box(EYE, -0.14, -0.07, 0.27, 0.32, 1.58, 1.68)
    s.box(EYE, 0.07, 0.14, 0.27, 0.32, 1.58, 1.68)
    s.box(C("#d3202e"), -0.28, 0.28, -0.1, 0.12, 1.72, 1.82)  # toque


def _cyclist(m, jc, tc, hc, sk, shoe):
    tire, frame = C("#2a2b30"), C("#d3202e")
    for y in (-0.55, 0.55):
        m.tube(tire, (-0.03, y, 0.36), (0.03, y, 0.36), 0.36, n=8)
        m.tube(C("#aab0b8"), (-0.035, y, 0.36), (0.035, y, 0.36), 0.2, n=6)
    m.tube(frame, (0, -0.55, 0.36), (0, -0.05, 0.62), 0.03, n=4)
    m.tube(frame, (0, -0.05, 0.62), (0, 0.45, 0.66), 0.03, n=4)
    m.tube(frame, (0, 0.45, 0.66), (0, 0.55, 0.36), 0.03, n=4)
    m.tube(frame, (0, -0.05, 0.62), (0, 0.0, 0.34), 0.03, n=4)
    m.tube(C("#2a2b30"), (-0.28, 0.46, 0.98), (0.28, 0.46, 0.98), 0.025, n=4)  # handlebar
    m.box(C("#2a2b30"), -0.05, 0.05, -0.2, 0.0, 0.88, 0.94)  # saddle
    m.cyl(jc, 0, 0.0, 0.22, 0.19, 0.95, 1.45, n=6, rot=0.0)
    for sx in (-1, 1):
        m.tube(tc, (sx * 0.1, -0.02, 0.95), (sx * 0.12, 0.28, 0.55), 0.085, n=5)
        m.tube(tc, (sx * 0.12, 0.28, 0.55), (sx * 0.12, 0.05, 0.18), 0.07, n=5)
        m.box(shoe, sx * 0.12 - 0.06, sx * 0.12 + 0.06, 0.0, 0.2, 0.1, 0.18)
        m.tube(jc, (sx * 0.25, 0.1, 1.38), (sx * 0.27, 0.47, 1.0), 0.06, n=4)
    _head(m, "cyclist", C("#f4f1e6"), sk, z=1.64, lean=0.12)  # white helmet
    return m.parts()


class Person(AssetType):
    name = "person"
    layer = "people"
    kind = "instanced"
    geometry = "point"
    guide_color = "#e8a34a"
    guide_radius = 0.6
    tolerance = 0.2
    angular = 1.2
    variant_names = list(PEOPLE)
    variant_count = len(PEOPLE)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_person(self.variant_names[variant % len(self.variant_names)])

    def generate(self, shapes_by_asset, seed):
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []
        taken: list[tuple[float, float]] = []

        def put(x, y, ang, variant, sid):
            if ctx.in_building(x, y) or ctx.near((x, y), taken, 1.2):
                return False
            taken.append((x, y))
            out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang, 1), "variant": variant},
                             sid, self.name))
            return True

        # sidewalks: walkers in both directions
        per_100m = {"primary": 5.0, "secondary": 5.0, "tertiary": 4.6, "residential": 2.6, "living_street": 2.6,
                    "unclassified": 2.6}
        for shape, line, hw, w in ctx.roads:
            rng = make_rng(seed, "person-street", shape.id)
            n = int(line.length / 100 * per_100m.get(hw, 1.0) + rng.random())
            for i in range(n):
                d = rng.uniform(2, max(3, line.length - 2))
                side = rng.choice((1, -1))
                v = pick_weighted(rng, PEDESTRIAN_MIX + [("cyclist", 4)])
                if v == "cyclist":  # in the lane, right side of the street
                    x, y, tx, ty = along(line, d, -(w / 2 - 0.8))
                    sgn = 1
                else:
                    x, y, tx, ty = along(line, d, side * (w / 2 + 0.9 + rng.uniform(0, 1.0)))
                    sgn = rng.choice((1, -1))
                if ctx.near((x, y), ctx.junctions, 4) and v == "cyclist":
                    continue
                put(x, y, heading(tx * sgn, ty * sgn) + rng.uniform(-6, 6), v, f"gen/person/{shape.id}/{i}")
        # parks: strollers, joggers, kids, dog walkers, elders
        for g, poly in ctx.parks:
            if poly.area < 200:
                continue
            rng = make_rng(seed, "person-park", g.id)
            inner = poly.buffer(-1.5).difference(ctx.road_union)
            if inner.is_empty:
                continue
            for i in range(min(40, int(poly.area / 450 + rng.random()))):
                for _ in range(8):
                    x0, y0, x1, y1 = inner.bounds
                    p = Point(rng.uniform(x0, x1), rng.uniform(y0, y1))
                    if inner.contains(p):
                        v = pick_weighted(rng, [("walker_red_coat", 3), ("walker_teal_coat", 3), ("walker_mustard", 3),
                                                ("jogger_orange", 3), ("kid_yellow", 4), ("kid_blue", 4),
                                                ("elder_with_cane", 2), ("dog_walker", 4)])
                        if put(p.x, p.y, rng.uniform(0, 360), v, f"gen/person/{g.id}/{i}"):
                            break
        # benches: somebody sits down
        for b in shapes_by_asset.get("bench", []):
            if b.kind != "point":
                continue
            rng = make_rng(seed, "person-bench", b.id)
            if rng.random() < 0.6:
                x, y = b.rings[0][0]
                put(x, y, float(b.params.get("angle", 0.0)), rng.choice(("sitting_blue", "sitting_orange")), f"gen/person/{b.id}")
        # bus stops: one or two people waiting
        for b in shapes_by_asset.get("bus_stop", []):
            if b.kind != "point":
                continue
            rng = make_rng(seed, "person-bus", b.id)
            x, y = b.rings[0][0]
            a = math.radians(float(b.params.get("angle", 0.0)))
            for k in range(rng.choice((1, 1, 2))):
                off = 1.3 + 0.7 * k
                put(x + math.cos(a) * off, y + math.sin(a) * off, float(b.params.get("angle", 0.0)) + rng.uniform(-25, 25),
                    pick_weighted(rng, PEDESTRIAN_MIX), f"gen/person/{b.id}/{k}")
        # hanging out in front of buildings (stoops)
        for shape, poly in stoop_candidates(ctx):
            rng = make_rng(seed, "person-stoop", shape.id)
            if rng.random() < 0.05:
                spot = facade_spot(ctx, poly, rng)
                if spot:
                    x, y, fx, fy = spot
                    put(x, y, heading(fx, fy), pick_weighted(rng, PEDESTRIAN_MIX[:4] + [("elder_with_cane", 5)]),
                        f"gen/person/{shape.id}/stoop")
        return out


def stoop_candidates(ctx):
    for name, shape, poly in ctx.buildings:
        if name == "building_residential" and not poly.is_empty and 40 < poly.area < 900:
            yield shape, poly


def facade_spot(ctx, poly, rng):
    """(x, y, outward dx, dy): a spot ~1.2 m in front of the facade closest to a street."""
    if not ctx.roads:
        return None
    c = poly.centroid
    best = None
    for _, line, hw, w in ctx.roads:
        d = line.distance(c)
        if best is None or d < best[0]:
            best = (d, line)
    if best is None or best[0] > 40:
        return None
    line = best[1]
    q = line.interpolate(line.project(c))
    dx, dy = q.x - c.x, q.y - c.y
    ln = math.hypot(dx, dy) or 1.0
    dx, dy = dx / ln, dy / ln
    ray = LineString([(c.x, c.y), (c.x + dx * 80, c.y + dy * 80)])
    hit = ray.intersection(poly.exterior)
    pts = [hit] if hit.geom_type == "Point" else list(getattr(hit, "geoms", []))
    pts = [p for p in pts if p.geom_type == "Point"]
    if not pts:
        return None
    p = max(pts, key=lambda p: p.distance(c))
    x, y = p.x + dx * 1.4 + (-dy) * rng.uniform(-1.2, 1.2), p.y + dy * 1.4 + dx * rng.uniform(-1.2, 1.2)
    return x, y, dx, dy


# ====================================================================================================
# Squirrels (x1.5) and cats
# ====================================================================================================
SQUIRRELS = {
    "grey_sitting": ("sit", "#8e9196", "#d9d9d4"),
    "black_sitting": ("sit", "#2a2a30", "#43434a"),
    "grey_running": ("run", "#8e9196", "#d9d9d4"),
    "black_running": ("run", "#2a2a30", "#43434a"),
    "grey_on_trunk": ("trunk", "#8e9196", "#d9d9d4"),
    "black_on_trunk": ("trunk", "#2a2a30", "#43434a"),
}


def build_squirrel(variant: str) -> list:
    pose, fur, belly = SQUIRRELS[variant]
    f, b = C(fur), C(belly)
    dark = shade(f, 0.7)
    m = Model()
    k = 1.5
    s = Scaled(m, k)
    if pose == "sit":
        s.blob(f, (0, -0.04, 0.11), 0.09, 0.13, 0.11, n=6, rings=3)      # haunch
        s.blob(b, (0, 0.05, 0.19), 0.07, 0.08, 0.11, n=6, rings=3)       # chest
        s.blob(f, (0, 0.1, 0.31), 0.065, 0.07, 0.065, n=6, rings=3)      # head
        s.box(dark, -0.05, -0.02, 0.1, 0.12, 0.36, 0.42)
        s.box(dark, 0.02, 0.05, 0.1, 0.12, 0.36, 0.42)                    # ears
        s.box(EYE, -0.04, 0.04, 0.17, 0.2, 0.3, 0.33)
        s.tube(dark, (-0.035, 0.12, 0.16), (-0.035, 0.18, 0.22), 0.015, n=4)
        s.tube(dark, (0.035, 0.12, 0.16), (0.035, 0.18, 0.22), 0.015, n=4)  # paws to the mouth
        for yy, zz, rr in ((-0.16, 0.2, 0.075), (-0.2, 0.36, 0.09), (-0.17, 0.52, 0.08)):  # S-curved tail
            s.blob(f, (0, yy, zz), rr * 0.8, rr, rr * 1.25, n=6, rings=3)
    elif pose == "run":
        s.blob(f, (0, -0.02, 0.1), 0.065, 0.17, 0.075, n=6, rings=3)
        s.blob(b, (0, 0.02, 0.07), 0.05, 0.11, 0.04, n=5, rings=2)
        s.blob(f, (0, 0.19, 0.13), 0.055, 0.07, 0.055, n=6, rings=3)
        s.box(EYE, -0.035, 0.035, 0.24, 0.26, 0.14, 0.17)
        s.box(dark, -0.04, -0.02, 0.17, 0.19, 0.17, 0.21)
        s.box(dark, 0.02, 0.04, 0.17, 0.19, 0.17, 0.21)
        for sx in (-1, 1):
            s.box(dark, sx * 0.05 - 0.015, sx * 0.05 + 0.015, 0.1, 0.17, 0.0, 0.05)
            s.box(dark, sx * 0.05 - 0.015, sx * 0.05 + 0.015, -0.14, -0.05, 0.0, 0.05)
        for yy, zz, rr in ((-0.22, 0.14, 0.06), (-0.34, 0.2, 0.07), (-0.46, 0.17, 0.065)):  # tail streaming behind
            s.blob(f, (0, yy, zz), rr * 0.9, rr * 1.3, rr, n=6, rings=3)
    else:  # clinging to a trunk, head up; the trunk is at y < 0
        s.blob(f, (0, 0.03, 0.2), 0.07, 0.07, 0.16, n=6, rings=3)
        s.blob(b, (0, 0.07, 0.2), 0.05, 0.04, 0.12, n=5, rings=2)
        s.blob(f, (0, 0.06, 0.42), 0.06, 0.065, 0.06, n=6, rings=3)
        s.box(dark, -0.045, -0.02, 0.05, 0.07, 0.46, 0.52)
        s.box(dark, 0.02, 0.045, 0.05, 0.07, 0.46, 0.52)
        s.box(EYE, -0.035, 0.035, 0.115, 0.135, 0.42, 0.45)
        for sx in (-1, 1):
            s.box(dark, sx * 0.06 - 0.015, sx * 0.06 + 0.015, 0.0, 0.07, 0.3, 0.34)
            s.box(dark, sx * 0.06 - 0.015, sx * 0.06 + 0.015, 0.0, 0.07, 0.04, 0.08)
        for yy, zz, rr in ((0.12, 0.08, 0.055), (0.2, 0.2, 0.065), (0.22, 0.35, 0.06)):  # tail curls outward
            s.blob(f, (0, yy, zz), rr, rr * 1.1, rr * 1.4, n=6, rings=3)
    return m.parts()


CATS = {
    "tabby_sitting": ("sit", "#b98550", "#8c5f35"),
    "black_sitting": ("sit", "#26262b", "#3a3a40"),
    "ginger_loaf": ("loaf", "#e29a4a", "#f0c48a"),
    "tuxedo_walking": ("walk", "#26262b", "#f4f1e6"),
    "white_sitting": ("sit", "#f1efe8", "#d9d6cc"),
    "grey_sleeping": ("loaf", "#8f949c", "#aeb3ba"),
}


def build_cat(variant: str) -> list:
    pose, fur, acc = CATS[variant]
    f, a = C(fur), C(acc)
    pink = C("#e8a0a0")
    m = Model()
    s = Scaled(m, 1.3)
    ear = lambda sx, y, z: s.prism(f, [(sx - 0.025, z), (sx + 0.025, z), (sx, z + 0.06)], y - 0.012, y + 0.012)  # noqa: E731
    if pose == "sit":
        s.blob(f, (0, -0.02, 0.13), 0.1, 0.13, 0.14, n=7, rings=3)
        s.blob(a, (0, 0.06, 0.15), 0.06, 0.04, 0.11, n=6, rings=2)
        s.blob(f, (0, 0.06, 0.3), 0.085, 0.08, 0.075, n=7, rings=3)
        ear(-0.05, 0.06, 0.34)
        ear(0.05, 0.06, 0.34)
        s.box(C("#7fc97a"), -0.05, -0.02, 0.135, 0.15, 0.3, 0.32)
        s.box(C("#7fc97a"), 0.02, 0.05, 0.135, 0.15, 0.3, 0.32)
        s.box(pink, -0.012, 0.012, 0.14, 0.15, 0.27, 0.29)
        for sx in (-1, 1):
            s.box(f, sx * 0.045 - 0.02, sx * 0.045 + 0.02, 0.05, 0.1, 0.0, 0.12)
        s.tube(f, (0.06, -0.12, 0.04), (0.14, 0.02, 0.03), 0.025, 0.02, n=4)
        s.tube(f, (-0.0, -0.12, 0.04), (0.06, -0.12, 0.04), 0.025, n=4)
    elif pose == "loaf":
        s.blob(f, (0, 0.0, 0.1), 0.115, 0.17, 0.1, n=7, rings=3)
        s.blob(f, (0, 0.17, 0.1), 0.08, 0.075, 0.07, n=7, rings=3)
        ear(-0.04, 0.17, 0.14)
        ear(0.04, 0.17, 0.14)
        s.box(a, -0.05, 0.05, 0.2, 0.235, 0.08, 0.11)
        s.tube(f, (0.0, -0.15, 0.06), (0.12, -0.02, 0.05), 0.022, n=4)
    else:  # walk
        s.blob(f, (0, -0.02, 0.2), 0.075, 0.2, 0.09, n=7, rings=3)
        s.blob(a, (0, 0.2, 0.26), 0.06, 0.07, 0.065, n=7, rings=3)
        ear(-0.035, 0.2, 0.3)
        ear(0.035, 0.2, 0.3)
        s.box(C("#7fc97a"), -0.04, -0.015, 0.265, 0.28, 0.25, 0.27)
        s.box(C("#7fc97a"), 0.015, 0.04, 0.265, 0.28, 0.25, 0.27)
        for sx in (-1, 1):
            for yy in (-0.12, 0.12):
                s.box(a if yy > 0 else f, sx * 0.05 - 0.016, sx * 0.05 + 0.016, yy - 0.016, yy + 0.016, 0.0, 0.17)
        s.tube(f, (0, -0.2, 0.24), (0, -0.28, 0.4), 0.022, 0.015, n=4)
        s.tube(f, (0, -0.28, 0.4), (0, -0.25, 0.5), 0.015, n=4)
    return m.parts()


class _Critter(AssetType):
    layer = "critters"
    kind = "instanced"
    geometry = "point"
    tolerance = 0.2
    angular = 1.2
    params = placement_params()
    table: dict = {}

    def build(self, params, variant, rng):
        return self.builder(self.variant_names[variant % len(self.variant_names)])


class Squirrel(_Critter):
    name = "squirrel"
    guide_color = "#8e9196"
    guide_radius = 0.5
    table = SQUIRRELS
    variant_names = list(SQUIRRELS)
    variant_count = len(SQUIRRELS)
    builder = staticmethod(build_squirrel)

    def generate(self, shapes_by_asset, seed):
        """Park squirrels sit on lawns / run across them; others cling to the trunk of a tree."""
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []
        trees = [s.rings[0][0] for s in shapes_by_asset.get("tree", []) if s.kind == "point"]
        for g, poly in ctx.parks:
            if poly.area < 300:
                continue
            rng = make_rng(seed, "squirrel", g.id)
            inside = shapely.contains_xy(poly, [t[0] for t in trees], [t[1] for t in trees]) if trees else []
            near = [t for t, m in zip(trees, inside) if m]
            n = min(14, int(poly.area / 700 + rng.random() * 1.5))
            for i in range(n):
                if near and rng.random() < 0.55:
                    tx, ty = rng.choice(near)
                    a = rng.uniform(0, 2 * math.pi)
                    r = 0.45
                    x, y = tx + math.cos(a) * r, ty + math.sin(a) * r
                    ang = heading(math.cos(a), math.sin(a))  # model: +Y points away from the trunk
                    var = rng.choice(("grey_on_trunk", "grey_on_trunk", "black_on_trunk"))
                elif near:
                    tx, ty = rng.choice(near)
                    a = rng.uniform(0, 2 * math.pi)
                    x, y = tx + math.cos(a) * rng.uniform(2, 6), ty + math.sin(a) * rng.uniform(2, 6)
                    if not poly.contains(Point(x, y)):
                        continue
                    ang = rng.uniform(0, 360)
                    var = rng.choice(("grey_sitting", "grey_sitting", "black_sitting", "grey_running", "black_running"))
                else:
                    p = poly.representative_point()
                    x, y, ang = p.x + rng.uniform(-4, 4), p.y + rng.uniform(-4, 4), rng.uniform(0, 360)
                    var = rng.choice(("grey_sitting", "grey_running", "black_sitting"))
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang, 1), "variant": var},
                                 f"gen/squirrel/{g.id}/{i}", self.name))
        # a few on street trees
        rng = make_rng(seed, "squirrel-street")
        for j, (tx, ty) in enumerate(trees):
            if rng.random() < 0.03 and not any(poly.contains(Point(tx, ty)) for _, poly in ctx.parks):
                a = rng.uniform(0, 2 * math.pi)
                out.append(Shape("point", [[(round(tx + math.cos(a) * 0.45, 2), round(ty + math.sin(a) * 0.45, 2))]],
                                 {"angle": heading(math.cos(a), math.sin(a)), "variant": rng.choice(("grey_on_trunk", "black_on_trunk"))},
                                 f"gen/squirrel/tree/{j}", self.name))
        return out


class Cat(_Critter):
    name = "cat"
    guide_color = "#e29a4a"
    guide_radius = 0.5
    table = CATS
    variant_names = list(CATS)
    variant_count = len(CATS)
    builder = staticmethod(build_cat)

    def generate(self, shapes_by_asset, seed):
        """Cats in front of houses (stoops), a few on lawns."""
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []
        for shape, poly in stoop_candidates(ctx):
            rng = make_rng(seed, "cat", shape.id)
            if rng.random() > 0.2:
                continue
            spot = facade_spot(ctx, poly, rng)
            if not spot:
                continue
            x, y, fx, fy = spot
            x, y = x - fx * 0.5, y - fy * 0.5  # right at the steps
            if ctx.in_building(x, y):
                continue
            var = rng.choice(self.variant_names)
            out.append(Shape("point", [[(round(x, 2), round(y, 2))]],
                             {"angle": round(heading(fx, fy) + rng.uniform(-60, 60), 1), "variant": var},
                             f"gen/cat/{shape.id}", self.name))
        for g, poly in ctx.parks:
            rng = make_rng(seed, "cat-park", g.id)
            if poly.area > 1500 and rng.random() < 0.5:
                p = poly.representative_point()
                out.append(Shape("point", [[(round(p.x + 2, 2), round(p.y - 2, 2))]],
                                 {"angle": round(rng.uniform(0, 360), 1), "variant": rng.choice(self.variant_names)},
                                 f"gen/cat/{g.id}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Person())
