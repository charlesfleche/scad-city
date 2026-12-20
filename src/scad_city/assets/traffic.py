"""Traffic props: traffic-signal poles (oriented toward the oncoming traffic), speed bumps / humps /
tables and chokers (curb extensions with planters).

Signals: OSM puts the node on the road (often the junction node). The prop is moved to the right-hand
corner before the junction and its heads look at the oncoming traffic (`traffic_signals:direction`).
Speed bumps are scaled to the width of the street that carries the node.
"""

from __future__ import annotations

import math

from ..mesh import Model
from ..util import make_rng
from .base import Param, Shape
from .props import Prop, c, line_bearing, nearest_line, node_way_dirs, placement, road_index
from .road import PATHS, WIDTHS
from .street_util import facing_angle

POLE = "#3d4148"
BLACK = "#24262b"


def _prism_x(m, color, prof_yz, x0, x1):
    k = len(prof_yz)
    pts = [(x0, y, z) for y, z in prof_yz] + [(x1, y, z) for y, z in prof_yz]
    faces = [list(range(k)), list(range(k, 2 * k))] + [[i, (i + 1) % k, k + (i + 1) % k, k + i] for i in range(k)]
    m.solid(color, pts, faces)


def head(m, x, z, housing=BLACK, lamps=True, yellow_back=True):
    """Three-lens vertical signal head facing +Y, centered at x, bottom at z."""
    m.box(c(housing), x - 0.19, x + 0.19, -0.12, 0.14, z, z + 1.05)
    if yellow_back:
        m.box(c("#e8c32c"), x - 0.3, x + 0.3, -0.15, -0.12, z - 0.08, z + 1.13)  # backplate
    for k, col in enumerate(("#e5392f", "#f2b632", "#38b45a")):
        zc = z + 0.85 - k * 0.33
        m.box(c(col), x - 0.1, x + 0.1, 0.14, 0.17, zc - 0.1, zc + 0.1)
        m.box(c(housing), x - 0.15, x + 0.15, 0.14, 0.3, zc + 0.09, zc + 0.13)  # visor


def ped_head(m, x, z):
    m.box(c(BLACK), x - 0.2, x + 0.2, -0.08, 0.1, z, z + 0.4)
    m.box(c("#f0a22e"), x - 0.13, x + 0.0, 0.1, 0.12, z + 0.06, z + 0.34)  # hand
    m.box(c("#f4f1e6"), x + 0.02, x + 0.14, 0.1, 0.12, z + 0.06, z + 0.34)  # walker


class TrafficSignal(Prop):
    name = "traffic_signal"
    variant_names = ["pole_vertical", "pole_double_head", "mast_arm", "pedestrian_pole"]
    variant_count = 4
    guide_color = "#38b45a"
    TAGS = {"highway": {"traffic_signals"}}

    def build(self, params, variant, rng):
        m = Model()
        pole, dark = c(POLE), c(BLACK)
        if variant == 3:
            m.cyl(dark, 0, 0, 0.17, 0.17, 0, 0.1, n=8, bottom=True)
            m.cyl(pole, 0, 0, 0.065, 0.06, 0.1, 3.0, n=8)
            ped_head(m, 0, 2.35)
            m.box(c("#d9d9d2"), -0.07, 0.07, 0.04, 0.12, 1.2, 1.45)  # push button
            m.box(c("#f0a22e"), -0.04, 0.04, 0.12, 0.13, 1.28, 1.37)
            m.box(c("#f4f1e6"), -0.2, 0.2, -0.03, 0.0, 2.8, 3.1)  # sign plate
            return m.parts()
        h = 6.2 if variant == 2 else 3.9
        m.cyl(dark, 0, 0, 0.2, 0.2, 0, 0.12, n=8, bottom=True)
        m.cyl(pole, 0, 0, 0.1, 0.075, 0.12, h, n=8)
        m.cyl(pole, 0, 0, 0.13, 0.13, 0.5, 0.58, n=8)
        head(m, 0, h - 0.95 if variant != 2 else 3.4 + 2.2)
        if variant == 2:  # long arm over the road (+X) with two hanging heads
            m.bar(pole, (0, 0, h - 0.4), (5.6, 0, h - 0.2), 0.14, 0.14)
            m.bar(pole, (0, 0, h - 1.6), (2.4, 0, h - 0.4), 0.07, 0.07)
            for x in (2.2, 4.6):
                m.box(dark, x - 0.04, x + 0.04, -0.04, 0.04, h - 0.65, h - 0.2)
                head(m, x, h - 1.7)
            m.box(c("#2f7a57"), 3.1, 4.1, -0.03, 0.01, h - 0.9, h - 0.4)  # street name blade
            m.box(c("#f4f1e6"), 3.15, 4.05, 0.01, 0.015, h - 0.82, h - 0.48)
        elif variant == 1:  # second head on a side arm toward the road
            m.bar(pole, (0, 0, h - 0.35), (0.9, 0, h - 0.35), 0.07, 0.07)
            head(m, 0.9, h - 1.45)
        ped_head(m, 0, 2.0 if variant != 2 else 2.2)
        m.box(c("#d9d9d2"), -0.07, 0.07, 0.1, 0.18, 1.2, 1.45)
        m.box(c("#f0a22e"), -0.04, 0.04, 0.18, 0.19, 1.28, 1.37)
        return m.parts()

    def to_guide(self, el, osm, proj):
        pt = super().to_guide(el, osm, proj)
        if not pt:
            return []
        s = pt[0]
        x, y = s.rings[0][0]
        tags = el.get("tags", {})
        rng = make_rng("signal", el["id"])
        ways = node_way_dirs(osm, proj, el, keys=("highway",))
        roads = [w for w in ways if w[0]["tags"].get("highway") in WIDTHS]
        if roads:
            w, k, d, pts = max(roads, key=lambda r: WIDTHS[r[0]["tags"]["highway"]])
            width = WIDTHS[w["tags"]["highway"]]
            junction = len(roads) >= 2
            other = max([WIDTHS[r[0]["tags"]["highway"]] for r in roads if r[0] is not w] or [4.0])
        else:
            near = nearest_line(road_index(osm, proj), x, y, 15.0)
            if near is None:
                return [s]
            line, hw, width, wt, dist, d, side, _ = near
            junction, other = False, 4.0
            if hw in PATHS:  # pedestrian signal on a path
                s.params["variant"] = "pedestrian_pole"
                s.params["angle"] = facing_angle(*d)
                return [s]
        direction = tags.get("traffic_signals:direction", tags.get("direction", "forward"))
        front = (-d[0], -d[1]) if direction != "backward" else (d[0], d[1])
        # approaching traffic travels along -front; the pole stands right of it, before the junction
        trav = (-front[0], -front[1])
        right = (trav[1], -trav[0])
        back = (other / 2 + 1.6) if junction else 0.5
        off = width / 2 + 1.0
        s.rings = [[(round(x + right[0] * off - trav[0] * back, 2), round(y + right[1] * off - trav[1] * back, 2))]]
        s.params["angle"] = facing_angle(*front)
        if width >= 8.5 and rng.random() < 0.6:
            s.params["variant"] = "mast_arm"
        else:
            s.params["variant"] = "pole_double_head" if rng.random() < 0.35 else "pole_vertical"
        if tags.get("crossing") == "traffic_signals" and not junction and roads and rng.random() < 0.5:
            s.params["variant"] = "pedestrian_pole"
        return [s]


class _RoadProp(Prop):
    """Prop laid across the street that passes through the node (long axis = local X)."""

    base_width = 5.2  # model width (m): scale = street width / base_width

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        if not out:
            return []
        s = out[0]
        x, y = s.rings[0][0]
        near = nearest_line(road_index(osm, proj), x, y, 8.0)
        if near is None or near[1] not in WIDTHS:
            return []
        line, hw, w, tags, dist, d, side, _ = near
        s.params["angle"] = facing_angle(*d)  # front along the street, X across it
        s.params["scale"] = round(min(1.4, max(0.8, w * 0.85 / self.base_width)), 2)
        return [s]


class SpeedBump(_RoadProp):
    name = "speed_bump"
    variant_names = ["round_bump_yellow", "long_hump", "raised_table"]
    variant_count = 3
    guide_color = "#f2c230"
    TAGS = {"traffic_calming": {"bump", "hump", "table", "cushion", "yes"}}
    base_width = 5.2

    def variant_for(self, tags):
        return {"bump": "round_bump_yellow", "hump": "long_hump", "table": "raised_table"}.get(tags.get("traffic_calming"))

    def build(self, params, variant, rng):
        m = Model()
        z0 = 0.1
        yel, blk, white = c("#f2c230"), c("#2a2a2e"), c("#f4f1e6")
        W = 5.2
        if variant == 0:  # round rubber bump: alternating yellow/black blocks
            n = 9
            for i in range(n):
                x0 = -W / 2 + W * i / n
                x1 = x0 + W / n
                _prism_x(m, yel if i % 2 == 0 else blk, [(-0.45, z0), (0.45, z0), (0.2, z0 + 0.09), (-0.2, z0 + 0.09)], x0, x1)
        elif variant == 1:  # asphalt hump with white chevron-ish arrows
            _prism_x(m, c("#6e727e"), [(-1.7, z0), (1.7, z0), (0.9, z0 + 0.1), (-0.9, z0 + 0.1)], -W / 2, W / 2)
            for i in range(7):
                x = -2.2 + i * 0.73
                _prism_x(m, white, [(-0.9, z0 + 0.102), (-0.5, z0 + 0.102), (-0.5, z0 + 0.108), (-0.9, z0 + 0.108)], x, x + 0.38)
        else:  # flat-topped table with ramps, marked with white triangles
            _prism_x(m, c("#8a8780"), [(-3.4, z0), (3.4, z0), (2.4, z0 + 0.12), (-2.4, z0 + 0.12)], -W / 2, W / 2)
            for i in range(6):
                x = -2.3 + i * 0.9
                for sgn in (-1, 1):
                    _prism_x(m, white, [(sgn * 3.35, z0 + 0.01), (sgn * 2.7, z0 + 0.065), (sgn * 2.7, z0 + 0.1), (sgn * 3.15, z0 + 0.03)],
                             x, x + 0.45)
        return m.parts()


class Choker(_RoadProp):
    name = "choker"
    variant_names = ["shrub_planter", "flower_planter", "bollard_pavers"]
    variant_count = 3
    guide_color = "#7fcf5e"
    TAGS = {"traffic_calming": {"choker", "kerb_extension", "island", "chicane"}}
    base_width = 6.0

    def build(self, params, variant, rng):
        m = Model()
        z0 = 0.1
        conc, curb = c("#cfc9b9"), c("#b0aa9b")
        for sgn in (-1, 1):
            cx = sgn * 2.45
            m.box(curb, cx - 1.0, cx + 1.0, -1.9, 1.9, z0, z0 + 0.22)  # bulb-out
            m.box(conc, cx - 0.9, cx + 0.9, -1.8, 1.8, z0 + 0.22, z0 + 0.24)
            if variant == 2:
                for yy in (-1.3, 0.0, 1.3):
                    m.cyl(c("#2a2a2e"), cx, yy, 0.07, 0.07, z0 + 0.24, z0 + 1.0, n=6)
                    m.box(c("#f2c230"), cx - 0.075, cx + 0.075, yy - 0.075, yy + 0.075, z0 + 0.85, z0 + 0.95)
            else:
                m.box(c("#6b4a30"), cx - 0.75, cx + 0.75, -1.5, 1.5, z0 + 0.24, z0 + 0.38)  # soil bed
                for k in range(5):
                    yy = -1.2 + k * 0.6
                    if variant == 0:
                        col = ("#4fb85a", "#3fa66b", "#68c453")[k % 3]
                        m.blob(c(col), (cx + (0.2 if k % 2 else -0.2), yy, z0 + 0.62), 0.38, 0.38, 0.32, n=7, rings=3)
                    else:
                        m.cyl(c("#4fb85a"), cx, yy, 0.06, 0.03, z0 + 0.38, z0 + 0.62, n=5)
                        col = ("#f26b8a", "#f5d04a", "#b78be6", "#f4f1e6")[k % 4]
                        m.blob(c(col), (cx, yy, z0 + 0.7), 0.24, 0.24, 0.16, n=6, rings=3)
            # reflective marker post at the nose
            m.box(c("#f26a2e"), cx - 0.04, cx + 0.04, 1.8, 1.9, z0 + 0.24, z0 + 1.2)
            m.box(c("#f4f1e6"), cx - 0.045, cx + 0.045, 1.795, 1.905, z0 + 0.8, z0 + 0.95)
        return m.parts()
