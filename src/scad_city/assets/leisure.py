"""Leisure props: picnic tables, loungers, bleachers, playground equipment (and equipment invented in
playground areas that have none), dog parks and swimming pools."""

from __future__ import annotations

import math

from shapely.geometry import Point, Polygon
from shapely.prepared import prep

from ..mesh import Model, extrude_geom
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .building import footprint_polygon
from .props import Prop, c, locate, placement
from .street_util import facing_angle

RED, BLUE, YEL, GRN, ORG = "#e5453b", "#3f78c8", "#f2c230", "#38b45a", "#f08a2c"


# ---- picnic tables, loungers -----------------------------------------------------------------
class PicnicTable(Prop):
    name = "picnic_table"
    variant_names = ["wood_classic", "painted_green", "concrete_table"]
    variant_count = 3
    guide_color = "#b98b56"
    TAGS = {"leisure": {"picnic_table"}}

    def build(self, params, variant, rng):
        m = Model()
        wood = c(["#c9a06a", "#3f9e5a", "#b9b4a6"][variant])
        dark = c(["#8a6845", "#2c7a44", "#9a9588"][variant])
        L = 1.9
        m.box(wood, -L / 2, L / 2, -0.4, 0.4, 0.72, 0.78)  # top (two planks look)
        m.box(dark, -L / 2, L / 2, -0.01, 0.01, 0.78, 0.785)
        for sy in (-0.72, 0.72):
            m.box(wood, -L / 2 + 0.05, L / 2 - 0.05, sy - 0.16, sy + 0.16, 0.42, 0.47)  # benches
        for sx in (-0.7, 0.7):  # A-frame trestles
            m.bar(dark, (sx, -0.7, 0.0), (sx, -0.1, 0.72), 0.07, 0.07)
            m.bar(dark, (sx, 0.7, 0.0), (sx, 0.1, 0.72), 0.07, 0.07)
            m.bar(dark, (sx, -0.8, 0.4), (sx, 0.8, 0.4), 0.07, 0.07)
        return m.parts()


class Lounger(Prop):
    name = "lounger"
    variant_names = ["blue_sun_lounger", "wood_deck_lounger", "striped_beach_chair"]
    variant_count = 3
    guide_color = "#3f78c8"
    TAGS = {"amenity": {"lounger"}}

    def build(self, params, variant, rng):
        m = Model()
        frame = c(["#e8e4d6", "#8a6845", "#d8d2c4"][variant])
        pad = c(["#3f78c8", "#c9a06a", "#e5453b"][variant])
        m.prism(pad, [(-0.3, 0.3), (0.3, 0.3), (0.3, 0.38), (-0.3, 0.38)], -0.3, 0.55)  # seat (along +Y)
        # backrest tilted up toward -Y
        m.solid(pad, [(-0.3, -0.3, 0.3), (0.3, -0.3, 0.3), (0.3, -0.85, 0.8), (-0.3, -0.85, 0.8),
                      (-0.3, -0.3, 0.38), (0.3, -0.3, 0.38), (0.3, -0.85, 0.88), (-0.3, -0.85, 0.88)],
                [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 3, 7, 4]])
        for sx in (-0.3, 0.3):
            m.bar(frame, (sx, 0.55, 0.0), (sx, 0.55, 0.3), 0.05, 0.05)
            m.bar(frame, (sx, -0.3, 0.0), (sx, -0.3, 0.3), 0.05, 0.05)
            m.bar(frame, (sx, 0.55, 0.28), (sx, -0.3, 0.28), 0.05, 0.05)
        if variant == 2:
            for k in range(3):
                m.box(c("#f4f1e6"), -0.3, 0.3, 0.0 + k * 0.17, 0.08 + k * 0.17, 0.381, 0.385)
        return m.parts()


class Bleachers(Prop):
    name = "bleachers"
    variant_names = ["steel_three_rows", "wood_four_rows", "steel_five_rows_roofed"]
    variant_count = 3
    guide_color = "#8f959e"
    TAGS = {"leisure": {"bleachers"}}
    params = placement()

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        g = osm.geometry(el, "polygon", proj) if out and el["type"] != "node" else None
        if g is not None and not g.is_empty:
            rect = g.minimum_rotated_rectangle
            pts = list(rect.exterior.coords)
            e1 = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
            e2 = (pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
            long, short = (e1, e2) if math.hypot(*e1) >= math.hypot(*e2) else (e2, e1)
            ln = math.hypot(*long) or 1.0
            out[0].params["angle"] = round(math.degrees(math.atan2(long[1], long[0])), 1)  # rows run along +X
            out[0].params["scale"] = round(min(2.6, max(0.5, ln / 8.0)), 2)
        return out

    def build(self, params, variant, rng):
        m = Model()
        rows = (3, 4, 5)[variant]
        steel, seat = c("#8f959e"), c(["#3f78c8", "#c9a06a", "#e5453b"][variant])
        W = 8.0
        for r in range(rows):
            y = -r * 0.8
            z = 0.45 + r * 0.45
            m.box(c("#b9b4a6"), -W / 2, W / 2, y - 0.4, y + 0.4, z - 0.12, z)  # tread
            m.box(seat, -W / 2, W / 2, y - 0.1, y + 0.2, z, z + 0.08)  # bench
            for sx in (-W / 2, 0, W / 2):
                m.bar(steel, (sx, y, 0), (sx, y, z - 0.1), 0.08, 0.08)
        for sx in (-W / 2, W / 2):
            m.bar(steel, (sx, 0.4, 0.9), (sx, -rows * 0.8 + 0.4, 0.9 + rows * 0.45), 0.05, 0.05)  # rail
            m.bar(steel, (sx, 0.4, 0.0), (sx, 0.4, 0.9), 0.05, 0.05)
        if variant == 2:
            top = 0.45 + (rows - 1) * 0.45
            for sx in (-W / 2 + 0.1, W / 2 - 0.1):
                m.bar(steel, (sx, -rows * 0.8 + 0.5, top), (sx, -rows * 0.8 + 0.5, top + 2.6), 0.1, 0.1)
            m.box(c("#2f7a57"), -W / 2 - 0.2, W / 2 + 0.2, -rows * 0.8 - 0.4, 0.1, top + 2.6, top + 2.72)
        return m.parts()


# ---- playground equipment --------------------------------------------------------------------
def _slide_tower(m, ox, oy, col=BLUE, roof=RED, h=1.3):
    post, deck = c("#d9d9d2"), c("#8a6845")
    m.box(deck, ox - 0.6, ox + 0.6, oy - 0.6, oy + 0.6, h - 0.06, h)
    for sx in (-0.55, 0.55):
        for sy in (-0.55, 0.55):
            m.bar(c(col), (ox + sx, oy + sy, 0), (ox + sx, oy + sy, h + 1.2), 0.1, 0.1)
    m.cyl(c(roof), ox, oy, 0.95, 0.0, h + 1.2, h + 1.95, n=4, rot=math.pi / 4, bottom=True)
    # slide chute toward +Y
    m.bar(c(YEL), (ox, oy + 0.6, h), (ox, oy + 2.6, 0.12), 0.55, 0.05)
    for sx in (-0.3, 0.3):
        m.bar(c(YEL), (ox + sx, oy + 0.6, h + 0.08), (ox + sx, oy + 2.6, 0.2), 0.05, 0.16)
    m.box(c(YEL), ox - 0.3, ox + 0.3, oy + 2.5, oy + 2.8, 0.0, 0.14)
    # ladder at -Y
    for sx in (-0.3, 0.3):
        m.bar(post, (ox + sx, oy - 1.1, 0.0), (ox + sx, oy - 0.6, h), 0.05, 0.05)
    for k in range(4):
        z = 0.25 + k * 0.26
        y = -1.1 + 0.5 * z / h
        m.bar(post, (ox - 0.3, oy + y, z), (ox + 0.3, oy + y, z), 0.04, 0.04)
    # guard rail panels
    m.box(c(col), ox - 0.55, ox + 0.55, oy - 0.57, oy - 0.53, h, h + 0.55)
    for sx in (-0.57, 0.57):
        m.box(c(col), ox + sx - 0.02, ox + sx + 0.02, oy - 0.55, oy + 0.55, h, h + 0.55)


def _swing_set(m, ox, oy, frame=BLUE, seat="#2a2a2e"):
    fr = c(frame)
    for sx in (-1.6, 1.6):
        m.bar(fr, (ox + sx, oy - 0.9, 0), (ox + sx, oy, 2.4), 0.1, 0.1)
        m.bar(fr, (ox + sx, oy + 0.9, 0), (ox + sx, oy, 2.4), 0.1, 0.1)
    m.bar(fr, (ox - 1.7, oy, 2.4), (ox + 1.7, oy, 2.4), 0.12, 0.12)
    for sx in (-0.7, 0.7):
        for dx in (-0.2, 0.2):
            m.bar(c("#9aa3ad"), (ox + sx + dx, oy, 2.38), (ox + sx + dx, oy + 0.04, 0.5), 0.02, 0.02)
        m.box(c(seat), ox + sx - 0.25, ox + sx + 0.25, oy - 0.1, oy + 0.1, 0.46, 0.52)
    return


def _climbing_frame(m, ox, oy, col=ORG):
    cc = c(col)
    s = 1.0
    for i, (x0, x1, y0, y1) in enumerate([(-1, 1, -1, 1)]):
        for z in (0.0, 1.0, 2.0):
            for a, b in (((-s, -s), (s, -s)), ((s, -s), (s, s)), ((s, s), (-s, s)), ((-s, s), (-s, -s))):
                m.bar(cc, (ox + a[0], oy + a[1], z), (ox + b[0], oy + b[1], z), 0.07, 0.07)
        for a in ((-s, -s), (s, -s), (s, s), (-s, s)):
            m.bar(cc, (ox + a[0], oy + a[1], 0), (ox + a[0], oy + a[1], 2.0), 0.07, 0.07)
        for k in (-0.5, 0.5):
            m.bar(c("#d9d9d2"), (ox + k, oy - s, 0), (ox + k, oy - s, 2.0), 0.04, 0.04)
            m.bar(c("#d9d9d2"), (ox - s, oy + k, 0), (ox - s, oy + k, 2.0), 0.04, 0.04)
            m.bar(c("#d9d9d2"), (ox + k, oy + s, 0), (ox + k, oy + s, 2.0), 0.04, 0.04)
            m.bar(c("#d9d9d2"), (ox + s, oy + k, 0), (ox + s, oy + k, 2.0), 0.04, 0.04)
        m.box(c(YEL), ox - 0.5, ox + 0.5, oy - 0.5, oy + 0.5, 1.95, 2.02)  # top platform


def _spring_rider(m, ox, oy, col=RED):
    m.cyl(c("#6b7078"), ox, oy, 0.08, 0.08, 0.0, 0.4, n=6)
    m.cyl(c("#2a2a2e"), ox, oy, 0.3, 0.3, 0.0, 0.04, n=8)
    m.blob(c(col), (ox, oy, 0.7), 0.22, 0.5, 0.3, n=8, rings=3)
    m.blob(c(col), (ox, oy + 0.45, 0.95), 0.2, 0.2, 0.2, n=6, rings=3)
    m.box(c("#f4f1e6"), ox - 0.04, ox + 0.04, oy + 0.55, oy + 0.7, 0.8, 0.84)
    m.bar(c(YEL), (ox - 0.3, oy + 0.15, 0.95), (ox + 0.3, oy + 0.15, 0.95), 0.04, 0.04)


def _see_saw(m, ox, oy):
    m.box(c(BLUE), ox - 0.1, ox + 0.1, oy - 0.1, oy + 0.1, 0.0, 0.3)
    m.bar(c(YEL), (ox, oy - 1.4, 0.18), (ox, oy + 1.4, 0.55), 0.22, 0.07)
    for yy, z in ((-1.2, 0.2), (1.2, 0.6)):
        m.bar(c(RED), (ox - 0.2, oy + yy, z + 0.2), (ox + 0.2, oy + yy, z + 0.2), 0.04, 0.04)


def _sandbox(m, ox, oy):
    m.box(c("#8a6845"), ox - 1.2, ox + 1.2, oy - 1.2, oy + 1.2, 0, 0.3)
    m.box(c("#f0dba0"), ox - 1.1, ox + 1.1, oy - 1.1, oy + 1.1, 0.28, 0.33)
    m.cyl(c(RED), ox + 0.4, oy - 0.3, 0.13, 0.17, 0.33, 0.5, n=6)
    m.cyl(c(BLUE), ox - 0.5, oy + 0.4, 0.12, 0.16, 0.33, 0.48, n=6)


def _splash(m, ox, oy):
    m.cyl(c("#6fc0e8"), ox, oy, 2.2, 2.2, 0.0, 0.05, n=14)
    for k, col in enumerate((RED, YEL, GRN)):
        a = k * 2.1
        x, y = ox + math.cos(a) * 1.2, oy + math.sin(a) * 1.2
        m.cyl(c("#9aa3ad"), x, y, 0.05, 0.05, 0.05, 1.5, n=5)
        m.cyl(c(col), x, y, 0.45, 0.05, 1.5, 1.75, n=8, bottom=True)
        m.blob(c("#bfe6f8"), (x, y, 1.0), 0.07, 0.07, 0.2, n=5, rings=2)


def _structure(m):
    _slide_tower(m, -1.4, 0, BLUE, RED, 1.3)
    _slide_tower(m, 1.8, 0, GRN, YEL, 1.0)
    m.bar(c("#8a6845"), (-0.8, 0, 1.25), (1.2, 0, 0.95), 0.5, 0.06)  # bridge
    for sy in (-0.25, 0.25):
        m.bar(c(ORG), (-0.8, sy, 1.75), (1.2, sy, 1.45), 0.04, 0.04)
    for k in range(5):  # rock wall bumps
        m.blob(c([RED, YEL, BLUE][k % 3]), (1.8 + 0.2 * (k % 2), -0.62, 0.2 + k * 0.17), 0.1, 0.05, 0.07, n=5, rings=2)


class PlaygroundEquipment(Prop):
    name = "playground_equipment"
    variant_names = ["slide_tower", "swing_set", "climbing_frame", "spring_rider", "see_saw", "sandbox", "splash_pad",
                     "play_structure"]
    variant_count = 8
    guide_color = "#f2c230"
    guide_radius = 1.4
    SPECIFIC = {"slide": "slide_tower", "swing": "swing_set", "baby_swing": "swing_set", "climbingframe": "climbing_frame",
                "structure": "play_structure", "playhouse": "play_structure", "splash_pad": "splash_pad",
                "seesaw": "see_saw", "springy": "spring_rider", "sandpit": "sandbox", "basketswing": "swing_set",
                "balancebeam": "see_saw", "climbingwall": "climbing_frame", "roundabout": "spring_rider"}

    def match(self, tags):
        return "playground" in tags and tags.get("leisure") != "playground"

    def overpass(self):
        return ['nwr["playground"]']

    def variant_for(self, tags):
        return self.SPECIFIC.get(tags.get("playground"))

    def generate(self, shapes_by_asset, seed):
        """Equipment inside playground areas (leisure=playground, drawn by `ground`) that have none."""
        have = [Point(*s.rings[0][0]) for s in shapes_by_asset.get(self.name, [])]
        out = []
        for g in shapes_by_asset.get("ground", []):
            if g.params.get("landuse") != "playground" or g.kind != "polygon":
                continue
            poly = Polygon(g.rings[0], g.rings[1:]).buffer(0)
            if poly.is_empty or poly.area < 60 or any(poly.contains(p) for p in have):
                continue
            rng = make_rng(seed, "playground", g.id)
            inner = poly.buffer(-1.8)
            if inner.is_empty:
                inner = poly
            n = max(1, min(4, int(poly.area // 160) + 1))
            names = self.get_variant_names()
            minx, miny, maxx, maxy = inner.bounds
            placed = []
            tries = 0
            while len(placed) < n and tries < 80:
                tries += 1
                p = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
                if not inner.contains(p) or any(p.distance(q) < 6.0 for q in placed):
                    continue
                placed.append(p)
                v = names[len(placed) % len(names)] if len(placed) > 1 else rng.choice(["play_structure", "slide_tower", "climbing_frame"])
                out.append(Shape("point", [[(round(p.x, 2), round(p.y, 2))]],
                                 {"variant": v, "angle": round(rng.uniform(0, 360), 1)},
                                 f"gen/playground/{g.id}/{len(placed)}", self.name))
        return out

    def build(self, params, variant, rng):
        m = Model()
        if variant == 0:
            _slide_tower(m, 0, 0, rng.choice([BLUE, GRN]), rng.choice([RED, ORG]))
        elif variant == 1:
            _swing_set(m, 0, 0, rng.choice([BLUE, RED, GRN]))
        elif variant == 2:
            _climbing_frame(m, 0, 0, rng.choice([ORG, RED, BLUE]))
        elif variant == 3:
            _spring_rider(m, -0.7, 0, RED)
            _spring_rider(m, 0.7, 0.1, BLUE)
        elif variant == 4:
            _see_saw(m, 0, 0)
        elif variant == 5:
            _sandbox(m, 0, 0)
        elif variant == 6:
            _splash(m, 0, 0)
        else:
            _structure(m)
        return m.parts()


# ---- footprint props -------------------------------------------------------------------------
class _FootprintProp(AssetType):
    layer = "leisure"
    kind = "footprint"
    geometry = "polygon"
    tolerance = 0.2
    angular = 1.2
    sample_scale = 0.6
    params: list = []

    def poly(self, params):
        return footprint_polygon(params)


class DogPark(_FootprintProp):
    name = "dog_park"
    variant_names = ["agility_course", "open_run", "shaded_corner"]
    variant_count = 3
    guide_color = "#a7d97a"
    sample_scale = 1.0

    def overpass(self):
        return ['nwr["leisure"="dog_park"]']

    def match(self, tags):
        return tags.get("leisure") == "dog_park"

    def build(self, params, variant, rng):
        poly = self.poly(params)
        m = Model()
        parts = [Part(s, c("#8fd16a")) for s in extrude_geom(poly, 0.0, 0.07)]
        pts = list(poly.exterior.coords)
        steel, post = c("#9aa3ad"), c("#6b7078")
        gate_done = False
        for a, b in zip(pts, pts[1:]):
            L = math.dist(a, b)
            n = max(1, round(L / 2.5))
            for k in range(n):
                p0 = (a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n)
                p1 = (a[0] + (b[0] - a[0]) * (k + 1) / n, a[1] + (b[1] - a[1]) * (k + 1) / n)
                m.bar(post, (p0[0], p0[1], 0.07), (p0[0], p0[1], 1.4), 0.07, 0.07)
                if not gate_done and L > 6 and k == n // 2:
                    m.bar(c(YEL), (p0[0], p0[1], 0.07), (p0[0], p0[1], 1.5), 0.1, 0.1)
                    gate_done = True
                    continue
                m.bar(c("#b9c4cf"), (p0[0], p0[1], 0.75), (p1[0], p1[1], 0.75), 0.02, 1.2)
                m.bar(steel, (p0[0], p0[1], 1.38), (p1[0], p1[1], 1.38), 0.04, 0.04)
        cx, cy = poly.representative_point().x, poly.representative_point().y
        z0 = 0.07
        if variant == 0:  # tunnel, hoop, weave poles
            m.tube(c(BLUE), (cx - 1.6, cy, z0 + 0.45), (cx + 1.6, cy, z0 + 0.45), 0.5, n=8)
            for k in range(6):
                m.bar(c("#f4f1e6") if k % 2 else c(RED), (cx - 1.2 + k * 0.5, cy + 2.2, z0), (cx - 1.2 + k * 0.5, cy + 2.2, z0 + 1.0), 0.05, 0.05)
            for sx in (-0.5, 0.5):
                m.bar(c(YEL), (cx + sx, cy - 2.4, z0), (cx + sx, cy - 2.4, z0 + 1.2), 0.07, 0.07)
            m.bar(c(RED), (cx - 0.5, cy - 2.4, z0 + 1.1), (cx + 0.5, cy - 2.4, z0 + 1.1), 0.07, 0.07)
        elif variant == 1:  # jumps and a water bowl
            for dy in (-2.0, 2.0):
                for sx in (-0.7, 0.7):
                    m.bar(c(YEL), (cx + sx, cy + dy, z0), (cx + sx, cy + dy, z0 + 0.8), 0.07, 0.07)
                m.bar(c(RED), (cx - 0.7, cy + dy, z0 + 0.65), (cx + 0.7, cy + dy, z0 + 0.65), 0.05, 0.05)
        else:  # shade tree + bench
            m.cyl(c("#7a5230"), cx, cy, 0.22, 0.16, z0, z0 + 2.2, n=6)
            m.blob(c("#4fb85a"), (cx, cy, z0 + 3.0), 1.7, 1.7, 1.3, n=8, rings=4)
            m.box(c("#8a6845"), cx + 2.2, cx + 3.6, cy - 0.3, cy + 0.3, z0 + 0.4, z0 + 0.46)
        m.cyl(c(BLUE), cx + 1.6, cy - 0.8, 0.22, 0.2, z0, z0 + 0.1, n=8)  # water bowl
        m.box(c("#f4f1e6"), cx - 0.3, cx + 0.3, cy + 0.4, cy + 0.44, z0 + 1.0, z0 + 1.3)  # sign
        m.bar(post, (cx, cy + 0.42, z0), (cx, cy + 0.42, z0 + 1.0), 0.05, 0.05)
        return parts + m.parts()


class SwimmingPool(_FootprintProp):
    name = "swimming_pool"
    variant_names = ["turquoise_tiles", "deep_blue", "splash_green"]
    variant_count = 3
    guide_color = "#4aa3d8"
    sample_scale = 0.8

    def overpass(self):
        return ['nwr["leisure"="swimming_pool"]', 'nwr["amenity"="swimming_pool"]']

    def match(self, tags):
        return tags.get("leisure") == "swimming_pool" or tags.get("amenity") == "swimming_pool"

    def build(self, params, variant, rng):
        poly = self.poly(params)
        water = c(["#55c8e0", "#3a8fd0", "#62d6b4"][variant])
        deck = poly.buffer(1.4, join_style=2).difference(poly)
        coping = poly.buffer(0.35, join_style=2).difference(poly)
        parts = [Part(s, c("#eadfc5")) for s in extrude_geom(deck, 0.0, 0.1)]
        parts += [Part(s, c("#f4f1e6")) for s in extrude_geom(coping, 0.1, 0.3)]
        parts += [Part(s, c("#2f7fb5")) for s in extrude_geom(poly, 0.0, 0.1)]
        parts += [Part(s, water) for s in extrude_geom(poly, 0.1, 0.24)]
        m = Model()
        minx, miny, maxx, maxy = poly.bounds
        if (maxx - minx) > 3.5 and (maxy - miny) > 3.5:
            for sgn in (-1, 1):
                lx = minx + 0.9 if sgn < 0 else maxx - 0.9
                if poly.contains(Point(lx, (miny + maxy) / 2)):
                    for dx in (-0.12, 0.12):
                        m.tube(c("#cfd6dd"), (lx + dx, (miny + maxy) / 2, 0.3), (lx + dx, (miny + maxy) / 2, 1.0), 0.025, n=4)
                    m.tube(c("#cfd6dd"), (lx - 0.12, (miny + maxy) / 2, 1.0), (lx + 0.12, (miny + maxy) / 2, 1.0), 0.025, n=4)
                    break
            ax, ay = maxx + 1.0, (miny + maxy) / 2
            m.prism(c("#f4f1e6"), [(ax - 0.3, 0.1), (ax + 0.3, 0.1), (ax + 0.3, 0.4), (ax - 0.3, 0.4)], ay - 0.3, ay + 0.9)
            if variant == 2:  # umbrella on the deck
                m.cyl(c("#8a6845"), maxx + 0.9, miny - 0.4, 0.03, 0.03, 0.1, 2.0, n=5)
                m.cyl(c(RED), maxx + 0.9, miny - 0.4, 1.1, 0.05, 1.9, 2.4, n=8, bottom=True)
        return parts + m.parts()


# ---- helpers kept at module end so classes above stay readable -----------------------------------
