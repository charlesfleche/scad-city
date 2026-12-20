"""High-voltage grid: pylons (lattice / tubular steel / H-frame portals), the conductors strung between
them, and fenced substations.

Reference: the rue d'Argenson lattice pylon next to a grey tubular steel pole (references/psc). Pylons are
OSM `power=tower|portal` nodes; their local X axis is the crossarm axis (across the line). `hv_line` spans
join two consecutive OSM line nodes that both are pylons and attach their wires to the pylons'
`ATTACH` points, so wires and towers stay in sync.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from .. import ground_ctx
from ..mesh import Model, Raw
from ..palette import hex_color
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .building import footprint_polygon
from .ground import rings_to_polygon
from .props import Prop, c, line_bearing, node_way_dirs, placement
from .street_util import lateral_angle
from .utilities import _wire
from ..trim import extrude_geom_nb as extrude_geom

TOWER_STEEL = "#aab4bc"
WIRE = "#2b2d33"
GLASS_INS = "#9fe0d0"


def attach_points(variant: str):
    """Conductor attachment points in the pylon frame: [(lateral X, z)]."""
    if variant == "steel_monopole":
        out = []
        for z, lat in ((17.0, 3.0), (21.0, 3.4), (25.0, 3.0)):
            out += [(-lat, z - 1.4), (lat, z - 1.4)]
        return out + [(0.0, 29.0)]
    if variant == "h_frame_portal":
        return [(-3.0, 9.5), (0.0, 9.5), (3.0, 9.5)]
    out = []
    for z, lat in ((23.0, 5.6), (29.0, 4.9), (35.0, 4.2)):
        out += [(-lat - 0.6, z - 2.3), (lat + 0.6, z - 2.3)]
    return out + [(0.0, 40.5)]


def tower_variant(node: dict) -> str:
    t = node.get("tags", {})
    if t.get("power") == "portal":
        return "h_frame_portal"
    if t.get("structure") in ("tubular", "pole", "monopole") or t.get("design") in ("monopole", "tubular"):
        return "steel_monopole"
    return "steel_monopole" if make_rng("pylon", node["id"]).random() < 0.25 else "lattice_double_circuit"


class PowerTower(Prop):
    name = "power_tower"
    layer = "utilities"
    variant_names = ["lattice_double_circuit", "steel_monopole", "h_frame_portal"]
    variant_count = 3
    guide_color = "#8f959e"
    guide_radius = 2.0
    TAGS = {"power": {"tower", "portal"}}

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        if not out:
            return []
        s = out[0]
        s.params["variant"] = tower_variant(el)
        ways = [w for w in node_way_dirs(osm, proj, el, keys=("power",)) if w[0]["tags"].get("power") in ("line", "minor_line")]
        if ways:
            d = ways[0][2]
            s.params["angle"] = lateral_angle(-d[1], d[0])
        return [s]

    def build(self, params, variant, rng):
        m = Model()
        steel, ins, dark = c(TOWER_STEEL), c(GLASS_INS), c("#7d8790")
        if variant == 0:
            self._lattice(m, steel, ins, dark)
        elif variant == 1:
            self._monopole(m, c("#c9ced3"), ins)
        else:
            self._portal(m, steel, ins)
        return m.parts()

    @staticmethod
    def _lattice(m, steel, ins, dark):
        B = 0.16
        prof = [(0.0, 3.6), (9.0, 2.4), (17.0, 1.5), (23.0, 1.1), (35.0, 0.8), (40.0, 0.5)]
        legs = lambda z, r: [(sx * r, sy * r, z) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for (z0, r0), (z1, r1) in zip(prof, prof[1:]):
            a, b = legs(z0, r0), legs(z1, r1)
            for k in range(4):
                m.bar(steel, a[k], b[k], B, B)
            for k in range(4):  # horizontal frame + X braces on each face
                k2 = (k + 1) % 4
                m.bar(dark, b[k], b[k2], 0.1, 0.1)
                m.bar(dark, a[k], b[k2], 0.08, 0.08)
                m.bar(dark, a[k2], b[k], 0.08, 0.08)
        for sx in (-3.6, 3.6):
            for sy in (-3.6, 3.6):
                m.box(dark, sx - 0.35, sx + 0.35, sy - 0.35, sy + 0.35, 0.0, 0.4)  # footings
        for z, lat in ((23.0, 5.6), (29.0, 4.9), (35.0, 4.2)):  # crossarm trusses (both sides)
            for s in (-1, 1):
                m.bar(steel, (s * 1.0, 0, z), (s * lat, 0, z), 0.16, 0.16)
                m.bar(dark, (s * 1.0, 0, z - 1.5), (s * lat, 0, z), 0.1, 0.1)
                m.bar(dark, (s * 1.0, 0, z + 1.4), (s * lat, 0, z), 0.1, 0.1)
                m.bar(dark, (s * lat, 0, z - 0.4), (s * lat, 0, z + 0.5), 0.1, 0.1)
                m.tube(ins, (s * (lat + 0.6), 0, z - 0.2), (s * (lat + 0.6), 0, z - 2.3), 0.14, n=5)
                m.bar(dark, (s * lat, 0, z), (s * (lat + 0.6), 0, z - 0.2), 0.08, 0.08)
        m.bar(steel, (0, 0, 40.0), (0, 0, 41.2), 0.12, 0.12)  # earth-wire peak
        m.bar(dark, (0, 0, 35.0), (0, 0, 40.0), 0.3, 0.3)

    @staticmethod
    def _monopole(m, pole, ins):
        m.cyl(c("#8f959e"), 0, 0, 0.75, 0.75, 0, 0.6, n=10, bottom=True)
        m.cyl(pole, 0, 0, 0.62, 0.32, 0.6, 29.0, n=10)
        for z, lat in ((17.0, 3.0), (21.0, 3.4), (25.0, 3.0)):
            for s in (-1, 1):
                m.bar(pole, (0, 0, z), (s * lat, 0, z - 0.3), 0.22, 0.22)
                m.bar(c("#8f959e"), (0, 0, z - 1.2), (s * lat * 0.8, 0, z - 0.4), 0.1, 0.1)
                m.tube(ins, (s * lat, 0, z - 0.3), (s * lat, 0, z - 1.5), 0.14, n=5)

    @staticmethod
    def _portal(m, steel, ins):
        for sx in (-4.0, 4.0):
            m.bar(steel, (sx - 0.3, 0, 0), (sx - 0.15, 0, 10.5), 0.22, 0.22)
            m.bar(steel, (sx + 0.3, 0, 0), (sx + 0.15, 0, 10.5), 0.22, 0.22)
            for k in range(4):
                z = 1.0 + k * 2.4
                m.bar(c("#7d8790"), (sx - 0.3, 0, z), (sx + 0.3, 0, z + 2.0), 0.08, 0.08)
        m.bar(steel, (-4.2, 0, 10.6), (4.2, 0, 10.6), 0.3, 0.3)
        m.bar(c("#7d8790"), (-4.2, 0, 11.2), (4.2, 0, 11.2), 0.12, 0.12)
        for sx in (-3.0, 0.0, 3.0):
            m.tube(ins, (sx, 0, 10.5), (sx, 0, 9.5), 0.14, n=5)


class HvLine(AssetType):
    name = "hv_line"
    layer = "hv_lines"
    kind = "aggregate"
    drape = False
    tile_clip = False  # a span joins two poles: never cut at a tile edge
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#d9a21b"
    params = [
        Param("width", float, 0.5, "Width of the flat guide ribbon (m)", range=(0.5, 0.5), from_osm=True),
        Param("va", str, "lattice_double_circuit", "Pylon variant at the start", from_osm=True),
        Param("vb", str, "lattice_double_circuit", "Pylon variant at the end", from_osm=True),
        Param("angle_a", float, 0.0, "Crossarm axis at pylon A (deg)", from_osm=True),
        Param("angle_b", float, 0.0, "Crossarm axis at pylon B (deg)", from_osm=True),
        Param("radius", float, 0.1, "Conductor radius (m)", range=(0.1, 0.1)),
    ]

    def overpass(self):
        return ['way["power"="line"]']

    def match(self, tags):
        return tags.get("power") == "line"

    def to_guide(self, el, osm, proj):
        pts = osm.way_points(el, proj)
        if len(pts) != len(el.get("nodes", [])):
            return []
        out = []
        for i in range(len(pts) - 1):
            na, nb = osm.nodes.get(el["nodes"][i]), osm.nodes.get(el["nodes"][i + 1])
            if not na or not nb or na.get("tags", {}).get("power") not in ("tower", "portal") \
                    or nb.get("tags", {}).get("power") not in ("tower", "portal"):
                continue
            da, db = line_bearing(pts, i), line_bearing(pts, i + 1)
            out.append(Shape("polyline", [[pts[i], pts[i + 1]]], {
                "width": 0.5, "va": tower_variant(na), "vb": tower_variant(nb),
                "angle_a": lateral_angle(-da[1], da[0]), "angle_b": lateral_angle(-db[1], db[0])},
                f"way/{el['id']}" + (f"#{i}" if i else ""), self.name))
        return out

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        raw = Raw()
        r = float(params.get("radius", 0.1))
        for sh in shapes:
            (ax, ay), (bx, by) = sh["rings"][0][0], sh["rings"][0][-1]
            sp = sh["params"]
            L = math.hypot(bx - ax, by - ay)
            if L < 5:
                continue
            la, lb = math.radians(float(sp.get("angle_a", 0))), math.radians(float(sp.get("angle_b", 0)))
            A, B = attach_points(sp.get("va", "")), attach_points(sp.get("vb", ""))
            n = max(4, round(L / 8))
            ga, gb = float(ground_ctx.height(ax, ay)), float(ground_ctx.height(bx, by))
            for k, ((lat_a, za), (lat_b, zb)) in enumerate(zip(A, B)):
                za, zb = za + ga, zb + gb
                sag = (0.016 + 0.0006 * k) * L
                pa = (ax + math.cos(la) * lat_a, ay + math.sin(la) * lat_a, za)
                pb = (bx + math.cos(lb) * lat_b, by + math.sin(lb) * lat_b, zb)
                pts = []
                for i in range(n + 1):
                    t = i / n
                    pts.append((pa[0] + (pb[0] - pa[0]) * t, pa[1] + (pb[1] - pa[1]) * t,
                                pa[2] + (pb[2] - pa[2]) * t - 4 * sag * t * (1 - t)))
                _wire(raw, pts, r)
        return [Part(raw, hex_color(WIRE))]

    def sample(self, rng):
        mk = lambda a, b, aa, va: {"rings": [[a, b]], "params": {"angle_a": aa, "angle_b": aa, "va": va, "vb": va}}
        shapes = [mk((-60, 0), (0, 0), 90, "lattice_double_circuit"), mk((0, 0), (60, 0), 90, "lattice_double_circuit"),
                  mk((-60, 30), (0, 30), 90, "steel_monopole")]
        return shapes, [(-70, -30), (70, -30), (70, 50), (-70, 50)], []


class Substation(AssetType):
    name = "substation"
    layer = "utilities"
    kind = "footprint"
    geometry = "polygon"
    variant_names = ["green_units_gravel_yard", "grey_units_with_gantry", "kiosk_compound"]
    variant_count = 3
    guide_color = "#8f959e"
    sample_scale = 0.9
    tolerance = 0.2
    angular = 1.2
    params: list = []

    def overpass(self):
        return ['nwr["power"="substation"]', 'nwr["power"="transformer"]']

    def match(self, tags):
        return tags.get("power") == "substation"

    def build(self, params, variant, rng):
        poly = footprint_polygon(params)
        parts = [Part(s, c("#a8a39a")) for s in extrude_geom(poly, 0.0, 0.07)]
        m = Model()
        pts = list(poly.exterior.coords)
        steel = c("#9aa3ad")
        for a, b in zip(pts, pts[1:]):
            L = math.dist(a, b)
            n = max(1, round(L / 3.5))
            for k in range(n):
                p0 = (a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n)
                p1 = (a[0] + (b[0] - a[0]) * (k + 1) / n, a[1] + (b[1] - a[1]) * (k + 1) / n)
                m.bar(steel, (p0[0], p0[1], 0.07), (p0[0], p0[1], 2.0), 0.1, 0.1)
                m.bar(c("#b9c4cf"), (p0[0], p0[1], 1.0), (p1[0], p1[1], 1.0), 0.02, 1.8)
                m.bar(c("#6b7078"), (p0[0], p0[1], 2.0), (p1[0], p1[1], 2.0), 0.06, 0.06)
        # equipment on a 7 m lattice inside the fence
        minx, miny, maxx, maxy = poly.bounds
        inner = poly.buffer(-2.2)
        spots = []
        x = minx + 3.0
        while x < maxx:
            y = miny + 3.0
            while y < maxy:
                if inner.contains(Point(x, y)):
                    spots.append((x, y))
                y += 7.0
            x += 7.0
        spots = spots[:6] or [(poly.centroid.x, poly.centroid.y)]
        body = c(["#7fa08a", "#a8aeb6", "#d9d4c4"][variant])
        for i, (x, y) in enumerate(spots):
            if variant == 2:
                m.box(body, x - 1.3, x + 1.3, y - 1.0, y + 1.0, 0.07, 2.6)
                m.box(c("#8a4a38"), x - 1.4, x + 1.4, y - 1.1, y + 1.1, 2.6, 2.75)
                m.box(c("#2a2a2e"), x - 0.4, x + 0.4, y + 1.0, y + 1.04, 0.07, 2.0)
                m.box(c("#f2c230"), x - 0.15, x + 0.15, y + 1.04, y + 1.06, 1.3, 1.7)
            else:
                m.box(body, x - 1.6, x + 1.6, y - 1.1, y + 1.1, 0.4, 2.5)  # transformer tank
                m.box(c("#2a2a2e"), x - 1.7, x + 1.7, y - 1.2, y + 1.2, 0.07, 0.4)
                for fx in (-1.2, 1.2):  # radiator fins
                    m.box(c("#6b7078"), x + fx - 0.2, x + fx + 0.2, y + 1.1, y + 1.5, 0.6, 2.2)
                for bx in (-0.9, 0.0, 0.9):  # bushings
                    m.cyl(c("#a8734a"), x + bx, y, 0.14, 0.1, 2.5, 3.6, n=6)
                    m.cyl(c("#a8734a"), x + bx, y, 0.22, 0.1, 2.9, 3.0, n=6)
                if variant == 1 and i % 2 == 0:  # lattice gantry beside the unit
                    for sx in (-2.0, 2.0):
                        m.bar(steel, (x + sx, y + 2.6, 0.07), (x + sx, y + 2.6, 6.5), 0.18, 0.18)
                    m.bar(steel, (x - 2.0, y + 2.6, 6.4), (x + 2.0, y + 2.6, 6.4), 0.22, 0.22)
                    for bx in (-1.0, 0.0, 1.0):
                        m.tube(c(GLASS_INS), (x + bx, y + 2.6, 6.4), (x + bx, y + 2.6, 5.6), 0.1, n=5)
        return parts + m.parts()
