"""Street furniture typical of Montreal: Canada Post boxes, ATMs, fire hydrants, waste bins,
bike racks, BIXI stations, STM bus stops and stop signs ("ARRÊT").

All are instanced point types (front = +Y, base at the origin). OSM nodes are used where they exist;
otherwise sparse, deterministic placement around street corners (`street_util.corners`) and along
busy streets, only where OSM has no such node within ~15 m.
"""

from __future__ import annotations

import math

from ..mesh import Model
from ..palette import hex_color
from ..util import make_rng
from .base import AssetType, Param, Shape
from .street_util import BUSY, CITY_STREETS, along, corners, existing_points, facing_angle, intersections, near_any, road_lines


def _c(h):
    return hex_color(h)


class _Furniture(AssetType):
    """Common bits: layer, kind, geometry, the `angle`/`scale` placement params and corner helpers."""

    layer = "street_furniture"
    kind = "instanced"
    geometry = "point"
    guide_radius = 1.0
    tolerance = 0.2
    angular = 1.2
    density = 0.2  # share of junction corners that get one (generated)
    osm_tag: tuple[str, str] = ("", "")

    def _placement_params(extra=()):  # noqa: N805
        return [*extra,
                Param("angle", float, 0.0, "Rotation around Z (deg): the front looks to +Y", from_osm=True,
                      placement=True, range=(0, 360)),
                Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True,
                      placement=True)]

    def overpass(self):
        k, v = self.osm_tag
        return [f'node["{k}"="{v}"]']

    def match(self, tags):
        return tags.get(self.osm_tag[0]) == self.osm_tag[1]

    def slot(self, c):
        """(dx along the sidewalk tangent): where on the corner this type stands."""
        return 0.0

    def want(self, kind_rng, corner):
        return kind_rng.random() < self.density

    def generate(self, shapes_by_asset, seed):
        existing = existing_points(shapes_by_asset, self.name)
        out = []
        for j in intersections(shapes_by_asset):
            for c in corners(j):
                key = f"{c['pos'][0]:.0f},{c['pos'][1]:.0f}"
                rng = make_rng(seed, self.name, key)
                if not self.want(rng, c):
                    continue
                dx = self.slot(c)
                pos = (c["pos"][0] + c["tangent"][0] * dx, c["pos"][1] + c["tangent"][1] * dx)
                if near_any(pos, existing, 15.0):
                    continue
                existing.append(pos)
                face = facing_angle(*c["toward"])
                out.append(Shape("point", [[(round(pos[0], 2), round(pos[1], 2))]], {"angle": face},
                                 f"gen/{self.name}/{key}", self.name))
        return out


# --------------------------------------------------------------------------------------------
class PostBox(_Furniture):
    name = "post_box"
    variant_names = ["red_arched", "red_cabinet", "community_grey"]
    variant_count = 3
    guide_color = "#c8102e"
    osm_tag = ("amenity", "post_box")
    density = 0.16
    params = _Furniture._placement_params([Param("height", float, 1.25, "Box height (m)", range=(1.15, 1.35))])

    def slot(self, c):
        return 1.6

    def build(self, params, variant, rng):
        h = params["height"]
        m = Model()
        red, dark, white = _c("#d3202e"), _c("#2c2c34"), _c("#f4f1e6")
        if variant == 0:  # classic arched street box
            w, d = 0.62, 0.5
            m.box(dark, -w / 2 - 0.04, w / 2 + 0.04, -d / 2 - 0.04, d / 2 + 0.04, 0, 0.1)
            prof = [(-w / 2, 0.1), (w / 2, 0.1), (w / 2, h - 0.3)]
            prof += [(math.cos(a) * w / 2, h - 0.3 + math.sin(a) * 0.3) for a in (0.5, 1.05, 1.57, 2.09, 2.64)]
            prof += [(-w / 2, h - 0.3)]
            m.prism(red, prof, -d / 2, d / 2)
            m.box(dark, -0.2, 0.2, d / 2, d / 2 + 0.02, h - 0.55, h - 0.5)  # slot
            m.box(white, -0.18, 0.18, d / 2, d / 2 + 0.015, h - 0.95, h - 0.75)  # label
            m.box(_c("#8f0f1d"), -w / 2 - 0.02, w / 2 + 0.02, -d / 2 - 0.02, d / 2 + 0.02, 0.1, 0.18)
        elif variant == 1:  # boxy cabinet, sloped lid
            w, d = 0.6, 0.55
            m.box(dark, -w / 2, w / 2, -d / 2, d / 2, 0, 0.12)
            m.box(red, -w / 2, w / 2, -d / 2, d / 2, 0.12, h - 0.15)
            m.prism(_c("#a8101f"), [(-w / 2 - 0.03, h - 0.15), (w / 2 + 0.03, h - 0.15), (w / 2 - 0.05, h), (-w / 2 + 0.05, h)],
                    -d / 2 - 0.03, d / 2 + 0.03)
            m.box(dark, -0.22, 0.22, d / 2, d / 2 + 0.02, h - 0.5, h - 0.44)
            m.box(white, -0.2, 0.2, d / 2, d / 2 + 0.015, h - 0.95, h - 0.7)
            m.box(dark, -0.12, 0.12, d / 2, d / 2 + 0.02, 0.4, 0.52)  # parcel door handle
        else:  # community mailbox: grey cabinet with a grid of little doors, red roof
            w, d, hh = 0.85, 0.55, 1.5
            m.box(dark, -w / 2, w / 2, -d / 2, d / 2, 0, 0.15)
            m.box(_c("#8e98a4"), -w / 2, w / 2, -d / 2, d / 2, 0.15, hh)
            m.box(_c("#c92231"), -w / 2 - 0.02, w / 2 + 0.02, -d / 2 - 0.04, d / 2 + 0.04, hh, hh + 0.12)
            for i in range(3):
                for k in range(4):
                    m.box(_c("#5d6672"), -w / 2 + 0.07 + i * 0.25, -w / 2 + 0.27 + i * 0.25, d / 2, d / 2 + 0.02,
                          0.95 + k * 0.13, 1.03 + k * 0.13)
            m.box(_c("#e7e3d4"), -w / 2 + 0.05, w / 2 - 0.05, d / 2, d / 2 + 0.02, 0.35, 0.85)
            m.box(_c("#5d6672"), -0.18, 0.18, d / 2 + 0.02, d / 2 + 0.03, 0.55, 0.65)
        return m.parts()


class Atm(_Furniture):
    name = "atm"
    variant_names = ["kiosk_blue", "kiosk_green", "kiosk_red"]
    variant_count = 3
    guide_color = "#2b6cb0"
    osm_tag = ("amenity", "atm")
    density = 0.05
    params = _Furniture._placement_params()

    def want(self, rng, corner):  # banks sit on busy streets
        return corner["a"][2] in BUSY and corner["b"][2] in BUSY | CITY_STREETS and rng.random() < 0.07

    def slot(self, c):
        return -2.4

    def build(self, params, variant, rng):
        col = _c(["#1b5fb4", "#1f9d55", "#c8202f"][variant % 3])
        m = Model()
        grey, dark = _c("#cfd3d9"), _c("#24262c")
        m.box(_c("#5e636b"), -0.55, 0.55, -0.45, 0.45, 0, 0.1)
        m.box(grey, -0.5, 0.5, -0.4, 0.4, 0.1, 2.0)
        m.box(col, -0.52, 0.52, -0.42, 0.42, 1.95, 2.35)  # branded header
        m.box(_c("#fdfdfd"), -0.3, 0.3, 0.42, 0.44, 2.05, 2.25)
        m.prism(dark, [(-0.32, 1.35), (0.32, 1.35), (0.32, 1.8), (-0.32, 1.8)], 0.4, 0.43)  # screen
        m.box(_c("#8d939c"), -0.35, 0.35, 0.4, 0.62, 1.05, 1.3)  # keypad shelf
        m.box(dark, -0.25, 0.25, 0.62, 0.64, 1.1, 1.2)
        m.box(dark, -0.25, 0.25, 0.4, 0.42, 0.75, 0.85)  # cash slot
        m.box(dark, -0.12, 0.12, 0.4, 0.42, 0.9, 0.96)
        m.prism(col, [(-0.62, 2.35), (0.62, 2.35), (0.55, 2.5), (-0.55, 2.5)], -0.5, 0.5)  # canopy
        return m.parts()


class FireHydrant(_Furniture):
    name = "fire_hydrant"
    variant_names = ["red_yellow_caps", "red_white_caps", "yellow_classic"]
    variant_count = 3
    guide_color = "#d3202e"
    osm_tag = ("emergency", "fire_hydrant")
    density = 0.34
    params = _Furniture._placement_params()

    def slot(self, c):
        return -1.4

    def build(self, params, variant, rng):
        body, cap = [("#d02a2a", "#f2c230"), ("#c8202f", "#f4f1e6"), ("#f0c020", "#d02a2a")][variant % 3]
        body, cap = _c(body), _c(cap)
        m = Model()
        m.cyl(_c("#4a4d55"), 0, 0, 0.2, 0.2, 0, 0.06, n=8)
        m.cyl(body, 0, 0, 0.17, 0.15, 0.06, 0.2, n=8)  # flared base
        m.cyl(body, 0, 0, 0.14, 0.14, 0.2, 0.6, n=8)
        m.cyl(cap, 0, 0, 0.17, 0.17, 0.58, 0.64, n=8)  # collar
        m.blob(cap, (0, 0, 0.64), 0.15, 0.15, 0.12, n=8, rings=3)  # bonnet
        m.cyl(cap, 0, 0, 0.04, 0.04, 0.76, 0.82, n=6)  # operating nut
        for s in (-1, 1):  # side nozzles
            m.tube(body, (s * 0.1, 0, 0.42), (s * 0.3, 0, 0.42), 0.08, n=6)
            m.tube(cap, (s * 0.3, 0, 0.42), (s * 0.34, 0, 0.42), 0.095, n=6)
        m.tube(body, (0, 0.1, 0.34), (0, 0.24, 0.34), 0.11, n=6)  # pumper port
        m.tube(cap, (0, 0.24, 0.34), (0, 0.28, 0.34), 0.125, n=6)
        return m.parts()


class WasteBin(_Furniture):
    name = "waste_bin"
    variant_names = ["steel_mesh_drum", "green_street_bin", "blue_recycling"]
    variant_count = 3
    guide_color = "#4a7c59"
    osm_tag = ("amenity", "waste_basket")
    density = 0.22
    params = _Furniture._placement_params()

    def slot(self, c):
        return 2.8

    def generate(self, shapes_by_asset, seed):
        out = super().generate(shapes_by_asset, seed)
        for i, b in enumerate(shapes_by_asset.get("bench", [])):  # one beside every other bench
            if i % 2:
                continue
            x, y = b.rings[0][0]
            out.append(Shape("point", [[(round(x + 1.6, 2), round(y + 0.3, 2))]], {"angle": float(i * 37 % 360)},
                             f"gen/waste_bin/{b.id}", self.name))
        return out

    def build(self, params, variant, rng):
        m = Model()
        if variant == 0:
            steel, dark = _c("#9aa0a8"), _c("#3b3e46")
            m.cyl(dark, 0, 0, 0.27, 0.27, 0, 0.08, n=10)
            m.cyl(steel, 0, 0, 0.26, 0.3, 0.08, 0.8, n=10)
            for k in range(6):  # band
                a = k * math.pi / 3
                m.box(dark, math.cos(a) * 0.29 - 0.015, math.cos(a) * 0.29 + 0.015, math.sin(a) * 0.29 - 0.015,
                      math.sin(a) * 0.29 + 0.015, 0.1, 0.78)
            m.cyl(dark, 0, 0, 0.32, 0.3, 0.8, 0.86, n=10, bottom=True)
            m.cyl(dark, 0, 0, 0.2, 0.2, 0.86, 0.88, n=10)
        elif variant == 1:
            green, dark = _c("#2f7d4f"), _c("#26443a")
            m.box(dark, -0.3, 0.3, -0.3, 0.3, 0, 0.1)
            m.box(green, -0.28, 0.28, -0.28, 0.28, 0.1, 0.95)
            m.prism(dark, [(-0.32, 0.95), (0.32, 0.95), (0.3, 1.02), (-0.3, 1.02)], -0.32, 0.32)
            m.box(_c("#101418"), -0.17, 0.17, 0.28, 0.3, 0.7, 0.85)  # opening
            m.box(_c("#e8e8e0"), -0.12, 0.12, 0.28, 0.3, 0.35, 0.55)
        else:
            blue, dark = _c("#2b6fb5"), _c("#1d3b60")
            m.cyl(dark, 0, 0, 0.3, 0.3, 0, 0.08, n=12)
            m.cyl(blue, 0, 0, 0.28, 0.3, 0.08, 0.9, n=12)
            m.cyl(dark, 0, 0, 0.33, 0.33, 0.9, 0.97, n=12)
            m.box(_c("#101418"), -0.15, 0.15, 0.27, 0.31, 0.62, 0.77)
            m.box(_c("#f4f1e6"), -0.1, 0.1, 0.29, 0.31, 0.3, 0.5)
        return m.parts()


class BikeRack(_Furniture):
    name = "bike_rack"
    variant_names = ["loop_row", "post_and_ring", "wave_rack"]
    variant_count = 3
    guide_color = "#6b7280"
    osm_tag = ("amenity", "bicycle_parking")
    density = 0.1
    params = _Furniture._placement_params()

    def slot(self, c):
        return -3.2

    def build(self, params, variant, rng):
        m = Model()
        steel = _c("#7c828c")
        if variant == 0:  # inverted U loops
            for i in range(4):
                x = -1.05 + i * 0.7
                p = [(x, 0, 0), (x, 0, 0.62), (x + 0.05, 0, 0.78), (x + 0.2, 0, 0.84), (x + 0.35, 0, 0.78), (x + 0.4, 0, 0.62), (x + 0.4, 0, 0)]
                for a, b in zip(p, p[1:]):
                    m.tube(steel, a, b, 0.025, n=5, caps=False)
            m.box(_c("#4a4d55"), -1.1, 1.3, -0.1, 0.1, 0, 0.02)
        elif variant == 1:  # post and ring
            for i in range(3):
                x = -0.9 + i * 0.9
                m.cyl(_c("#2f3a4a"), x, 0, 0.05, 0.045, 0, 1.0, n=6)
                m.cyl(_c("#2f3a4a"), x, 0, 0.055, 0.0, 1.0, 1.05, n=6)
                ring = [(x + 0.2 * math.cos(a), 0.0, 0.62 + 0.2 * math.sin(a)) for a in [k * math.pi / 3 for k in range(7)]]
                for a, b in zip(ring, ring[1:]):
                    m.tube(steel, a, b, 0.022, n=4, caps=False)
        else:  # wave rack
            pts = [(-1.3 + i * 0.5, 0, 0.8 if i % 2 else 0.1) for i in range(6)]
            for a, b in zip(pts, pts[1:]):
                m.tube(steel, a, b, 0.025, n=5, caps=False)
            for x in (-1.3, 1.2):
                m.box(_c("#4a4d55"), x - 0.1, x + 0.1, -0.1, 0.1, 0, 0.03)
            m.tube(steel, (-1.3, 0, 0.1), (-1.3, 0, 0.0), 0.03, n=4)
        return m.parts()


class BixiStation(_Furniture):
    name = "bixi_station"
    variant_names = ["six_docks", "ten_docks", "kiosk_station"]
    variant_count = 3
    guide_color = "#e03b3b"
    osm_tag = ("amenity", "bicycle_rental")
    density = 0.0
    params = _Furniture._placement_params()

    def generate(self, shapes_by_asset, seed):
        """A station on some corners where a busy street meets another street, laid along the sidewalk."""
        existing = existing_points(shapes_by_asset, self.name)
        out = []
        for j in intersections(shapes_by_asset):
            br = j["branches"]
            if not any(b[2] in BUSY for b in br):
                continue
            key = f"{j['pos'][0]:.0f},{j['pos'][1]:.0f}"
            rng = make_rng(seed, self.name, key)
            if rng.random() > 0.16:
                continue
            # along the busy branch, on its left side, beyond the crossing
            a = next(b for b in br if b[2] in BUSY)
            (dx, dy), w = a[1], a[3]
            nx, ny = -dy, dx
            off = w / 2 + 1.55
            dist = 9.0
            pos = (j["pos"][0] + dx * dist + nx * off, j["pos"][1] + dy * dist + ny * off)
            if near_any(pos, existing, 15.0):
                continue
            existing.append(pos)
            out.append(Shape("point", [[(round(pos[0], 2), round(pos[1], 2))]], {"angle": facing_angle(-nx, -ny)},
                             f"gen/bixi/{key}", self.name))
        return out

    @staticmethod
    def _bike(m, x, y0, rng):
        wheel, frame, tire = _c("#2b2d33"), _c("#cf2a35"), _c("#1b1c20")
        for y in (0.0, 0.9):
            m.tube(tire, (x - 0.03, y0 + y, 0.33), (x + 0.03, y0 + y, 0.33), 0.33, n=8)
            m.tube(wheel, (x - 0.035, y0 + y, 0.33), (x + 0.035, y0 + y, 0.33), 0.12, n=6)
        m.bar(frame, (x, y0, 0.33), (x, y0 + 0.45, 0.75), 0.05)
        m.bar(frame, (x, y0 + 0.45, 0.75), (x, y0 + 0.9, 0.33), 0.05)
        m.bar(frame, (x, y0, 0.33), (x, y0 + 0.9, 0.33), 0.04)
        m.box(_c("#3a3d46"), x - 0.1, x + 0.1, y0 + 0.4, y0 + 0.62, 0.78, 0.84)  # seat
        m.box(_c("#3a3d46"), x - 0.17, x + 0.17, y0 - 0.1, y0 + 0.02, 0.9, 0.93)  # handlebar
        m.box(_c("#b9bdc4"), x - 0.16, x + 0.16, y0 - 0.22, y0 - 0.02, 0.7, 0.88)  # basket

    def build(self, params, variant, rng):
        n = [6, 10, 8][variant % 3]
        nb = [3, 5, 4][variant % 3]
        m = Model()
        dock, dark, red = _c("#8c929c"), _c("#33363e"), _c("#d6313c")
        L = n * 0.75
        x0 = -L / 2
        m.box(_c("#5b606a"), x0 - 0.2, x0 + L + 0.2, -0.35, 0.3, 0, 0.05)  # base rail
        for i in range(n):
            x = x0 + 0.4 + i * 0.75
            m.box(dock, x - 0.1, x + 0.1, -0.15, 0.1, 0.05, 0.95)
            m.box(red, x - 0.1, x + 0.1, -0.16, -0.14, 0.7, 0.95)
            m.box(dark, x - 0.06, x + 0.06, 0.1, 0.12, 0.45, 0.6)
        slots = list(range(n))
        rng2 = make_rng(variant, "bixi")
        rng2.shuffle(slots)
        for i in slots[:nb]:
            self._bike(m, x0 + 0.4 + i * 0.75, 0.2, rng2)
        if variant == 2:  # payment kiosk with a solar roof
            kx = x0 + L + 0.9
            m.box(_c("#5b606a"), kx - 0.45, kx + 0.45, -0.3, 0.3, 0, 0.05)
            m.box(dock, kx - 0.3, kx + 0.3, -0.2, 0.2, 0.05, 1.55)
            m.box(dark, kx - 0.2, kx + 0.2, 0.2, 0.22, 1.0, 1.4)
            m.prism(_c("#2b3a67"), [(kx - 0.6, 1.9), (kx + 0.6, 1.9), (kx + 0.6, 2.0), (kx - 0.6, 2.0)], -0.45, 0.45)
            m.box(dark, kx - 0.04, kx + 0.04, -0.04, 0.04, 1.55, 1.9)
        return m.parts()


class BusStop(_Furniture):
    name = "bus_stop"
    variant_names = ["stm_pole_sign", "pole_with_bench", "glass_shelter"]
    variant_count = 3
    guide_color = "#2b6cb0"
    osm_tag = ("highway", "bus_stop")
    density = 0.0
    params = _Furniture._placement_params()

    def generate(self, shapes_by_asset, seed):
        """A stop every ~230 m along busy streets, alternating sides, at the sidewalk edge."""
        existing = existing_points(shapes_by_asset, self.name)
        out = []
        for r, line, hw, w in road_lines(shapes_by_asset):
            if hw not in BUSY or line.length < 60:
                continue
            rng = make_rng(seed, self.name, r.id)
            side = rng.choice([-1, 1])
            d = 25 + rng.uniform(0, 30)
            i = 0
            while d < line.length - 20:
                x, y, tx, ty = along(line, d, side * (w / 2 + 1.3))
                if not near_any((x, y), existing, 20.0):
                    existing.append((x, y))
                    out.append(Shape("point", [[(round(x, 2), round(y, 2))]],
                                     {"angle": facing_angle(ty * side, -tx * side)},
                                     f"gen/bus_stop/{r.id}/{i}", self.name))
                i += 1
                d += 230 + rng.uniform(-20, 20)
                side = -side
        return out

    def build(self, params, variant, rng):
        m = Model()
        steel, blue, white = _c("#9aa0a8"), _c("#1d5fa8"), _c("#f4f1e6")
        if variant in (0, 1):
            m.cyl(steel, 0, 0, 0.04, 0.04, 0, 2.7, n=6)
            m.prism(white, [(-0.28, 2.25), (0.28, 2.25), (0.28, 2.75), (-0.28, 2.75)], 0.04, 0.07)
            m.prism(blue, [(-0.3, 2.45), (0.3, 2.45), (0.3, 2.78), (-0.3, 2.78)], 0.03, 0.06)
            m.box(_c("#f4f1e6"), -0.2, 0.2, 0.07, 0.09, 2.55, 2.7)  # route number plaque
            m.box(_c("#dfe3e8"), -0.14, 0.14, 0.05, 0.07, 1.6, 2.0)  # timetable
            if variant == 1:
                m.box(_c("#b5763a"), -0.8, 0.8, 0.5, 0.8, 0.45, 0.52)
                m.box(_c("#b5763a"), -0.8, 0.8, 0.78, 0.84, 0.5, 0.95)
                for s in (-0.7, 0.7):
                    m.box(_c("#34343c"), s - 0.04, s + 0.04, 0.5, 0.8, 0, 0.45)
        else:
            glass, frame = _c("#bfe3ef"), _c("#3a4a5c")
            for sx in (-1.3, 1.3):
                for sy in (-0.5, 0.5):
                    m.box(frame, sx - 0.04, sx + 0.04, sy - 0.04, sy + 0.04, 0, 2.4)
            m.prism(frame, [(-1.5, 2.4), (1.5, 2.4), (1.5, 2.5), (-1.5, 2.5)], -0.7, 0.7)
            m.prism(_c("#1d5fa8"), [(-1.5, 2.5), (1.5, 2.5), (1.4, 2.6), (-1.4, 2.6)], -0.7, 0.7)
            m.box(glass, -1.3, 1.3, -0.52, -0.48, 0.3, 2.3)
            for sx in (-1.3, 1.3):
                m.box(glass, sx - 0.01, sx + 0.01, -0.5, 0.5, 0.3, 2.3)
            m.box(_c("#b5763a"), -1.0, 1.0, -0.4, 0.0, 0.45, 0.5)
            m.box(white, -0.5, 0.5, 0.5, 0.54, 1.2, 1.9)
            m.cyl(steel, 1.9, 0.4, 0.04, 0.04, 0, 2.6, n=6)
            m.prism(blue, [(1.6, 2.35), (2.2, 2.35), (2.2, 2.8), (1.6, 2.8)], 0.38, 0.42)
        return m.parts()


class StopSign(_Furniture):
    name = "stop_sign"
    variant_names = ["arret_plain", "arret_street_blade", "arret_all_way"]
    variant_count = 3
    guide_color = "#d3202e"
    osm_tag = ("highway", "stop")
    density = 0.0
    params = _Furniture._placement_params()

    def generate(self, shapes_by_asset, seed):
        """A sign on each approach of a residential street meeting another street at a junction."""
        existing = existing_points(shapes_by_asset, self.name)
        out = []
        for j in intersections(shapes_by_asset):
            br = j["branches"]
            px, py = j["pos"]
            key = f"{px:.0f},{py:.0f}"
            for i, a in enumerate(br):
                if a[2] not in ("residential", "living_street", "unclassified"):
                    continue
                b = br[(i + 1) % len(br)]
                theta = (b[0] - a[0]) % (2 * math.pi)
                if theta < 0.35 or theta > math.pi * 0.98:
                    continue
                if make_rng(seed, self.name, key, i).random() < 0.12:
                    continue
                (dx, dy), w = a[1], a[3]
                nx, ny = -dy, dx
                pos = (px + dx * (b[3] / 2 + 3.2) + nx * (w / 2 + 0.9), py + dy * (b[3] / 2 + 3.2) + ny * (w / 2 + 0.9))
                if near_any(pos, existing, 6.0):
                    continue
                existing.append(pos)
                out.append(Shape("point", [[(round(pos[0], 2), round(pos[1], 2))]], {"angle": facing_angle(dx, dy)},
                                 f"gen/stop_sign/{key}/{i}", self.name))
        return out

    def build(self, params, variant, rng):
        m = Model()
        pole, red, white = _c("#8f959e"), _c("#cf2231"), _c("#fbf8ee")
        m.box(pole, -0.03, 0.03, -0.03, 0.03, 0, 2.5)
        zc = 2.15
        oct_pts = [(0.37 * math.cos(math.pi / 8 + k * math.pi / 4), zc + 0.37 * math.sin(math.pi / 8 + k * math.pi / 4)) for k in range(8)]
        m.prism(white, oct_pts, 0.04, 0.06)
        inner = [(0.33 * math.cos(math.pi / 8 + k * math.pi / 4), zc + 0.33 * math.sin(math.pi / 8 + k * math.pi / 4)) for k in range(8)]
        m.prism(red, inner, 0.06, 0.075)
        m.box(white, -0.24, 0.24, 0.075, 0.085, zc - 0.045, zc + 0.045)  # ARRÊT
        if variant == 1:  # street-name blade above
            m.box(_c("#1d5fa8"), -0.55, 0.55, -0.02, 0.02, 2.62, 2.8)
            m.box(white, -0.45, 0.45, 0.02, 0.025, 2.68, 2.74)
        elif variant == 2:  # "tous les sens" plate below
            m.box(white, -0.28, 0.28, 0.04, 0.055, 1.62, 1.8)
            m.box(red, -0.22, 0.22, 0.055, 0.065, 1.68, 1.74)
        return m.parts()
