"""Railway props: level crossings (crossbuck + flashers + barrier arms), buffer stops and signals.

Crossings are oriented along the street that crosses the tracks (local Y = street direction, local X =
across the street). Buffer stops sit at the end of a track and look back along it; signals stand on the
right of the track and face the oncoming trains.
"""

from __future__ import annotations

import math

from ..mesh import Model
from ..util import make_rng
from .base import Shape
from .props import Prop, c, nearest_line, node_way_dirs, rail_index, road_index
from .road import PATHS, WIDTHS
from .street_util import facing_angle

BED = 0.16  # top of the ballast layer (railway.py)


class LevelCrossing(Prop):
    name = "level_crossing"
    variant_names = ["barrier_gates", "crossbuck_flashers", "pedestrian_gate"]
    variant_count = 3
    guide_color = "#d33a2c"
    guide_radius = 1.5
    TAGS = {"railway": {"level_crossing", "crossing", "railway_crossing"}}

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        if not out:
            return []
        s = out[0]
        x, y = s.rings[0][0]
        tags = el.get("tags", {})
        near = nearest_line(road_index(osm, proj), x, y, 6.0, prefer_wide=False)
        if near is not None:
            line, hw, w, wt, dist, d, side, _ = near
            ped = hw in PATHS or tags.get("railway") == "crossing"
            s.params["angle"] = facing_angle(*d)
            s.params["variant"] = "pedestrian_gate" if ped else ("crossbuck_flashers" if hw in ("service", "track") else "barrier_gates")
        else:
            rn = nearest_line(rail_index(osm, proj), x, y, 6.0)
            if rn is not None:
                d = rn[5]
                s.params["angle"] = facing_angle(-d[1], d[0])
            s.params["variant"] = "pedestrian_gate" if tags.get("railway") == "crossing" else "crossbuck_flashers"
        return [s]

    def build(self, params, variant, rng):
        m = Model()
        white, red, dark = c("#f4f1e6"), c("#e5392f"), c("#2a2a2e")
        half = (4.6, 3.1, 1.9)[variant]
        for side, x in ((1, half), (-1, -half)):
            face = side  # the sign on the right-hand side faces the oncoming traffic
            m.cyl(dark, x, 0, 0.2, 0.2, 0, 0.1, n=6, bottom=True)
            m.cyl(c("#d9d9d2"), x, 0, 0.09, 0.08, 0.1, 3.4 if variant != 2 else 2.4, n=8)
            yy = 0.12 * face
            zc = 2.9 if variant != 2 else 2.0
            for sgn in (-1, 1):  # crossbuck arms
                m.bar(white, (x - 0.65, yy, zc - 0.5 * sgn), (x + 0.65, yy, zc + 0.5 * sgn), 0.22, 0.05)
            m.box(red, x - 0.08, x + 0.08, yy + (0 if face > 0 else -0.06), yy + (0.06 if face > 0 else 0), zc - 0.1, zc + 0.1)
            # flasher bar
            fy = 0.0
            m.box(dark, x - 0.6, x + 0.6, -0.12, 0.12, zc - 1.2, zc - 0.82)
            for dx in (-0.3, 0.3):
                m.tube(red, (x + dx, 0.12 * face, zc - 1.01), (x + dx, 0.2 * face, zc - 1.01), 0.13, n=8)
                m.tube(red, (x + dx, -0.12 * face, zc - 1.01), (x + dx, -0.2 * face, zc - 1.01), 0.13, n=8)
            if variant == 0:  # barrier arm raised + bell
                m.box(dark, x - 0.15, x + 0.15, -0.15, 0.15, 0.7, 1.4)
                m.cyl(c("#e8b030"), x, 0.2 * face, 0.14, 0.14, 1.9, 2.0, n=6)
            elif variant == 2:
                m.box(white, x - 0.2, x + 0.2, 0.1 * face - 0.02, 0.1 * face + 0.02, 1.1, 1.5)
        if variant == 0:  # arms: raised barrier arms (tilted ~80 degrees outward) on each side
            for side, x in ((1, half), (-1, -half)):
                for k in range(8):
                    t0, t1 = k / 8, (k + 1) / 8
                    top = 3.6
                    p0 = (x - side * 0.35 * t0, -0.35, 1.2 + top * t0)
                    p1 = (x - side * 0.35 * t1, -0.35, 1.2 + top * t1)
                    m.bar(red if k % 2 == 0 else white, p0, p1, 0.08, 0.08)
        return m.parts()


class BufferStop(Prop):
    name = "buffer_stop"
    variant_names = ["red_beam_buffer", "sleeper_stop", "concrete_block_stop"]
    variant_count = 3
    guide_color = "#a8352a"
    guide_radius = 1.0
    TAGS = {"railway": {"buffer_stop"}}

    def facing(self, el, osm, proj, x, y):
        for w, k, d, pts in node_way_dirs(osm, proj, el, keys=("railway",)):
            # looks back along the track: at the last node the track direction points into the stop
            return (-d[0], -d[1]) if k == len(pts) - 1 else (d[0], d[1])
        return None

    def build(self, params, variant, rng):
        m = Model()
        z0 = BED
        if variant == 0:
            for sx in (-0.7, 0.7):
                m.box(c("#6b7078"), sx - 0.1, sx + 0.1, -0.5, 0.1, z0, z0 + 0.5)
            m.box(c("#d33a2c"), -1.2, 1.2, -0.1, 0.2, z0 + 0.5, z0 + 1.1)
            for sx in (-0.7, 0.7):
                m.tube(c("#2a2a2e"), (sx, 0.2, z0 + 0.8), (sx, 0.45, z0 + 0.8), 0.17, n=8)
            m.box(c("#f4f1e6"), -1.0, 1.0, 0.2, 0.22, z0 + 0.85, z0 + 0.95)
        elif variant == 1:
            for k in range(3):
                m.box(c("#6d5238"), -1.2, 1.2, -0.3 - k * 0.3, -0.05 - k * 0.3, z0 + k * 0.28, z0 + 0.28 + k * 0.28)
            m.box(c("#f2c230"), -1.2, 1.2, 0.0, 0.05, z0, z0 + 0.7)
        else:
            m.box(c("#bdb9ae"), -1.2, 1.2, -1.2, 0.2, z0, z0 + 0.9)
            m.box(c("#d33a2c"), -1.2, 1.2, 0.2, 0.24, z0 + 0.3, z0 + 0.6)
            m.box(c("#f2c230"), -1.2, 1.2, 0.2, 0.24, z0 + 0.6, z0 + 0.9)
        return m.parts()


class RailSignal(Prop):
    name = "rail_signal"
    variant_names = ["dwarf_signal", "mast_two_aspects", "mast_three_aspects"]
    variant_count = 3
    guide_color = "#e5392f"
    guide_radius = 0.8
    TAGS = {"railway": {"signal"}}

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        if not out:
            return []
        s = out[0]
        x, y = s.rings[0][0]
        tags = el.get("tags", {})
        near = nearest_line(rail_index(osm, proj), x, y, 8.0)
        if near is None:
            return out
        d = near[5]
        direction = tags.get("railway:signal:direction", "forward")
        front = (d[0], d[1]) if direction == "backward" else (-d[0], -d[1])
        trav = (-front[0], -front[1])
        right = (trav[1], -trav[0])
        s.rings = [[(round(x + right[0] * 2.4, 2), round(y + right[1] * 2.4, 2))]]
        s.params["angle"] = facing_angle(*front)
        return [s]

    def build(self, params, variant, rng):
        m = Model()
        dark, steel = c("#2a2a2e"), c("#8f959e")
        z0 = BED
        asp = ("#e5392f", "#f2b632", "#38b45a")
        if variant == 0:
            m.box(steel, -0.1, 0.1, -0.1, 0.1, z0, z0 + 0.5)
            m.box(dark, -0.2, 0.2, -0.15, 0.15, z0 + 0.5, z0 + 1.1)
            for k, zc in enumerate((z0 + 0.95, z0 + 0.7)):
                m.tube(c(asp[k * 2]), (0, 0.15, zc), (0, 0.19, zc), 0.1, n=8)
            return m.parts()
        n = 2 if variant == 1 else 3
        m.cyl(steel, 0, 0, 0.1, 0.08, z0, z0 + 5.6, n=8)
        for k in range(n):
            zc = z0 + 5.0 - k * 0.55
            m.cyl(dark, 0, 0.0, 0.3, 0.3, zc - 0.25, zc + 0.25, n=8)
            m.tube(c(asp[k if n == 3 else (0, 2)[k]]), (0, 0.28, zc), (0, 0.33, zc), 0.19, n=10)
            m.box(dark, -0.32, 0.32, 0.2, 0.42, zc + 0.2, zc + 0.26)  # hood
        m.box(c("#f4f1e6"), -0.2, 0.2, -0.1, -0.06, z0 + 2.0, z0 + 2.3)  # number plate
        return m.parts()
