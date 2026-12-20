"""Roads: carriageways (asphalt), raised sidewalks, footpaths/cycleways and zebra crossings.

Where a road crosses water it becomes a thick bridge deck.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

import numpy as np
import shapely
from shapely import STRtree
from shapely.geometry.polygon import orient

from .. import ground_ctx
from . import bridge as bridge_mod
from . import motorway as mw
from ..mesh import V3, Raw, extrude_geom
from ..trim import extrude_geom_nb
from ..palette import hex_color
from .base import AssetType, Param, Part
from .ground import rings_to_polygon
from .water import WATER_LEVEL

# carriageway widths (m)
WIDTHS = {"motorway": 13, "trunk": 11, "primary": 11, "secondary": 8.5, "tertiary": 7.5,
          "unclassified": 6.5, "residential": 6.0, "living_street": 5, "service": 3.2,
          "motorway_link": 6, "trunk_link": 6, "primary_link": 6, "secondary_link": 6,
          "tertiary_link": 6}
# non-motorized ways
PATHS = {"footway": 2.0, "path": 2.0, "pedestrian": 3.0, "cycleway": 2.2, "track": 2.5}
NO_SIDEWALK = {"service", "motorway", "motorway_link", "trunk_link", "primary_link",
               "secondary_link", "tertiary_link"}
DROP_SERVICE = {"driveway", "drive-through", "emergency_access"}  # parking_aisle -> parking surface

ASPHALT = "#6e7078"
SIDEWALK = "#d6cbb4"
PATH_SAND = "#e3c48f"
CYCLE = "#d79a86"
STRIPE = "#fbf8ee"
PARKING = "#9a988f"
CURB = 0.22
AISLE_TOP = 0.07
PATH_TOP = 0.08
ROAD_TOP = 0.10
MARK_TOP = 0.12
DECK_BOTTOM = -0.5


class Road(AssetType):
    name = "road"
    layer = "roads"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#6a6f7c"
    params = [
        Param("highway", str, "residential", "OSM highway class",
              choices=sorted([*WIDTHS, *PATHS]), from_osm=True),
        Param("width", float, 7.0, "Carriageway / path width in meters", range=(1.5, 14), from_osm=True),
        Param("footway", str, "", "OSM footway subtype (crossing is drawn as a zebra)", from_osm=True),
        Param("service", str, "", "OSM service subtype (parking_aisle becomes a parking surface)", from_osm=True),
        Param("bridge", bool, False, "OSM bridge=yes (or layer > 0): a straight deck between the terrain heights at its ends", from_osm=True),
        Param("lanes", int, 0, "OSM lanes of the carriageway (motorways: the number of lane dashes and the width)", range=(0, 6), from_osm=True),
        Param("oneway", bool, False, "OSM oneway (a motorway carriageway gets a Jersey barrier on its left edge)", from_osm=True),
        Param("layer", int, 0, "OSM layer (> 0: elevated deck, height from the chain it belongs to)", range=(0, 0), from_osm=True),
        Param("cut", bool, False, "A motorway in a cutting (OSM cutting=yes / layer < 0): concrete parapets on both sides", from_osm=True),
        Param("structure", str, "", "Bridge type over water: girder box truss cantilever arch cable (blank: from the OSM structure/name)",
              choices=["", *bridge_mod.STRUCTURES], from_osm=True),
        Param("junction", str, "", "OSM junction=roundabout: a grass island in the ring", from_osm=True),
        Param("name", str, "", "OSM name (picks the type and the clearance of the iconic bridges)", from_osm=True),
        Param("sidewalk", float, 2.4, "Sidewalk width on each side (m)", range=(2.4, 2.4)),
    ]

    def overpass(self):
        return ['way["highway"~"^(' + "|".join([*WIDTHS, *PATHS]) + ')$"]["tunnel"!="yes"]["area"!="yes"]']

    def match(self, tags):
        if tags.get("tunnel") not in (None, "", "no"):  # underground: not on the surface (matters on a hill)
            return False
        hw = tags.get("highway")
        if hw in WIDTHS:
            return tags.get("service") not in DROP_SERVICE
        if hw in PATHS:
            return tags.get("footway") != "sidewalk" and tags.get("indoor") is None
        return False

    def osm_params(self, tags):
        hw = tags["highway"]
        w = WIDTHS.get(hw) or PATHS[hw]
        if tags.get("lanes", "").isdigit() and hw in WIDTHS and hw != "service":
            w = max(w, int(tags["lanes"]) * 3.0 + 1)
        out = {"highway": hw, "width": float(w)}
        if hw in mw.CLASSES:
            out["width"] = mw.width_of(tags)
            out["lanes"] = mw.lanes_of(tags)
            out["oneway"] = tags.get("oneway") in ("yes", "true", "1", "-1") or hw.endswith("_link")
            layer = str(tags.get("layer", ""))
            if tags.get("cutting") == "yes" or (layer.lstrip("-").isdigit() and int(layer) < 0):
                out["cut"] = True
        if tags.get("name") and hw in WIDTHS and bridge_mod.named(tags["name"]):
            out["name"] = tags["name"]
        if tags.get("junction") == "roundabout":
            out["junction"] = "roundabout"
        st = bridge_mod.structure_of(tags)
        if st and hw in WIDTHS:
            out["structure"] = st
        layer = str(tags.get("layer", "")).lstrip("+")
        if layer.isdigit() and int(layer) > 0:
            out["layer"] = int(layer)
        if tags.get("footway"):
            out["footway"] = tags["footway"]
        if tags.get("service") == "parking_aisle":
            out["service"] = "parking_aisle"
        layer = tags.get("layer", "")
        if tags.get("bridge") not in (None, "", "no") or (layer.lstrip("+").isdigit() and int(layer) > 0):
            out["bridge"] = True
        return out

    def prepare(self, by_type):
        bridge_mod.prepare(by_type.get("road", []), by_type.get("water", []))

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(w["rings"]) for w in water]).buffer(0.8) if water else None
        sw = float(params["sidewalk"])
        car, walk, paths, cycle, cross, aisles = [], [], [], [], [], []
        terrain = ground_ctx.active()
        bridges: list[tuple[LineString, float]] = []  # OSM bridges over land: (line, width)
        decks: list[dict] = []  # viaducts and river bridges (bridge.py)
        motor: list[tuple] = []  # motorways at grade (motorway.py)
        all_lines: list[LineString] = []
        islands: list[Polygon] = []  # roundabout centres
        for sh in shapes:
            p = sh["params"]
            hw = p.get("highway", "residential")
            line = LineString(sh["rings"][0])
            if line.length < 0.5:
                continue
            w = float(p.get("width", 7))
            all_lines.append(line)
            if p.get("junction") == "roundabout" and line.is_ring and hw in WIDTHS:
                isle = Polygon(line).buffer(-(w / 2 + 0.4), join_style=1)
                if not isle.is_empty and isle.area > 12:
                    islands.append(isle)
            if terrain and bridge_mod.wants_deck(p):
                decks.append(sh)
                continue
            if hw in PATHS:
                if p.get("footway") == "crossing":
                    cross.append(line)
                else:
                    (cycle if hw == "cycleway" else paths).append(line.buffer(w / 2, cap_style=2, quad_segs=1))
                continue
            if hw in mw.CLASSES:
                motor.append((line, w, int(p.get("lanes") or mw.lanes_of({"highway": hw})), bool(p.get("oneway")),
                              bool(p.get("cut")), hw.endswith("_link")))
                continue
            if terrain and p.get("bridge") and hw in WIDTHS:
                bridges.append((line, w))
                continue
            if p.get("service") == "parking_aisle":  # stalls on both sides: one merged parking surface
                aisles.append(line.buffer(8.5, cap_style=2, join_style=1, quad_segs=2))
                continue
            car.append(line.buffer(w / 2, cap_style=2, join_style=1, quad_segs=2))
            if hw not in NO_SIDEWALK:
                walk.append(line.buffer(w / 2 + sw, cap_style=2, join_style=1, quad_segs=2))
        parts: list[Part] = []
        water_deck = None
        if terrain and wat is not None:  # straight decks over the water, from bank to bank
            water_deck = Deck.over_water(all_lines, [(rings_to_polygon(w["rings"]), float(w.get("level", 0.0))) for w in water], wat)

        def add(geom, z0, z1, color):
            if geom is None or geom.is_empty:
                return
            geom = geom.intersection(ext).buffer(0).simplify(0.08)
            if terrain:  # vertices every 6 m along the outline: long ribbons triangulate into short triangles
                geom = shapely.segmentize(geom, 6.0)
            if wat is not None:  # bridge deck over water
                deck = geom.intersection(wat)
                geom = geom.difference(wat)
                if terrain:
                    parts.extend(deck_parts(deck, water_deck, z1, color))
                else:
                    parts.extend(Part(s, hex_color(color)) for s in extrude_geom(deck, DECK_BOTTOM, z1))
            parts.extend(Part(s, hex_color(color)) for s in extrude_geom_nb(geom, z0, z1))

        # Height stack (see ground.py): aisles 0.07 < paths/cycleways 0.08 < asphalt 0.10 < stripes 0.12 < sidewalks 0.22.
        # Overlaps are clipped in 2D so no two surfaces share a height inside the same area.
        road = unary_union(car) if car else None
        walk_area = unary_union(walk).difference(road) if walk and road is not None else None
        taken = unary_union([g for g in (road, walk_area) if g is not None]) if (road is not None) else None

        def clip(geom):
            return geom if taken is None else geom.difference(taken)
        cyc = unary_union(cycle) if cycle else None
        pth = unary_union(paths) if paths else None
        if pth is not None and cyc is not None:
            pth = pth.difference(cyc)
        if aisles:
            ais = unary_union(aisles)
            for g in (pth, cyc):
                if g is not None:
                    ais = ais.difference(g)
            add(clip(ais), 0, AISLE_TOP, PARKING)
        if pth is not None:
            add(clip(pth), 0, PATH_TOP, PATH_SAND)
        if cyc is not None:
            add(clip(cyc), 0, PATH_TOP, CYCLE)
        if road is not None:
            add(road, 0, ROAD_TOP, ASPHALT)
            if walk_area is not None:
                add(walk_area, 0, CURB, SIDEWALK)
        if islands:  # a roundabout: kerb ring and a grass island
            isl = unary_union(islands)
            add(isl.buffer(0.35).difference(isl), 0, CURB, SIDEWALK)
            add(isl, 0, CURB * 0.8, "#8fbf6a")
        if cross:
            z = unary_union(_zebras(cross))
            add(z.intersection(road) if road is not None else z, ROAD_TOP, MARK_TOP, STRIPE)
        if motor:
            parts += mw.build(motor, ext.difference(wat) if wat is not None else ext, bool(terrain))
        if decks:
            parts += bridge_mod.build(decks, ext, water)
        for line, w in bridges:  # OSM bridges over land: a straight deck between the terrain heights at its ends
            deck = Deck.between_ends(line)
            body = line.buffer(w / 2, cap_style=2, join_style=1, quad_segs=2).intersection(ext)
            side = line.buffer(w / 2 + sw, cap_style=2, join_style=1, quad_segs=2).intersection(ext).difference(body)
            parts += deck_parts(body, deck, ROAD_TOP, ASPHALT) + deck_parts(side, deck, CURB, SIDEWALK)
        return parts

    def sample(self, rng):
        mk = lambda pts, hw, **kw: {"rings": [pts], "params": {"highway": hw, "width": WIDTHS.get(hw) or PATHS[hw], **kw}}
        return ([mk([(-40, 0), (40, 0)], "secondary"),
                 mk([(-40, 25), (-10, 25), (40, 32)], "motorway", lanes=3, oneway=True, width=mw.width_of({"lanes": 3, "oneway": "yes"})),
                 mk([(-40, 38), (-10, 38), (40, 45)], "motorway", lanes=2, oneway=True, cut=True, width=mw.width_of({"lanes": 2, "oneway": "yes"})), mk([(0, -40), (0, 40)], "residential"),
                 mk([(-40, -30), (-10, -10), (20, 30)], "service"), mk([(10, -35), (30, -10)], "footway"),
                 mk([(8, 10), (14, 10)], "footway", footway="crossing"),
                 mk([(-6, -18), (6, -18)], "footway", footway="crossing")],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


class Deck:
    """A straight deck: the height of a point is interpolated along the nearest sub-line from the terrain height at
    one end to the terrain height at the other (`items`: [(LineString, h0, h1)])."""

    def __init__(self, items):
        self.lines = np.array([i[0] for i in items], dtype=object)
        self.h0 = np.array([i[1] for i in items], dtype=float)
        self.h1 = np.array([i[2] for i in items], dtype=float)
        self.tree = STRtree(list(self.lines)) if len(items) else None

    @classmethod
    def between_ends(cls, line: LineString) -> "Deck":
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        return cls([(line, float(ground_ctx.raw_height(x0, y0)), float(ground_ctx.raw_height(x1, y1)))])

    @classmethod
    def over_water(cls, lines, bodies, wat) -> "Deck":
        """Sub-lines of road lines that run over water (`wat` = water polygons buffered a little), each standing on
        the banks at its two ends and at least above the quay of the body it crosses."""
        items = []
        for line in lines:
            if not line.intersects(wat):
                continue
            cut = line.intersection(wat)
            for sub in getattr(cut, "geoms", [cut]):
                if sub.geom_type != "LineString" or sub.length < 0.5:
                    continue
                lv = max([lvl for poly, lvl in bodies if poly.intersects(sub)] or [0.0])
                a, b = np.array(sub.coords[0]), np.array(sub.coords[-1])
                u = (b - a) / max(np.linalg.norm(b - a), 1e-6)
                ends = []
                for p, d in ((a, -u), (b, u)):  # sample the bank a few meters beyond the water
                    q = p + d * 3.0
                    ends.append(max(float(ground_ctx.raw_height(q[0], q[1])), lv + WATER_LEVEL + 0.9))
                items.append((sub, ends[0], ends[1]))
        return cls(items)

    def z(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        if self.tree is None:
            return np.zeros_like(x)
        import shapely

        pts = shapely.points(x, y)
        idx = np.asarray(self.tree.nearest(pts))
        t = shapely.line_locate_point(self.lines[idx], pts, normalized=True)
        return self.h0[idx] + (self.h1[idx] - self.h0[idx]) * t


def deck_parts(geom, deck: Deck, z_top: float, color, thick: float = 0.6 + ROAD_TOP) -> list[Part]:
    """A deck slab (top and edge walls) of `geom` at `deck.z + z_top`, `thick` meters thick, in final coordinates."""
    import shapely

    if geom is None or geom.is_empty:
        return []
    r = Raw()
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type != "Polygon" or g.is_empty or g.area < 1e-3:
            continue
        g = orient(g, 1.0)
        tp, tt = [], []
        for t in shapely.constrained_delaunay_triangles(g).geoms:
            c = list(t.exterior.coords)[:3]
            ar = (c[1][0] - c[0][0]) * (c[2][1] - c[0][1]) - (c[2][0] - c[0][0]) * (c[1][1] - c[0][1])
            if abs(ar) < 1e-6:
                continue
            if ar < 0:
                c = c[::-1]
            k = len(tp)
            tp += [(x, y, 0.0) for x, y in c]
            tt.append((k, k + 1, k + 2))
        if tt:
            p, t = ground_ctx.refine(np.array(tp), np.array(tt), 12.0)
            p[:, 2] = deck.z(p[:, 0], p[:, 1]) + z_top + ground_ctx.LIFT
            o = len(r.v)
            r.v += [V3(*q) for q in p]
            r.t += [tuple(int(i) + o for i in tri) for tri in t]
        for ring in [g.exterior, *g.interiors]:
            pts = np.asarray(ring.coords)
            for a, b in zip(pts[:-1], pts[1:]):
                n = max(1, int(math.ceil(math.dist(a, b) / 8.0)))
                xs, ys = np.linspace(a[0], b[0], n + 1), np.linspace(a[1], b[1], n + 1)
                zs = deck.z(xs, ys) + z_top + ground_ctx.LIFT
                for i in range(n):
                    r.poly([(xs[i], ys[i], zs[i] - thick), (xs[i + 1], ys[i + 1], zs[i + 1] - thick),
                            (xs[i + 1], ys[i + 1], zs[i + 1]), (xs[i], ys[i], zs[i])])
    return [Part(r, hex_color(color), fixed=True)] if r.t else []


def _zebras(lines):
    """Zebra stripes along each crossing line (stripes run across the line's direction)."""
    out = []
    for line in lines:
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 2:
            continue
        dx, dy = (x1 - x0) / L, (y1 - y0) / L
        nx, ny = -dy, dx
        half = min(L / 2, 1.6)
        t = 0.5
        while t < L - 0.25:
            cx, cy = x0 + dx * t, y0 + dy * t
            out.append(Polygon([(cx - dx * 0.25 - nx * half, cy - dy * 0.25 - ny * half),
                                (cx + dx * 0.25 - nx * half, cy + dy * 0.25 - ny * half),
                                (cx + dx * 0.25 + nx * half, cy + dy * 0.25 + ny * half),
                                (cx - dx * 0.25 + nx * half, cy - dy * 0.25 + ny * half)]))
            t += 1.0
    return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Road())
