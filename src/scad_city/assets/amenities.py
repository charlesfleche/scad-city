"""Small amenities and landmarks: drinking fountains, decorative fountains, EV chargers, recycling
stations, phone booths, bike repair stations, flagpoles, radio masts, storage tanks, artworks and
information panels. All instanced, front on +Y, base at z = 0."""

from __future__ import annotations

import math

from ..mesh import Model
from .base import Param
from .props import Prop, c, placement

DARK, STEEL, WHITE = "#2a2a2e", "#8f959e", "#f4f1e6"


def _num(tags, key, lo, hi, default):
    try:
        v = float(str(tags.get(key, "")).split()[0].replace("m", "").replace(",", "."))
        return min(hi, max(lo, v))
    except (ValueError, IndexError):
        return default


class DrinkingFountain(Prop):
    name = "drinking_fountain"
    variant_names = ["pedestal_bubbler", "stone_basin_tap", "bottle_filler_blue"]
    variant_count = 3
    guide_color = "#4aa3d8"
    TAGS = {"amenity": {"drinking_water"}}

    def build(self, params, variant, rng):
        m = Model()
        if variant == 0:
            m.cyl(c("#6f8a7a"), 0, 0, 0.2, 0.17, 0, 0.85, n=8)
            m.box(c(STEEL), -0.28, 0.28, -0.22, 0.22, 0.85, 0.97)
            m.box(c("#1f2227"), -0.2, 0.2, -0.15, 0.15, 0.95, 0.99)
            m.cyl(c("#cfd6dd"), 0.0, 0.1, 0.03, 0.03, 0.97, 1.12, n=5)
            m.cyl(c("#3f78c8"), 0.0, -0.18, 0.05, 0.05, 0.9, 0.95, n=6)
        elif variant == 1:
            m.box(c("#b9b4a6"), -0.22, 0.22, -0.22, 0.22, 0, 0.9)
            m.box(c("#cfc9b9"), -0.3, 0.3, -0.3, 0.3, 0.9, 1.0)
            m.box(c("#4aa3d8"), -0.2, 0.2, -0.2, 0.2, 0.99, 1.0)
            m.tube(c("#a8734a"), (0, -0.15, 1.0), (0, -0.15, 1.2), 0.04, n=5)
            m.tube(c("#a8734a"), (0, -0.15, 1.2), (0, 0.05, 1.18), 0.04, n=5)
        else:
            m.box(c("#3f78c8"), -0.22, 0.22, -0.18, 0.18, 0, 1.4)
            m.box(c(WHITE), -0.16, 0.16, 0.18, 0.2, 1.0, 1.25)
            m.box(c(STEEL), -0.2, 0.2, 0.18, 0.4, 0.7, 0.78)  # drip tray
            m.tube(c("#cfd6dd"), (0, 0.18, 0.95), (0, 0.32, 0.9), 0.03, n=5)
            m.box(c("#4aa3d8"), -0.12, 0.12, 0.2, 0.22, 0.45, 0.6)
        return m.parts()


class Fountain(Prop):
    name = "fountain"
    variant_names = ["tiered_basin", "jet_pool", "low_stone_bowl"]
    variant_count = 3
    guide_color = "#4aa3d8"
    guide_radius = 1.6
    TAGS = {"amenity": {"fountain"}}

    def build(self, params, variant, rng):
        m = Model()
        stone, water = c("#cfc9b9"), c("#5bbfe8")
        if variant == 0:
            m.cyl(stone, 0, 0, 1.9, 1.9, 0, 0.55, n=12)
            m.cyl(water, 0, 0, 1.75, 1.75, 0.5, 0.58, n=12)
            m.cyl(stone, 0, 0, 0.28, 0.2, 0.55, 1.6, n=8)
            m.cyl(stone, 0, 0, 0.9, 0.9, 1.5, 1.7, n=10)
            m.cyl(water, 0, 0, 0.8, 0.8, 1.7, 1.75, n=10)
            m.cyl(stone, 0, 0, 0.12, 0.09, 1.7, 2.3, n=6)
            m.blob(c("#bfe6f8"), (0, 0, 2.55), 0.18, 0.18, 0.4, n=6, rings=3)
        elif variant == 1:
            m.cyl(stone, 0, 0, 1.7, 1.7, 0, 0.35, n=12)
            m.cyl(water, 0, 0, 1.55, 1.55, 0.3, 0.38, n=12)
            for k in range(5):
                a = k * 1.26
                h = 0.9 + 0.35 * (k % 3)
                m.blob(c("#bfe6f8"), (math.cos(a) * 0.9, math.sin(a) * 0.9, 0.38 + h / 2), 0.07, 0.07, h / 2, n=5, rings=3)
            m.blob(c("#bfe6f8"), (0, 0, 1.5), 0.1, 0.1, 1.1, n=6, rings=3)
        else:
            m.cyl(stone, 0, 0, 0.9, 0.6, 0, 0.7, n=10)
            m.cyl(water, 0, 0, 0.8, 0.8, 0.66, 0.72, n=10)
            m.cyl(stone, 0, 0, 0.14, 0.1, 0.7, 1.3, n=6)
            m.blob(c("#bfe6f8"), (0, 0, 1.45), 0.12, 0.12, 0.2, n=6, rings=3)
        return m.parts()


class ChargingStation(Prop):
    name = "charging_station"
    variant_names = ["pedestal_green", "pedestal_blue", "solar_canopy_stall"]
    variant_count = 3
    guide_color = "#38b45a"
    TAGS = {"amenity": {"charging_station"}}

    def build(self, params, variant, rng):
        m = Model()
        if variant < 2:
            col = c(("#38b45a", "#3f78c8")[variant])
            m.box(c("#dcd7ca"), -0.3, 0.3, -0.2, 0.2, 0, 0.12)
            m.box(c(WHITE), -0.22, 0.22, -0.15, 0.15, 0.12, 1.5)
            m.box(col, -0.22, 0.22, 0.15, 0.17, 0.12, 1.5)
            m.box(c("#1f2227"), -0.14, 0.14, 0.17, 0.19, 0.95, 1.3)  # screen
            m.box(c("#8bd8a0"), -0.1, 0.1, 0.19, 0.2, 1.0, 1.2)
            m.cyl(c(DARK), 0.25, 0.05, 0.05, 0.05, 0.9, 1.0, n=6)
            m.tube(c(DARK), (0.25, 0.05, 0.95), (0.35, 0.15, 0.4), 0.035, n=4)
            m.box(col, -0.1, 0.1, -0.16, -0.15, 1.35, 1.45)
        else:  # parking stall with a small solar canopy
            for sx in (-1.3, 1.3):
                m.bar(c(STEEL), (sx, -1.2, 0), (sx, -1.2, 2.6), 0.14, 0.14)
            m.solid(c("#2f4a7a"), [(-1.7, -1.6, 2.6), (1.7, -1.6, 2.6), (1.7, 1.4, 2.9), (-1.7, 1.4, 2.9),
                                  (-1.7, -1.6, 2.5), (1.7, -1.6, 2.5), (1.7, 1.4, 2.8), (-1.7, 1.4, 2.8)],
                    [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 3, 7, 4]])
            m.box(c(WHITE), -0.2, 0.2, -1.1, -0.9, 0, 1.3)
            m.box(c("#38b45a"), -0.2, 0.2, -0.9, -0.88, 0.5, 1.3)
            m.box(c("#f4f1e6"), -1.2, -1.1, -1.4, 1.2, 0.0, 0.02)
            m.box(c("#f4f1e6"), 1.1, 1.2, -1.4, 1.2, 0.0, 0.02)
        return m.parts()


class RecyclingStation(Prop):
    name = "recycling_station"
    variant_names = ["three_bin_row", "green_igloo", "blue_container", "green_dumpster"]
    variant_count = 4
    guide_color = "#3f78c8"
    guide_radius = 1.2
    TAGS = {"amenity": {"recycling", "waste_disposal"}}

    def variant_for(self, tags):
        if tags.get("amenity") == "waste_disposal":
            return "green_dumpster"
        return None

    def build(self, params, variant, rng):
        m = Model()
        if variant == 0:
            for k, col in enumerate(("#3f78c8", "#38b45a", "#2a2a2e")):
                x = (k - 1) * 0.85
                m.box(c(col), x - 0.38, x + 0.38, -0.3, 0.3, 0.1, 1.0)
                m.box(c(col), x - 0.4, x + 0.4, -0.32, 0.32, 1.0, 1.06)
                m.box(c("#1f2227"), x - 0.2, x + 0.2, 0.3, 0.32, 0.8, 0.88)
                m.box(c(WHITE), x - 0.15, x + 0.15, 0.3, 0.32, 0.4, 0.6)
                for wx in (-0.3, 0.3):
                    m.cyl(c(DARK), x + wx, -0.2, 0.08, 0.08, 0.0, 0.16, n=5)
        elif variant == 1:
            m.cyl(c("#3fa66b"), 0, 0, 0.95, 0.95, 0, 0.9, n=10)
            m.blob(c("#3fa66b"), (0, 0, 0.9), 0.95, 0.95, 0.6, n=10, rings=3)
            m.box(c("#1f2227"), -0.25, 0.25, 0.9, 1.0, 0.5, 0.75)
            m.cyl(c(WHITE), 0, 0, 0.12, 0.12, 1.45, 1.55, n=6)
        elif variant == 2:
            m.box(c("#3f78c8"), -0.9, 0.9, -0.6, 0.6, 0.1, 1.5)
            m.box(c("#2f5fa0"), -1.0, 1.0, -0.7, 0.7, 1.5, 1.6)
            m.box(c("#1f2227"), -0.3, 0.3, 0.6, 0.62, 1.0, 1.2)
            m.box(c(WHITE), -0.5, 0.5, 0.6, 0.62, 0.45, 0.8)
            for sx in (-0.7, 0.7):
                m.box(c(DARK), sx - 0.1, sx + 0.1, -0.6, 0.6, 0.0, 0.1)
        else:
            m.box(c("#2f7a57"), -1.2, 1.2, -0.8, 0.8, 0.25, 1.35)
            m.prism(c("#25644a"), [(-1.25, 1.35), (1.25, 1.35), (1.2, 1.5), (-1.2, 1.5)], -0.85, 0.85)
            for sx in (-1.0, 1.0):
                m.box(c(DARK), sx - 0.1, sx + 0.1, -0.7, 0.7, 0.0, 0.25)
            m.box(c("#f4f1e6"), -0.5, 0.5, 0.8, 0.82, 0.8, 1.1)
        return m.parts()


class Telephone(Prop):
    name = "telephone"
    variant_names = ["glass_booth", "pillar_phone"]
    variant_count = 2
    guide_color = "#3f78c8"
    TAGS = {"amenity": {"telephone"}}

    def build(self, params, variant, rng):
        m = Model()
        if variant == 0:
            m.box(c("#3f78c8"), -0.5, 0.5, -0.5, 0.5, 0.0, 0.1)
            for sx, sy in ((-0.48, -0.48), (0.48, -0.48), (0.48, 0.48), (-0.48, 0.48)):
                m.bar(c("#3f78c8"), (sx, sy, 0.1), (sx, sy, 2.3), 0.07, 0.07)
            for (x0, x1, y0, y1) in ((-0.5, 0.5, -0.5, -0.47), (-0.5, -0.47, -0.5, 0.5), (0.47, 0.5, -0.5, 0.5)):
                m.box(c("#bfe6f8"), x0, x1, y0, y1, 0.9, 2.2)
                m.box(c("#3f78c8"), x0, x1, y0, y1, 0.1, 0.9)
            m.box(c("#3f78c8"), -0.55, 0.55, -0.55, 0.55, 2.3, 2.45)
            m.box(c(WHITE), -0.3, 0.3, 0.52, 0.54, 2.32, 2.42)
            m.box(c(DARK), -0.2, 0.2, -0.47, -0.3, 1.2, 1.5)
        else:
            m.box(c("#3f78c8"), -0.2, 0.2, -0.15, 0.15, 0, 1.6)
            m.box(c("#cfd6dd"), -0.3, 0.3, -0.25, 0.25, 1.6, 1.7)
            m.box(c(DARK), -0.14, 0.14, 0.15, 0.2, 1.0, 1.3)
            m.box(c(WHITE), -0.14, 0.14, 0.15, 0.18, 1.4, 1.55)
        return m.parts()


class BikeRepairStation(Prop):
    name = "bike_repair_station"
    variant_names = ["tool_post_orange", "tool_post_blue"]
    variant_count = 2
    guide_color = "#f08a2c"
    TAGS = {"amenity": {"bicycle_repair_station"}}

    def build(self, params, variant, rng):
        m = Model()
        col = c(("#f08a2c", "#3f78c8")[variant])
        m.box(c(DARK), -0.25, 0.25, -0.2, 0.2, 0, 0.08)
        m.box(col, -0.09, 0.09, -0.09, 0.09, 0.08, 1.4)
        m.bar(col, (0, 0, 1.4), (0, 0, 1.45), 0.4, 0.1)
        m.bar(c(STEEL), (0.0, 0.0, 1.25), (0.0, 0.1, 1.6), 0.05, 0.05)  # hanging hook / pump handle
        m.cyl(c(STEEL), 0.2, 0.0, 0.04, 0.04, 0.4, 0.95, n=6)  # pump
        m.box(c(DARK), 0.16, 0.24, -0.04, 0.04, 0.95, 1.0)
        for k, zc in enumerate((1.0, 0.8)):
            m.box(c(STEEL), -0.2, -0.09, -0.04, 0.04, zc, zc + 0.05)  # tools
            m.tube(c(DARK), (-0.16, 0.0, zc), (-0.16, 0.12, zc - 0.2), 0.015, n=4)
        m.box(c(WHITE), -0.07, 0.07, 0.09, 0.1, 1.1, 1.3)
        return m.parts()


class Flagpole(Prop):
    name = "flagpole"
    variant_names = ["canadian_flag", "quebec_flag", "banner_pennant"]
    variant_count = 3
    guide_color = "#e5392f"
    TAGS = {"man_made": {"flagpole"}}

    def build(self, params, variant, rng):
        m = Model()
        H = 9.0
        m.cyl(c("#cfc9b9"), 0, 0, 0.3, 0.3, 0, 0.15, n=8, bottom=True)
        m.cyl(c("#e6e9ed"), 0, 0, 0.08, 0.05, 0.15, H, n=8)
        m.blob(c("#e8b030"), (0, 0, H + 0.1), 0.09, n=6, rings=3)
        zt = H - 0.3
        fw, fh = 1.9, 1.0
        # flag in two bent panels (wave) along +Y
        for k in range(2):
            y0, y1 = 0.05 + k * fw / 2, 0.05 + (k + 1) * fw / 2
            xo0, xo1 = 0.1 * math.sin(k * 2.0), 0.1 * math.sin((k + 1) * 2.0)
            if variant == 0:  # red | white | red with a leaf
                cols = ["#d52b1e", "#f4f1e6", "#d52b1e"]
            elif variant == 1:
                cols = ["#2f6fc8"]
            else:
                cols = ["#e8b030"]
            if variant == 0:
                third = fw / 3  # three vertical bands along Y
                for j, col in enumerate(cols):
                    ya, yb = max(y0, 0.05 + j * third), min(y1, 0.05 + (j + 1) * third)
                    if yb > ya:
                        m.box(c(col), xo0 - 0.015, xo1 + 0.015, ya, yb, zt - fh, zt)
            else:
                m.box(c(cols[0]), xo0 - 0.015, xo1 + 0.015, y0, y1, zt - fh, zt)
        if variant == 0:
            m.box(c("#d52b1e"), -0.03, 0.03, 0.05 + 0.65, 0.05 + 1.25, zt - 0.68, zt - 0.32)  # leaf
            m.box(c("#d52b1e"), -0.03, 0.03, 0.05 + 0.9, 0.05 + 1.0, zt - 0.8, zt - 0.68)
        elif variant == 1:
            m.box(c(WHITE), -0.03, 0.03, 0.05 + 0.88, 0.05 + 1.0, zt - fh, zt)  # white cross
            m.box(c(WHITE), -0.03, 0.03, 0.05, 0.05 + fw, zt - 0.56, zt - 0.44)
            for dy, dz in ((0.4, 0.28), (1.45, 0.28), (0.4, 0.72), (1.45, 0.72)):
                m.box(c(WHITE), -0.03, 0.03, 0.05 + dy - 0.07, 0.05 + dy + 0.07, zt - dz - 0.07, zt - dz + 0.07)
        return m.parts()


class RadioMast(Prop):
    name = "radio_mast"
    variant_names = ["lattice_mast", "cell_monopole", "guyed_mast"]
    variant_count = 3
    guide_color = "#8f959e"
    guide_radius = 1.5
    TAGS = {"man_made": {"mast", "antenna", "communications_tower"}}
    params = placement()

    def osm_params(self, tags):
        h = _num(tags, "height", 6, 80, 0)
        return {"scale": round(max(0.5, min(3.0, h / 18.0)), 2)} if h else {}

    def build(self, params, variant, rng):
        m = Model()
        steel, ins, red = c("#aab4bc"), c("#7d8790"), c("#e5392f")
        H = 18.0
        if variant == 0:
            r0, r1 = 0.8, 0.3
            for k in range(6):
                z0, z1 = k * H / 6, (k + 1) * H / 6
                ra, rb = r0 + (r1 - r0) * k / 6, r0 + (r1 - r0) * (k + 1) / 6
                a = [(sx * ra, sy * ra, z0) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                b = [(sx * rb, sy * rb, z1) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                for q in range(4):
                    m.bar(steel, a[q], b[q], 0.1, 0.1)
                    m.bar(ins, b[q], b[(q + 1) % 4], 0.07, 0.07)
                    m.bar(ins, a[q], b[(q + 1) % 4], 0.06, 0.06)
            m.bar(steel, (0, 0, H), (0, 0, H + 3), 0.08, 0.08)
            m.blob(red, (0, 0, H + 3.2), 0.12, n=6, rings=3)
        elif variant == 1:
            m.cyl(c("#c9ced3"), 0, 0, 0.4, 0.2, 0, H, n=8)
            for k in range(3):
                a = k * 2.094
                m.box(c(WHITE), math.cos(a) * 0.6 - 0.2, math.cos(a) * 0.6 + 0.2, math.sin(a) * 0.6 - 0.05,
                      math.sin(a) * 0.6 + 0.05, H - 2.6, H - 0.2)
            m.cyl(c(STEEL), 0, 0, 0.5, 0.5, H - 3.0, H - 2.9, n=6)
        else:
            m.cyl(steel, 0, 0, 0.12, 0.08, 0, H + 2, n=6)
            for z in (6.0, 12.0, 17.0):
                m.bar(ins, (-0.6, 0, z), (0.6, 0, z), 0.06, 0.06)
                m.bar(ins, (0, -0.6, z), (0, 0.6, z), 0.06, 0.06)
            for k in range(3):
                a = k * 2.094 + 0.5
                m.tube(c("#2a2a2e"), (0, 0, 17.0), (math.cos(a) * 9, math.sin(a) * 9, 0.1), 0.025, n=4)
            m.blob(red, (0, 0, H + 2.2), 0.12, n=6, rings=3)
        return m.parts()


class StorageTank(Prop):
    name = "storage_tank"
    variant_names = ["white_vertical_tank", "green_vertical_tank", "spherical_tank"]
    variant_count = 3
    guide_color = "#cfd6dd"
    guide_radius = 3.0
    TAGS = {"man_made": {"storage_tank", "silo", "tank"}}
    params = placement()

    def osm_params(self, tags):
        d = _num(tags, "diameter", 2, 40, 0)
        return {"scale": round(max(0.5, min(3.0, d / 6.0)), 2)} if d else {}

    def match(self, tags):
        return tags.get("man_made") in self.TAGS["man_made"] and not tags.get("building")

    def build(self, params, variant, rng):
        m = Model()
        if variant == 2:
            for k in range(4):
                a = k * math.pi / 2 + 0.4
                m.bar(c("#8f959e"), (math.cos(a) * 2.0, math.sin(a) * 2.0, 0), (math.cos(a) * 1.4, math.sin(a) * 1.4, 2.4), 0.2, 0.2)
            m.blob(c("#e8e4d6"), (0, 0, 4.4), 3.2, 3.2, 3.2, n=12, rings=6)
            m.cyl(c("#8f959e"), 0, 0, 0.08, 0.08, 0.0, 1.5, n=5)
            m.bar(c("#8f959e"), (2.7, 0, 3.0), (2.7, 0, 7.0), 0.1, 0.1)
            m.bar(c("#8f959e"), (2.7, 0, 5.0), (0.0, 0.0, 7.4), 0.07, 0.07)
            return m.parts()
        body = c(("#e8e4d6", "#6fa68a")[variant])
        m.cyl(c("#8f959e"), 0, 0, 3.15, 3.15, 0, 0.3, n=14, bottom=True)
        m.cyl(body, 0, 0, 3.0, 3.0, 0.3, 6.5, n=14)
        for z in (2.3, 4.4):
            m.cyl(c("#cfc9b9") if variant == 0 else c("#59907a"), 0, 0, 3.04, 3.04, z, z + 0.14, n=14)
        m.cyl(c("#cfd6dd"), 0, 0, 3.1, 0.3, 6.5, 7.3, n=14)
        m.cyl(c("#8f959e"), 0, 0, 0.3, 0.3, 7.3, 7.5, n=6)
        m.bar(c("#2a2a2e"), (3.0, 0.0, 0.5), (3.0, 0.0, 6.4), 0.1, 0.1)  # ladder rail
        m.bar(c("#2a2a2e"), (3.2, 0.0, 0.5), (3.2, 0.0, 6.4), 0.1, 0.1)
        for k in range(8):
            m.bar(c("#2a2a2e"), (3.0, 0, 0.9 + k * 0.7), (3.2, 0, 0.9 + k * 0.7), 0.06, 0.06)
        return m.parts()


class Artwork(Prop):
    name = "artwork"
    variant_names = ["steel_loops_blue", "painted_totem", "stacked_cubes", "bronze_figure_on_plinth"]
    variant_count = 4
    guide_color = "#e0703a"
    guide_radius = 1.4
    TAGS = {"tourism": {"artwork"}}

    def variant_for(self, tags):
        t = tags.get("artwork_type", "")
        return {"statue": "bronze_figure_on_plinth", "sculpture": "steel_loops_blue", "mural": "painted_totem"}.get(t)

    def build(self, params, variant, rng):
        m = Model()
        pal = ["#e5453b", "#f2c230", "#3f78c8", "#38b45a", "#e0703a", "#b78be6"]
        if variant == 0:  # intersecting loops (cf. 'Sublime', blue steel)
            m.cyl(c("#8f959e"), 0, 0, 0.9, 0.9, 0, 0.25, n=8)
            for k in range(3):
                a = k * math.pi / 3
                n = 12
                pts = [(math.cos(a) * 1.0 * math.cos(t) , math.sin(a) * 1.0 * math.cos(t), 1.6 + 1.1 * math.sin(t))
                       for t in [2 * math.pi * i / n for i in range(n + 1)]]
                for p, q in zip(pts, pts[1:]):
                    m.tube(c("#3f78c8" if k != 1 else "#2f5fa0"), p, q, 0.1, n=4)
        elif variant == 1:  # carved & painted totem of stacked shapes
            m.cyl(c("#8a6845"), 0, 0, 0.55, 0.5, 0, 0.3, n=8)
            for k in range(5):
                col = c(pal[(k * 2) % 6])
                z0 = 0.3 + k * 0.7
                if k % 2:
                    m.cyl(col, 0, 0, 0.42, 0.42, z0, z0 + 0.65, n=8)
                else:
                    m.box(col, -0.45, 0.45, -0.38, 0.38, z0, z0 + 0.65)
            m.blob(c("#f2c230"), (0, 0, 4.2), 0.4, 0.4, 0.4, n=8, rings=4)
            m.box(c("#e5453b"), -0.9, 0.9, -0.05, 0.05, 2.4, 2.8)
        elif variant == 2:
            m.box(c("#bdb9ae"), -1.0, 1.0, -1.0, 1.0, 0, 0.25)
            for k, (x, y, s, z) in enumerate(((-0.3, -0.2, 0.7, 0.25), (0.35, 0.1, 0.55, 0.25), (-0.1, 0.0, 0.6, 0.95),
                                              (0.1, -0.15, 0.45, 1.55), (-0.15, 0.1, 0.32, 2.0))):
                m.box(c(pal[k]), x - s / 2, x + s / 2, y - s / 2, y + s / 2, z, z + s)
        else:
            m.box(c("#a9a598"), -0.5, 0.5, -0.5, 0.5, 0, 1.2)
            m.box(c("#cfc9b9"), -0.58, 0.58, -0.58, 0.58, 1.2, 1.3)
            br = c("#8a6a3a")
            m.cyl(br, -0.12, 0, 0.12, 0.1, 1.3, 2.2, n=6)
            m.cyl(br, 0.12, 0, 0.12, 0.1, 1.3, 2.2, n=6)
            m.blob(br, (0, 0, 2.45), 0.3, 0.2, 0.4, n=8, rings=3)
            m.blob(br, (0, 0, 3.05), 0.17, 0.17, 0.2, n=8, rings=3)
            m.bar(br, (-0.3, 0, 2.6), (-0.7, 0.2, 2.1), 0.1, 0.1)
            m.bar(br, (0.3, 0, 2.6), (0.55, 0.3, 3.3), 0.1, 0.1)
        return m.parts()


class InfoPanel(Prop):
    name = "info_panel"
    variant_names = ["map_board", "totem_pillar", "guidepost_arrows"]
    variant_count = 3
    guide_color = "#2f7a57"
    TAGS = {"tourism": {"information"}}

    def variant_for(self, tags):
        return {"board": "map_board", "map": "map_board", "guidepost": "guidepost_arrows", "office": "totem_pillar",
                "terminal": "totem_pillar"}.get(tags.get("information"))

    def build(self, params, variant, rng):
        m = Model()
        if variant == 0:
            wood = c("#8a6845")
            for sx in (-0.55, 0.55):
                m.bar(wood, (sx, 0, 0), (sx, 0, 1.7), 0.12, 0.12)
            m.box(wood, -0.7, 0.7, -0.07, 0.07, 1.0, 1.9)
            m.prism(c("#6d5238"), [(-0.78, 1.9), (0.78, 1.9), (0.0, 2.2)], -0.09, 0.09)
            m.box(c("#f4efdc"), -0.6, 0.6, 0.07, 0.09, 1.08, 1.82)
            m.box(c("#8fd16a"), -0.5, -0.05, 0.09, 0.1, 1.2, 1.7)
            m.box(c("#4aa3d8"), 0.05, 0.5, 0.09, 0.1, 1.2, 1.5)
            m.box(c("#e5453b"), 0.05, 0.5, 0.09, 0.1, 1.55, 1.7)
        elif variant == 1:
            m.box(c("#2f7a57"), -0.35, 0.35, -0.2, 0.2, 0, 2.1)
            m.box(c("#cfc9b9"), -0.4, 0.4, -0.25, 0.25, 2.1, 2.2)
            m.box(c(WHITE), -0.26, 0.26, 0.2, 0.22, 0.9, 1.9)
            m.box(c("#f2c230"), -0.26, 0.26, 0.2, 0.22, 1.9, 2.0)
            m.tube(c("#f2c230"), (0, 0.22, 1.45), (0, 0.23, 1.45), 0.18, n=8)  # 'i' badge
            m.box(c("#2f7a57"), -0.03, 0.03, 0.23, 0.24, 1.3, 1.55)
        else:
            m.cyl(c("#8a6845"), 0, 0, 0.09, 0.09, 0, 2.6, n=6)
            for k, (col, ang) in enumerate((("#2f7a57", 0.0), ("#e5453b", 1.6), ("#3f78c8", -1.2))):
                z0 = 2.3 - k * 0.38
                a = ang
                m.bar(c(col), (0, 0, z0), (math.cos(a) * 0.9, math.sin(a) * 0.9, z0 + 0.05), 0.14, 0.26)
                m.bar(c(col), (math.cos(a) * 0.9, math.sin(a) * 0.9, z0 + 0.05), (math.cos(a) * 1.1, math.sin(a) * 1.1, z0 + 0.05), 0.04, 0.2)
        return m.parts()
