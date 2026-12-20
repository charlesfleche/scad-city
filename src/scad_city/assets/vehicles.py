"""Cars and trucks: not in OpenStreetMap, invented at import time (`generate`).

Cars are parked along the curbs of streets (both sides, with gaps at junctions, hydrants, crossings and
"driveways", ~65 % occupancy), in parking lots, and a few drive in the lanes. Trucks stand at loading
docks of industrial buildings, park at curbs of busy streets or drive. Chunky toy shapes (front = +Y,
wheels on z = 0); color/body combos are named variants because instanced libraries share their params.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from ..mesh import Model
from ..palette import hex_color, shade
from ..util import make_rng
from .base import AssetType, Shape
from .life_util import context, heading, oriented_box, pick_weighted, placement_params, yz_prism
from .street_util import along

C = hex_color
GLASS, TIRE, HUB = C("#27323f"), C("#25262b"), C("#aab0b8")
HEAD, TAIL, BUMP = C("#fff2b8"), C("#c8242c"), C("#3b3d44")

# body style -> (length, width, belt z, roof z, cabin rear y, cabin front y, windshield run, rear run, wheel r)
BODIES = {
    "compact":   (3.8, 1.72, 0.85, 1.48, -1.55, 0.35, 0.55, 0.20, 0.31),
    "sedan":     (4.6, 1.82, 0.88, 1.46, -1.45, 0.70, 0.65, 0.55, 0.33),
    "hatchback": (4.1, 1.78, 0.88, 1.50, -1.90, 0.55, 0.60, 0.30, 0.32),
    "suv":       (4.7, 1.92, 1.00, 1.74, -2.05, 0.85, 0.55, 0.15, 0.38),
    "pickup":    (5.4, 1.96, 1.02, 1.80, -0.45, 1.05, 0.55, 0.20, 0.40),
    "minivan":   (4.9, 1.92, 0.98, 1.86, -2.25, 1.05, 0.60, 0.25, 0.35),
}
# variant name -> (body, color, extra)
CARS = {
    "compact_red": ("compact", "#c4372f", ""),
    "compact_silver": ("compact", "#b9bdc2", ""),
    "sedan_white": ("sedan", "#f1f1ec", ""),
    "sedan_black": ("sedan", "#23262b", ""),
    "sedan_grey": ("sedan", "#6c7078", ""),
    "sedan_blue": ("sedan", "#2f5a9a", ""),
    "hatchback_white": ("hatchback", "#ecece8", ""),
    "hatchback_green": ("hatchback", "#3f7d5a", ""),
    "suv_black": ("suv", "#1f2226", ""),
    "suv_silver": ("suv", "#b3b7bd", ""),
    "suv_white": ("suv", "#f3f3ef", ""),
    "suv_burgundy": ("suv", "#7a2a35", ""),
    "pickup_white": ("pickup", "#eeeeea", ""),
    "pickup_dark_blue": ("pickup", "#27384f", ""),
    "minivan_grey": ("minivan", "#8a8e95", ""),
    "minivan_white": ("minivan", "#efefea", ""),
    "taxi": ("sedan", "#f5f5f0", "taxi"),
    "police": ("sedan", "#f2f4f6", "police"),
}
OCCUPANCY_SCALE = 0.5  # share of the curb slots filled = real-street occupancy x this (keeps the car count light)
PARKED = [("sedan_white", 9), ("sedan_black", 9), ("sedan_grey", 8), ("sedan_blue", 3), ("compact_red", 3),
          ("compact_silver", 8), ("hatchback_white", 7), ("hatchback_green", 2), ("suv_black", 9),
          ("suv_silver", 8), ("suv_white", 7), ("suv_burgundy", 2), ("pickup_white", 3), ("pickup_dark_blue", 2),
          ("minivan_grey", 5), ("minivan_white", 4)]


def _wheel(m, x, y, r, side):
    """Wheel on axis X: 8-gon tire (no inner cap, hidden by the body) + outer cap + hex hub disc."""
    n = 8
    xi, xo = x - side * 0.12, x + side * 0.12  # inner / outer face
    ring = [(y + r * math.cos(2 * math.pi * i / n), r + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    t = m.raw(TIRE)
    for i in range(n):
        (y0, z0), (y1, z1) = ring[i], ring[(i + 1) % n]
        quad = [(xi, y0, z0), (xi, y1, z1), (xo, y1, z1), (xo, y0, z0)]
        t.poly(quad if side > 0 else quad[::-1])

    def disc(color, xx, rad, k):
        pts = [(xx, y + rad * math.cos(2 * math.pi * i / k), r + rad * math.sin(2 * math.pi * i / k)) for i in range(k)]
        m.raw(color).poly(pts if side > 0 else pts[::-1])
    disc(TIRE, xo, r, n)
    disc(HUB, xo + side * 0.02, r * 0.55, 4)


def build_car(name: str) -> list:
    style, hexcol, extra = CARS[name]
    L, W, zb, zr, yr, yf, fs, rs, wr = BODIES[style]
    body = C(hexcol)
    roof = body
    dark = shade(body, 0.62)
    m = Model()
    hw = W / 2
    # lower body with chamfered corners, bumpers, lights
    yz_prism(m, body, [(-L / 2, 0.30), (L / 2, 0.30), (L / 2, zb - 0.2), (L / 2 - 0.25, zb), (-L / 2 + 0.25, zb), (-L / 2, zb - 0.2)], -hw, hw)
    yz_prism(m, dark, [(-L / 2 - 0.04, 0.26), (L / 2 + 0.04, 0.26), (L / 2 + 0.04, 0.5), (-L / 2 - 0.04, 0.5)], -hw + 0.05, hw - 0.05)
    for sx in (-1, 1):
        m.box(HEAD, sx * (hw - 0.55), sx * (hw - 0.2), L / 2 - 0.02, L / 2 + 0.05, zb - 0.38, zb - 0.2)
        m.box(TAIL, sx * (hw - 0.55), sx * (hw - 0.2), -L / 2 - 0.05, -L / 2 + 0.02, zb - 0.38, zb - 0.2)
    if style == "pickup":  # open bed behind the cabin
        m.box(dark, -hw + 0.1, hw - 0.1, -L / 2 + 0.05, yr - 0.1, zb - 0.02, zb + 0.02)
        for sx in (-1, 1):
            m.box(body, sx * hw - 0.05 if sx > 0 else -hw, sx * hw if sx > 0 else -hw + 0.05, -L / 2, yr - 0.1, zb, zb + 0.3)
        m.box(body, -hw, hw, -L / 2, -L / 2 + 0.06, zb, zb + 0.3)
        m.box(body, -hw, hw, yr - 0.16, yr - 0.1, zb, zb + 0.3)
    # greenhouse: dark glass trapezoid + roof slab + pillars
    cab = [(yr, zb), (yf, zb), (yf - fs, zr), (yr + rs, zr)]
    yz_prism(m, GLASS, cab, -hw + 0.1, hw - 0.1)
    yz_prism(m, roof, [(yr + rs - 0.02, zr - 0.02), (yf - fs + 0.02, zr - 0.02), (yf - fs + 0.02, zr + 0.07), (yr + rs - 0.02, zr + 0.07)], -hw + 0.07, hw - 0.07)
    for sx in (-1, 1):
        ym = (yr + yf) / 2 - 0.1
        m.box(body, sx * (hw - 0.1) - 0.03, sx * (hw - 0.1) + 0.03, ym - 0.05, ym + 0.05, zb, zr)
    wy = L / 2 - 0.95
    for sy in (-1, 1):
        for sx in (-1, 1):
            _wheel(m, sx * (hw - 0.08), sy * wy, wr, sx)
    if extra == "taxi":
        m.box(C("#f4d03f"), -0.28, 0.28, -0.12, 0.12, zr + 0.07, zr + 0.24)
        m.box(C("#2a2a2e"), -hw, hw, -L / 2 + 0.9, L / 2 - 0.9, 0.60, 0.68)  # checker-ish stripe (dark band)
    if extra == "police":
        for sx in (-1, 1):
            m.box(C("#1f4fa8"), sx * hw - 0.01, sx * hw + 0.01, -L / 2 + 0.3, L / 2 - 0.3, 0.45, 0.72)
        m.box(C("#d3202e"), -0.5, 0.0, -0.1, 0.1, zr + 0.07, zr + 0.2)
        m.box(C("#2a60d8"), 0.0, 0.5, -0.1, 0.1, zr + 0.07, zr + 0.2)
    return m.parts()


class Car(AssetType):
    name = "car"
    layer = "vehicles"
    kind = "instanced"
    geometry = "point"
    guide_color = "#7b8ca8"
    guide_radius = 1.0
    tolerance = 0.3
    angular = 1.4
    variant_names = list(CARS)
    variant_count = len(CARS)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_car(self.variant_names[variant % len(self.variant_names)])

    # ---- placement -------------------------------------------------------------------------
    def generate(self, shapes_by_asset, seed):
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []

        def put(x, y, ang, variant, sid, w=1.9, length=4.6):
            poly = oriented_box(x, y, ang, w, length, 0.15)
            if ctx.free(poly) and not ctx.in_building(x, y):
                ctx.claim(poly)
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": ang, "variant": variant},
                                 sid, self.name))
                return True
            return False

        # parked along the curbs
        occupancy = {k: v * OCCUPANCY_SCALE for k, v in {"residential": 0.68, "living_street": 0.6, "unclassified": 0.55,
                                                       "tertiary": 0.5, "secondary": 0.4}.items()}
        for shape, line, hw, w in ctx.roads:
            occ = occupancy.get(hw)
            if occ is None or line.length < 12:
                continue
            rng = make_rng(seed, "car-parked", shape.id)
            for side in (1, -1):
                d, gap = 5.5 + rng.uniform(0, 2), 0
                while d < line.length - 5.5:
                    d += 5.9 + rng.uniform(0, 0.9)
                    if gap > 0:
                        gap -= 1
                        continue
                    if rng.random() < 0.06:  # driveway
                        gap = 1
                        continue
                    x, y, tx, ty = along(line, d, side * (w / 2 - 1.0))
                    if (ctx.near((x, y), ctx.junctions, 9.5) or ctx.near((x, y), ctx.hydrants, 4.0)
                            or ctx.near((x, y), ctx.crossings, 5.5)):
                        continue
                    if rng.random() > occ:
                        continue
                    hx, hy = (-tx, -ty) if side > 0 else (tx, ty)  # right-hand traffic: the car faces its lane
                    ang = heading(hx, hy) + rng.uniform(-2, 2)
                    put(x, y, round(ang, 1), pick_weighted(rng, PARKED), f"gen/car/{shape.id}/{side}/{int(d)}")
        # driving in the lanes
        for shape, line, hw, w in ctx.roads:
            rng = make_rng(seed, "car-driving", shape.id)
            per_m = {"primary": 1 / 28, "secondary": 1 / 32, "tertiary": 1 / 38, "unclassified": 1 / 70,
                     "residential": 1 / 90, "living_street": 1 / 200}.get(hw, 0)
            n = int(line.length * per_m + rng.random())
            for i in range(n):
                d = rng.uniform(6, max(7, line.length - 6))
                lane = (w / 4 if w > 7 else 0.0) * rng.choice((1, -1))
                x, y, tx, ty = along(line, d, lane)
                hx, hy = (tx, ty) if lane <= 0 else (-tx, -ty)
                if lane == 0 and rng.random() < 0.5:
                    hx, hy = -hx, -hy
                if ctx.near((x, y), ctx.junctions, 6) and w <= 7:
                    continue
                busy = hw in ("primary", "secondary", "tertiary")
                v = pick_weighted(rng, [*PARKED, ("taxi", 3 if busy else 0.4), ("police", 0.6 if busy else 0.1)])
                put(x, y, heading(hx, hy), v, f"gen/car/{shape.id}/drive/{i}")
        # parking lots: stalls on a grid aligned with the lot
        for g, poly in ctx.parkings:
            if poly.area < 120:
                continue
            rng = make_rng(seed, "car-lot", g.id)
            mrr = poly.minimum_rotated_rectangle
            c = list(mrr.exterior.coords)
            e0 = (c[1][0] - c[0][0], c[1][1] - c[0][1])
            e1 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
            l0, l1 = math.hypot(*e0), math.hypot(*e1)
            if l0 < l1:  # stalls run across the short side
                e0, e1, l0, l1 = e1, e0, l1, l0
            u0 = (e0[0] / l0, e0[1] / l0)
            u1 = (e1[0] / l1, e1[1] / l1)
            inner = poly.buffer(-1.2)
            if inner.is_empty:
                continue
            ang = heading(*u1)
            i = 0
            a = 1.4
            while a < l0:  # across: 2.7 m stalls
                b = 2.8
                while b < l1:
                    if (int(b // 5.6) % 3) != 2:  # every third row is an aisle
                        x, y = c[0][0] + u0[0] * a + u1[0] * b, c[0][1] + u0[1] * a + u1[1] * b
                        if inner.contains(Point(x, y)) and rng.random() < 0.22:
                            put(x, y, ang if rng.random() < 0.5 else (ang + 180) % 360, pick_weighted(rng, PARKED),
                                f"gen/car/{g.id}/{i}", 1.8, 4.5)
                    i += 1
                    b += 5.6
                a += 2.8
        return out


# ====================================================================================================
# Trucks
# ====================================================================================================
def _cab(m, col, y_back, y_front, w, z0, z_roof, hood=0.0, glass=True, belt=1.2):
    """Cab with a sloped windshield; `hood` > 0 adds a long nose (tractors)."""
    hw = w / 2
    ys = y_front - hood
    prof = [(y_back, z0), (y_front, z0), (y_front, belt - 0.1 if hood == 0 else z0 + 1.0), (ys, belt if hood == 0 else z0 + 1.1),
            (ys - 0.8, z_roof), (y_back, z_roof)]
    if hood:
        yz_prism(m, col, [(ys, z0), (y_front, z0), (y_front, z0 + 1.15), (ys, z0 + 1.2)], -hw + 0.1, hw - 0.1)  # nose
        prof = [(y_back, z0), (ys, z0), (ys, z0 + 1.2), (ys - 0.55, z_roof), (y_back, z_roof)]
    yz_prism(m, col, prof, -hw, hw)
    if glass:
        for sx in (-1, 1):
            m.box(GLASS, sx * hw - 0.02, sx * hw + 0.02, ys - 0.75, ys - 0.1, z_roof - 0.95, z_roof - 0.2)
        # windshield: thin dark slab on the ramp
        p0, p1 = (ys - 0.05, (belt if not hood else z0 + 1.2) + 0.12), (ys - 0.55 - 0.05 if hood else ys - 0.8, z_roof - 0.12)
        yz_prism(m, GLASS, [p0, p1, (p1[0] - 0.03, p1[1] - 0.03), (p0[0] - 0.03, p0[1] - 0.03)], -hw + 0.12, hw - 0.12)
    return ys


def _wheels(m, w, ys, r):
    for y in ys:
        for sx in (-1, 1):
            _wheel(m, sx * (w / 2 - 0.12), y, r, sx)


def build_truck(name: str) -> list:
    m = Model()
    white, grey, red = C("#f1f1ec"), C("#9aa0a8"), C("#d2342f")
    chassis = C("#34363c")
    if name in ("delivery_van_white", "post_van_red_white"):
        L, W = 5.9, 2.05
        col = white
        m.box(chassis, -W / 2 + 0.1, W / 2 - 0.1, -L / 2, L / 2, 0.3, 0.6)
        m.box(col, -W / 2, W / 2, -L / 2, L / 2 - 1.3, 0.5, 2.55)
        _cab(m, col, L / 2 - 1.4, L / 2, W, 0.5, 2.1, belt=1.25)
        if name.startswith("post"):
            m.box(red, -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.2, L / 2 - 1.5, 1.2, 1.55)
            m.box(red, -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.2, -L / 2 + 0.28, 0.5, 2.55)
        else:
            m.box(C("#2f5a9a"), -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.5, L / 2 - 1.5, 1.05, 1.35)
        m.box(TAIL, -W / 2 + 0.05, -W / 2 + 0.2, -L / 2 - 0.03, -L / 2 + 0.02, 0.8, 1.2)
        m.box(TAIL, W / 2 - 0.2, W / 2 - 0.05, -L / 2 - 0.03, -L / 2 + 0.02, 0.8, 1.2)
        _wheels(m, W, [-L / 2 + 1.2, L / 2 - 1.15], 0.38)
    elif name.startswith("box_truck"):
        L, W = 8.2, 2.4
        col = white if name.endswith("white") else C("#2f6aa8")
        m.box(chassis, -W / 2 + 0.15, W / 2 - 0.15, -L / 2, L / 2, 0.4, 0.8)
        m.box(col, -W / 2, W / 2, -L / 2, L / 2 - 2.0, 0.8, 3.45)
        m.box(C("#d9dce0"), -W / 2 + 0.2, W / 2 - 0.2, -L / 2 - 0.03, -L / 2 + 0.03, 1.0, 3.2)  # roll-up door
        m.box(C("#2a2c33"), -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.3, L / 2 - 2.2, 0.8, 1.0)
        m.box(red, -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 1.0, L / 2 - 2.3, 1.7, 2.1)
        _cab(m, col if name.endswith("blue") else white, L / 2 - 2.0, L / 2, W, 0.7, 2.7, belt=1.5)
        _wheels(m, W, [-L / 2 + 1.5, -L / 2 + 2.8, L / 2 - 1.1], 0.5)
    elif name.startswith("semi"):
        L, W = 15.5, 2.55
        container = name == "semi_container_green"
        m.box(chassis, -W / 2 + 0.2, W / 2 - 0.2, -L / 2, L / 2, 0.55, 1.1)
        tcol = C("#c0392b") if container else C("#e8e8e4")
        tl = 9.0
        # trailer or container box
        bcol = C("#2e8b6a") if container else white
        m.box(bcol, -W / 2, W / 2, -L / 2, -L / 2 + 12.6, 1.1, 4.0)
        if container:
            for k in range(6):
                m.box(shade(bcol, 0.85), -W / 2 - 0.02, W / 2 + 0.02, -L / 2 + 0.6 + k * 2.0, -L / 2 + 0.7 + k * 2.0, 1.1, 4.0)
        else:
            m.box(C("#d9dce0"), -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.5, -L / 2 + 12.0, 1.9, 2.4)
            m.box(C("#2f5a9a"), -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.5, -L / 2 + 12.0, 2.4, 3.0)
        # tractor
        yb = L / 2 - 2.9
        _cab(m, tcol, yb, L / 2, W, 0.8, 3.7, hood=1.3, belt=1.5)
        m.box(shade(tcol, 0.8), -W / 2 + 0.1, W / 2 - 0.1, yb - 0.7, yb, 0.8, 2.9)  # sleeper
        m.cyl(C("#c9ccd2"), 0.9, L / 2 - 1.2, 0.08, 0.08, 2.0, 3.8, n=5)  # exhaust stack
        _wheels(m, W, [-L / 2 + 1.2, -L / 2 + 2.5, -L / 2 + 3.8, yb + 0.3, yb - 1.1][:3] + [L / 2 - 4.3, L / 2 - 3.0, L / 2 - 0.8][:3], 0.52)
    elif name == "garbage_truck_green":
        L, W = 8.6, 2.5
        green, dk = C("#3f8f4f"), C("#2c5f38")
        m.box(chassis, -W / 2 + 0.15, W / 2 - 0.15, -L / 2, L / 2, 0.4, 0.8)
        yz_prism(m, green, [(-L / 2, 0.8), (L / 2 - 2.4, 0.8), (L / 2 - 2.4, 3.2), (-L / 2 + 0.6, 3.35), (-L / 2, 2.6)], -W / 2, W / 2)
        m.box(C("#3a3d44"), -W / 2 + 0.2, W / 2 - 0.2, -L / 2 - 0.15, -L / 2 + 0.4, 0.8, 1.6)  # hopper
        m.box(C("#f4c430"), -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.5, L / 2 - 2.5, 1.6, 1.9)
        m.box(dk, -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.5, L / 2 - 2.5, 2.7, 2.9)
        _cab(m, white, L / 2 - 2.4, L / 2, W, 0.7, 3.0, belt=1.5)
        _wheels(m, W, [-L / 2 + 1.5, -L / 2 + 2.9, L / 2 - 1.1], 0.5)
    elif name == "snow_plough_orange":
        L, W = 8.0, 2.5
        orange = C("#f08a24")
        m.box(chassis, -W / 2 + 0.15, W / 2 - 0.15, -L / 2, L / 2, 0.4, 0.8)
        yz_prism(m, orange, [(-L / 2, 0.8), (L / 2 - 2.2, 0.8), (L / 2 - 2.2, 2.4), (-L / 2, 2.8)], -W / 2, W / 2)  # salt bed
        m.box(C("#d7d9dc"), -W / 2 + 0.2, W / 2 - 0.2, -L / 2 + 0.3, L / 2 - 2.4, 2.5, 2.75)
        _cab(m, orange, L / 2 - 2.2, L / 2, W, 0.7, 2.9, belt=1.5)
        m.blob(C("#ffb000"), (0, L / 2 - 1.5, 3.05), 0.18, 0.18, 0.2, n=6, rings=3)  # beacon
        # blade: angled steel plate with a V
        yz_prism(m, C("#e7c84a"), [(L / 2 + 0.2, 0.35), (L / 2 + 0.8, 0.35), (L / 2 + 0.9, 1.45), (L / 2 + 0.3, 1.5)], -W / 2 - 0.25, 0.05)
        yz_prism(m, C("#e7c84a"), [(L / 2 + 0.2, 0.35), (L / 2 + 0.8, 0.35), (L / 2 + 0.9, 1.45), (L / 2 + 0.3, 1.5)], -0.05, W / 2 + 0.25)
        m.box(chassis, -0.1, 0.1, L / 2 - 0.3, L / 2 + 0.3, 0.5, 0.9)
        _wheels(m, W, [-L / 2 + 1.5, -L / 2 + 2.9, L / 2 - 1.1], 0.52)
    else:  # cement_mixer
        L, W = 8.4, 2.5
        m.box(chassis, -W / 2 + 0.15, W / 2 - 0.15, -L / 2, L / 2, 0.4, 0.8)
        _cab(m, C("#f3f3ef"), L / 2 - 2.2, L / 2, W, 0.7, 2.9, belt=1.5)
        m.tube(C("#e6762b"), (0, -L / 2 + 0.4, 2.0), (0, L / 2 - 2.5, 2.9), 1.15, 0.75, n=8)
        m.tube(C("#f3f3ef"), (0, -L / 2 + 0.8, 2.15), (0, -L / 2 + 1.5, 2.2), 1.2, 1.2, n=8)
        m.box(C("#3a3d44"), -0.3, 0.3, -L / 2 - 0.3, -L / 2 + 0.8, 1.2, 1.8)  # chute
        _wheels(m, W, [-L / 2 + 1.2, -L / 2 + 2.6, L / 2 - 1.1], 0.5)
    return m.parts()


TRUCKS = ["delivery_van_white", "post_van_red_white", "box_truck_white", "box_truck_blue", "semi_trailer_white",
          "semi_container_green", "garbage_truck_green", "snow_plough_orange", "cement_mixer"]
TRUCK_SIZE = {"delivery_van_white": (2.1, 5.9), "post_van_red_white": (2.1, 5.9), "box_truck_white": (2.4, 8.2),
              "box_truck_blue": (2.4, 8.2), "semi_trailer_white": (2.6, 15.5), "semi_container_green": (2.6, 15.5),
              "garbage_truck_green": (2.5, 8.6), "snow_plough_orange": (3.0, 9.4), "cement_mixer": (2.5, 8.4)}


class Truck(AssetType):
    name = "truck"
    layer = "vehicles"
    kind = "instanced"
    geometry = "point"
    guide_color = "#c9a14a"
    guide_radius = 1.6
    tolerance = 0.3
    angular = 1.4
    variant_names = TRUCKS
    variant_count = len(TRUCKS)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_truck(self.variant_names[variant % len(self.variant_names)])

    def generate(self, shapes_by_asset, seed):
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []

        def put(x, y, ang, variant, sid, on_road_ok=False):
            w, length = TRUCK_SIZE[variant]
            poly = oriented_box(x, y, ang, w, length, 0.3)
            if not ctx.free(poly) or ctx.building_union.intersects(poly):
                return False
            if not on_road_ok and ctx.road_union.intersects(poly):
                return False
            ctx.claim(poly)
            out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": ang, "variant": variant},
                             sid, self.name))
            return True

        # loading docks: trucks backed against the wall of industrial buildings
        for _, shape, poly in ctx.buildings:
            if shape.asset != "building_industrial" or poly.area < 400:
                continue
            rng = make_rng(seed, "truck-dock", shape.id)
            if rng.random() > min(0.9, 0.25 + poly.area / 4000):
                continue
            ring = list(poly.exterior.coords)
            edges = sorted(((math.dist(ring[i], ring[i + 1]), i) for i in range(len(ring) - 1)), reverse=True)[:3]
            for ln, i in edges:
                if ln < 12:
                    continue
                (x0, y0), (x1, y1) = ring[i], ring[i + 1]
                ex, ey = (x1 - x0) / ln, (y1 - y0) / ln
                for nx, ny in ((ey, -ex), (-ey, ex)):
                    t = rng.uniform(0.3, 0.7) * ln
                    px, py = x0 + ex * t, y0 + ey * t
                    if poly.contains(Point(px + nx * 0.5, py + ny * 0.5)):
                        continue  # normal points inwards
                    v = pick_weighted(rng, [("semi_trailer_white", 3), ("semi_container_green", 2), ("box_truck_white", 4),
                                            ("box_truck_blue", 3), ("delivery_van_white", 3)])
                    length = TRUCK_SIZE[v][1]
                    cx, cy = px + nx * (length / 2 + 0.9), py + ny * (length / 2 + 0.9)
                    if put(cx, cy, heading(nx, ny), v, f"gen/truck/{shape.id}/{i}"):
                        break
                else:
                    continue
                break
        # curbside delivery vans and box trucks on busy streets; service vehicles driving
        for shape, line, hw, w in ctx.roads:
            rng = make_rng(seed, "truck-street", shape.id)
            if hw in ("secondary", "tertiary", "primary") and line.length > 25:
                for i in range(int(line.length / 140 + rng.random())):
                    d = rng.uniform(10, line.length - 10)
                    side = rng.choice((1, -1))
                    x, y, tx, ty = along(line, d, side * (w / 2 - 1.2))
                    if ctx.near((x, y), ctx.junctions, 14):
                        continue
                    hx, hy = (-tx, -ty) if side > 0 else (tx, ty)
                    v = pick_weighted(rng, [("delivery_van_white", 4), ("post_van_red_white", 2), ("box_truck_white", 2),
                                            ("box_truck_blue", 2), ("cement_mixer", 0.6)])
                    put(x, y, heading(hx, hy), v, f"gen/truck/{shape.id}/curb/{i}", on_road_ok=True)
            if hw in ("secondary", "primary", "tertiary") and line.length > 40 and rng.random() < 0.12:
                d = rng.uniform(10, line.length - 10)
                x, y, tx, ty = along(line, d, -w / 4)
                v = pick_weighted(rng, [("semi_trailer_white", 3), ("semi_container_green", 2), ("snow_plough_orange", 1)])
                put(x, y, heading(tx, ty), v, f"gen/truck/{shape.id}/drive", on_road_ok=True)
            if hw == "residential" and line.length > 60 and rng.random() < 0.04:
                d = rng.uniform(15, line.length - 15)
                x, y, tx, ty = along(line, d, 0.0)
                put(x, y, heading(tx, ty), "garbage_truck_green", f"gen/truck/{shape.id}/garbage", on_road_ok=True)
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Car())
