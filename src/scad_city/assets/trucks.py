"""More Montreal vehicles: food trucks, dump trucks, STM buses, tow trucks and horse-drawn calèches.

`vehicles.py` already has delivery vans, box trucks, a semi-trailer, a garbage truck, a snow plough and a cement mixer;
this module only adds what is missing. Same toy shapes (front = +Y, wheels on z = 0). Placement: food trucks near
Parc Jeanne-Mance / the Tam-Tams and the Old Port, buses at bus stops and along the busy streets, dump trucks and tow
trucks on busy streets, calèches at Place d'Armes and Place Jacques-Cartier (Old Montreal).
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from ..mesh import Model
from ..palette import hex_color, shade
from ..util import make_rng
from .base import AssetType, Shape
from .creatures import SKINS
from .life_util import context, heading, oriented_box, pick_weighted, placement_params, yz_prism
from .street_util import along
from .vehicles import GLASS, TAIL, _cab, _wheels
from .zones import anchor, zone

C = hex_color
CHASSIS = C("#34363c")


def build_city_truck(name: str) -> list:
    m = Model()
    white = C("#f1f1ec")
    if name.startswith("food_truck"):
        L, W = 6.2, 2.2
        col = {"food_truck_teal": "#2f9aa0", "food_truck_red": "#d3452f", "food_truck_yellow": "#f4c430"}[name]
        body, awn = C(col), C("#f4f1e6")
        m.box(CHASSIS, -W / 2 + 0.1, W / 2 - 0.1, -L / 2, L / 2, 0.3, 0.6)
        m.box(body, -W / 2, W / 2, -L / 2, L / 2 - 1.5, 0.5, 2.9)
        _cab(m, body, L / 2 - 1.6, L / 2, W, 0.5, 2.2, belt=1.25)
        # serving hatch on the right side with an awning, menu board
        m.box(C("#2a2b30"), W / 2 + 0.01, W / 2 + 0.03, -1.4, 0.9, 1.35, 2.15)
        m.prism(awn, [(W / 2, 2.25), (W / 2 + 0.9, 2.0), (W / 2 + 0.9, 1.9), (W / 2, 2.15)], -1.7, 1.2)
        m.box(C("#f4d9a8"), W / 2 + 0.02, W / 2 + 0.04, -1.2, 0.7, 1.35, 1.45)  # counter
        m.box(C("#fff2f2"), -W / 2 - 0.03, -W / 2 - 0.01, -1.4, 0.4, 1.5, 2.3)  # menu board on the other side
        m.box(C("#ff6fa5"), -W / 2 - 0.04, -W / 2 - 0.02, -0.9, -0.1, 1.9, 2.1)
        m.box(white, -0.5, 0.5, -L / 2 + 0.6, -L / 2 + 1.6, 2.9, 3.05)  # roof vent
        m.box(TAIL, -W / 2 + 0.05, -W / 2 + 0.2, -L / 2 - 0.03, -L / 2 + 0.02, 0.8, 1.2)
        m.box(TAIL, W / 2 - 0.2, W / 2 - 0.05, -L / 2 - 0.03, -L / 2 + 0.02, 0.8, 1.2)
        _wheels(m, W, [-L / 2 + 1.2, L / 2 - 1.15], 0.38)
    elif name.startswith("dump_truck"):
        L, W = 8.0, 2.5
        col = C("#f4b400" if name.endswith("yellow") else "#e86a2a")
        m.box(CHASSIS, -W / 2 + 0.15, W / 2 - 0.15, -L / 2, L / 2, 0.45, 0.85)
        # tipping bed, slightly raised at the front
        yz_prism(m, col, [(-L / 2, 0.95), (L / 2 - 2.3, 1.3), (L / 2 - 2.3, 3.0), (-L / 2, 2.55)], -W / 2, W / 2)
        yz_prism(m, shade(col, 0.8), [(L / 2 - 2.3, 2.4), (L / 2 - 1.2, 2.8), (L / 2 - 1.2, 3.0), (L / 2 - 2.3, 3.0)], -W / 2, W / 2)  # canopy
        m.box(C("#6b4f33"), -W / 2 + 0.2, W / 2 - 0.2, -L / 2 + 0.2, L / 2 - 2.5, 2.5, 2.7)  # load of gravel
        _cab(m, col, L / 2 - 2.0, L / 2, W, 0.8, 2.9, belt=1.6)
        _wheels(m, W, [-L / 2 + 1.4, -L / 2 + 2.8, L / 2 - 1.1], 0.55)
    elif name == "stm_bus":
        L, W = 12.0, 2.55
        blue, bw = C("#1a6fb4"), C("#f4f6f8")
        m.box(CHASSIS, -W / 2 + 0.2, W / 2 - 0.2, -L / 2, L / 2, 0.35, 0.65)
        m.box(bw, -W / 2, W / 2, -L / 2, L / 2, 0.5, 3.1)
        m.box(blue, -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.05, L / 2 - 0.05, 0.55, 1.0)  # blue lower stripe
        for sx in (-1, 1):  # window band
            m.box(GLASS, sx * W / 2 - 0.015 if sx > 0 else -W / 2 - 0.015, sx * W / 2 + 0.015 if sx > 0 else -W / 2 + 0.015, -L / 2 + 0.5, L / 2 - 1.2, 1.55, 2.6)
        m.box(GLASS, -W / 2 + 0.1, W / 2 - 0.1, L / 2 - 0.02, L / 2 + 0.02, 1.4, 2.8)  # windshield
        m.box(C("#1a6fb4"), -W / 2 + 0.2, W / 2 - 0.2, L / 2 - 0.03, L / 2 + 0.03, 2.85, 3.05)  # destination sign
        m.box(C("#ffe27a"), -0.6, 0.6, L / 2 - 0.05, L / 2 + 0.04, 2.88, 3.02)
        m.box(blue, -W / 2 + 0.05, W / 2 - 0.05, -L / 2 + 0.05, L / 2 - 0.05, 3.1, 3.2)  # roof
        m.box(C("#dfe6ec"), W / 2 + 0.005, W / 2 + 0.03, L / 2 - 3.5, L / 2 - 2.3, 0.7, 2.8)
        for sx in (-1, 1):
            m.box(C("#fff4c8"), sx * 0.8 - 0.2, sx * 0.8 + 0.2, L / 2 - 0.03, L / 2 + 0.03, 0.75, 0.95)
        m.box(TAIL, -W / 2 + 0.1, -W / 2 + 0.35, -L / 2 - 0.03, -L / 2 + 0.02, 0.8, 1.1)
        m.box(TAIL, W / 2 - 0.35, W / 2 - 0.1, -L / 2 - 0.03, -L / 2 + 0.02, 0.8, 1.1)
        _wheels(m, W, [-L / 2 + 2.3, L / 2 - 1.6], 0.5)
    else:  # tow truck
        L, W = 7.0, 2.35
        orange = C("#f08a24")
        m.box(CHASSIS, -W / 2 + 0.15, W / 2 - 0.15, -L / 2, L / 2, 0.4, 0.8)
        m.box(C("#5a606a"), -W / 2, W / 2, -L / 2, L / 2 - 2.2, 0.8, 1.0)  # flatbed
        m.box(shade(orange, 0.8), -W / 2, W / 2, -L / 2 - 0.4, -L / 2, 0.6, 0.9)  # tilted ramp end
        m.box(orange, -W / 2, W / 2, L / 2 - 2.3, L / 2 - 2.1, 1.0, 2.4)  # headboard
        _cab(m, orange, L / 2 - 2.1, L / 2, W, 0.7, 2.8, belt=1.5)
        m.box(C("#ffb000"), -0.5, 0.5, L / 2 - 1.8, L / 2 - 1.5, 2.8, 3.0)  # light bar
        m.box(C("#d9dce0"), -W / 2 - 0.01, W / 2 + 0.01, -L / 2 + 0.2, L / 2 - 2.5, 0.65, 0.78)
        _wheels(m, W, [-L / 2 + 1.3, -L / 2 + 2.7, L / 2 - 1.0], 0.5)
    return m.parts()


CITY_TRUCKS = ["food_truck_teal", "food_truck_red", "food_truck_yellow", "dump_truck_orange", "dump_truck_yellow", "stm_bus", "tow_truck"]
CITY_TRUCK_SIZE = {"food_truck_teal": (2.3, 6.2), "food_truck_red": (2.3, 6.2), "food_truck_yellow": (2.3, 6.2), "dump_truck_orange": (2.6, 8.0),
                   "dump_truck_yellow": (2.6, 8.0), "stm_bus": (2.7, 12.0), "tow_truck": (2.5, 7.0)}


class CityTruck(AssetType):
    name = "city_truck"
    layer = "vehicles"
    kind = "instanced"
    geometry = "point"
    guide_color = "#2f9aa0"
    guide_radius = 1.8
    tolerance = 0.3
    angular = 1.4
    variant_names = CITY_TRUCKS
    variant_count = len(CITY_TRUCKS)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_city_truck(self.variant_names[variant % len(self.variant_names)])

    def generate(self, shapes_by_asset, seed):
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []

        def put(x, y, ang, variant, sid, on_road=True):
            w, length = CITY_TRUCK_SIZE[variant]
            poly = oriented_box(x, y, ang, w, length, 0.3)
            if not ctx.free(poly) or ctx.building_union.intersects(poly):
                return False
            if not on_road and ctx.road_union.intersects(poly):
                return False
            ctx.claim(poly)
            out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang % 360, 1), "variant": variant}, sid, self.name))
            return True

        # STM buses: stopped at some bus stops (pulled up to the curb), moving along the busy streets
        lines = ctx.roads
        for b in sorted(shapes_by_asset.get("bus_stop", []), key=lambda s: s.id):
            if b.kind != "point":
                continue
            rng = make_rng(seed, "bus-at-stop", b.id)
            if rng.random() > 0.3 or not lines:
                continue
            x, y = b.rings[0][0]
            shape, line, hw, w = min(lines, key=lambda r: r[1].distance(Point(x, y)))
            if hw not in ("primary", "secondary", "tertiary") or line.distance(Point(x, y)) > w / 2 + 6:
                continue
            d = line.project(Point(x, y))
            c = line.interpolate(d)
            px, py, tx, ty = along(line, d, 0.0)
            side = 1 if ((x - c.x) * -ty + (y - c.y) * tx) > 0 else -1  # which side of the line the stop is on
            ox, oy, _, _ = along(line, d, side * (w / 2 - 1.5))
            hx, hy = (-tx, -ty) if side > 0 else (tx, ty)  # right-hand traffic: the curb stays on the bus's right
            put(ox, oy, heading(hx, hy), "stm_bus", f"gen/city_truck/bus/{b.id}")
        for shape, line, hw, w in lines:
            rng = make_rng(seed, "city-truck", shape.id)
            if hw in ("primary", "secondary") and line.length > 80 and rng.random() < 0.35:
                d = rng.uniform(10, line.length - 10)
                lane = (w / 4 if w > 7 else 0.0) * rng.choice((1, -1))
                x, y, tx, ty = along(line, d, lane)
                hx, hy = (tx, ty) if lane <= 0 else (-tx, -ty)
                put(x, y, heading(hx, hy), "stm_bus", f"gen/city_truck/bus-drive/{shape.id}")
            if hw in ("secondary", "tertiary", "primary") and line.length > 40 and rng.random() < 0.1:
                d = rng.uniform(8, line.length - 8)
                lane = -w / 4
                x, y, tx, ty = along(line, d, lane)
                put(x, y, heading(tx, ty), pick_weighted(rng, [("dump_truck_orange", 3), ("dump_truck_yellow", 3), ("tow_truck", 2)]),
                    f"gen/city_truck/work/{shape.id}")
        # food trucks: a row at the Tam-Tams (avenue du Parc, Parc Jeanne-Mance) and in the Old Port
        for name, n, radius in (("tam_tams", 2, 60), ("vieux_port_horloge", 2, 70), ("place_jacques_cartier", 1, 50)):
            ax, ay = anchor(name)
            for shape, line, hw, w in lines:
                if line.distance(Point(ax, ay)) > radius:
                    continue
                rng = make_rng(seed, "food-truck", name, shape.id)
                if rng.random() < 0.7:
                    d = line.project(Point(ax, ay)) + rng.uniform(-30, 30)
                    side = rng.choice((1, -1))
                    x, y, tx, ty = along(line, d, side * (w / 2 - 1.2))
                    hx, hy = (-tx, -ty) if side > 0 else (tx, ty)
                    put(x, y, heading(hx, hy), rng.choice(("food_truck_teal", "food_truck_red", "food_truck_yellow")),
                        f"gen/city_truck/food/{name}/{shape.id}")
        return out


# ====================================================================================================
# Calèche
# ====================================================================================================
def build_caleche(variant: str) -> list:
    m = Model()
    horse_col, seat, trim = {"caleche_black_horse": ("#26262b", "#c8242c", "#d9a42e"),
                             "caleche_chestnut_horse": ("#8a4a22", "#2f5a9a", "#e8e0c8")}[variant]
    hc = C(horse_col)
    dark = shade(hc, 0.6)
    # the horse in front (+Y), 2.4 m, the carriage behind
    hy = 1.9
    m.blob(hc, (0, hy, 1.2), 0.46, 1.05, 0.52, n=8, rings=4)  # body
    m.blob(hc, (0, hy + 0.95, 1.75), 0.24, 0.3, 0.4, n=7, rings=3)  # neck
    m.blob(hc, (0, hy + 1.3, 1.95), 0.22, 0.46, 0.26, n=7, rings=3)  # head
    m.box(dark, -0.1, -0.04, hy + 1.1, hy + 1.18, 2.05, 2.25)  # ears
    m.box(dark, 0.04, 0.1, hy + 1.1, hy + 1.18, 2.05, 2.25)
    m.box(dark, -0.05, 0.05, hy + 0.8, hy + 1.0, 1.8, 2.3)  # mane
    m.box(C("#f4f1e6"), -0.14, -0.06, hy + 1.64, hy + 1.7, 1.94, 2.02)  # eye (a light spot)
    m.box(C("#f4f1e6"), 0.06, 0.14, hy + 1.64, hy + 1.7, 1.94, 2.02)
    for sx in (-1, 1):
        for sy in (-0.55, 0.62):
            m.tube(hc, (sx * 0.22, hy + sy, 1.0), (sx * 0.22, hy + sy + 0.04, 0.1), 0.13, 0.07, n=5, caps=False)
            m.box(C("#17181c"), sx * 0.22 - 0.07, sx * 0.22 + 0.07, hy + sy - 0.05, hy + sy + 0.12, 0.0, 0.12)
    m.tube(dark, (0, hy - 1.0, 1.4), (0, hy - 1.45, 0.7), 0.08, 0.04, n=4)  # tail
    # shafts and carriage
    for sx in (-1, 1):
        m.tube(C("#17181c"), (sx * 0.55, hy - 0.9, 1.0), (sx * 0.5, -0.9, 0.9), 0.04, n=4)
    cy = -1.4
    m.box(C("#17181c"), -0.65, 0.65, cy - 1.0, cy + 0.9, 0.7, 1.0)  # carriage body
    m.box(C(seat), -0.55, 0.55, cy - 0.9, cy + 0.5, 1.0, 1.35)  # seat cushion
    m.box(C(seat), -0.55, 0.55, cy - 0.95, cy - 0.7, 1.0, 1.9)  # backrest
    m.box(C("#17181c"), -0.65, 0.65, cy + 0.5, cy + 0.9, 1.0, 1.5)  # driver's dash
    for sx in (-1, 1):
        m.tube(C("#17181c"), (sx * 0.72, cy - 0.6, 0.55), (sx * 0.78, cy - 0.6, 0.55), 0.55, n=8)  # big wheels
        m.tube(C(trim), (sx * 0.76, cy - 0.6, 0.55), (sx * 0.8, cy - 0.6, 0.55), 0.3, n=8)
        m.tube(C("#17181c"), (sx * 0.7, cy + 0.6, 0.4), (sx * 0.76, cy + 0.6, 0.4), 0.4, n=8)
    m.box(C(trim), -0.66, 0.66, cy - 1.02, cy + 0.92, 0.9, 0.96)  # trim line
    for sx in (-1, 1):  # hood struts + folded hood
        m.tube(C("#17181c"), (sx * 0.55, cy - 0.9, 1.9), (sx * 0.55, cy - 0.4, 1.35), 0.03, n=4)
    m.prism(C("#17181c"), [(-0.6, 1.4), (0.6, 1.4), (0.5, 2.05), (-0.5, 2.05)], cy - 1.05, cy - 0.4)
    # driver on the dash, top hat
    m.box(C("#2b2d33"), -0.2, 0.2, cy + 0.6, cy + 0.85, 1.5, 2.0)
    m.blob(C(SKINS[0]), (0, cy + 0.7, 2.15), 0.17, 0.17, 0.18, n=7, rings=3)
    m.cyl(C("#17181c"), 0, cy + 0.7, 0.22, 0.22, 2.28, 2.32, n=7, bottom=True)
    m.cyl(C("#17181c"), 0, cy + 0.7, 0.15, 0.14, 2.32, 2.55, n=7)
    return m.parts()


CALECHES = ["caleche_black_horse", "caleche_chestnut_horse"]


class Caleche(AssetType):
    name = "caleche"
    layer = "vehicles"
    kind = "instanced"
    geometry = "point"
    guide_color = "#8a4a22"
    guide_radius = 2.0
    tolerance = 0.3
    angular = 1.4
    variant_names = CALECHES
    variant_count = len(CALECHES)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_caleche(self.variant_names[variant % len(self.variant_names)])

    def generate(self, shapes_by_asset, seed):
        """A small queue of calèches at Place d'Armes and one at Place Jacques-Cartier, curbside on the nearest street."""
        ctx = context(shapes_by_asset, seed)
        out: list[Shape] = []
        for name, n in (("place_d_armes", 3), ("place_jacques_cartier", 2)):
            ax, ay = anchor(name)
            cand = [(line.distance(Point(ax, ay)), shape, line, hw, w) for shape, line, hw, w in ctx.roads]
            cand = [c for c in cand if c[0] < 45]
            if not cand:
                continue
            _, shape, line, hw, w = min(cand, key=lambda c: c[0])
            rng = make_rng(seed, "caleche", name)
            d0 = line.project(Point(ax, ay))
            side = rng.choice((1, -1))
            for i in range(n):
                d = d0 + (i - (n - 1) / 2) * 9.5 + rng.uniform(-0.5, 0.5)
                if d < 4 or d > line.length - 4:
                    continue
                x, y, tx, ty = along(line, d, side * (w / 2 - 1.3))
                hx, hy = (-tx, -ty) if side > 0 else (tx, ty)
                ang = heading(hx, hy)
                poly = oriented_box(x, y, ang, 2.2, 7.0, 0.2)
                if ctx.free(poly) and not ctx.building_union.intersects(poly):
                    ctx.claim(poly)
                    out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang, 1), "variant": CALECHES[(i + n) % 2]},
                                     f"gen/caleche/{name}/{i}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(CityTruck())
