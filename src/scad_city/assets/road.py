"""Roads: carriageways (asphalt), raised sidewalks, footpaths/cycleways and zebra crossings.

Where a road crosses water it becomes a thick bridge deck.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from ..mesh import extrude_geom
from ..palette import hex_color
from .base import AssetType, Param, Part
from .ground import rings_to_polygon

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

ASPHALT = "#8a8780"
SIDEWALK = "#eee8d8"
PATH_SAND = "#e6cb8f"
CYCLE = "#d79a86"
STRIPE = "#fbf8ee"
PARKING = "#a8a49a"
CURB = 0.22
ROAD_TOP = 0.08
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
        Param("sidewalk", float, 2.4, "Sidewalk width on each side (m)", range=(2.4, 2.4)),
    ]

    def overpass(self):
        return ['way["highway"~"^(' + "|".join([*WIDTHS, *PATHS]) + ')$"]["tunnel"!="yes"]["area"!="yes"]']

    def match(self, tags):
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
        if tags.get("footway"):
            out["footway"] = tags["footway"]
        if tags.get("service") == "parking_aisle":
            out["service"] = "parking_aisle"
        return out

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(w["rings"]) for w in water]).buffer(0.8) if water else None
        sw = float(params["sidewalk"])
        car, walk, paths, cycle, cross, aisles = [], [], [], [], [], []
        for sh in shapes:
            p = sh["params"]
            hw = p.get("highway", "residential")
            line = LineString(sh["rings"][0])
            if line.length < 0.5:
                continue
            w = float(p.get("width", 7))
            if hw in PATHS:
                if p.get("footway") == "crossing":
                    cross.append(line)
                else:
                    (cycle if hw == "cycleway" else paths).append(line.buffer(w / 2, cap_style=2, quad_segs=1))
                continue
            if p.get("service") == "parking_aisle":  # stalls on both sides: one merged parking surface
                aisles.append(line.buffer(8.5, cap_style=2, join_style=1, quad_segs=2))
                continue
            car.append(line.buffer(w / 2, cap_style=2, join_style=1, quad_segs=2))
            if hw not in NO_SIDEWALK:
                walk.append(line.buffer(w / 2 + sw, cap_style=2, join_style=1, quad_segs=2))
        parts: list[Part] = []

        def add(geom, z0, z1, color):
            if geom is None or geom.is_empty:
                return
            geom = geom.intersection(ext).buffer(0).simplify(0.08)
            if wat is not None:  # bridge deck over water
                deck = geom.intersection(wat)
                geom = geom.difference(wat)
                parts.extend(Part(s, hex_color(color)) for s in extrude_geom(deck, DECK_BOTTOM, z1))
            parts.extend(Part(s, hex_color(color)) for s in extrude_geom(geom, z0, z1))

        if aisles:
            add(unary_union(aisles), 0, 0.045, PARKING)
        road = unary_union(car) if car else None
        if road is not None:
            add(road, 0, ROAD_TOP, ASPHALT)
            if walk:
                add(unary_union(walk).difference(road), 0, CURB, SIDEWALK)
        if paths:
            add(unary_union(paths), 0, 0.05, PATH_SAND)
        if cycle:
            add(unary_union(cycle), 0, 0.05, CYCLE)
        if cross:
            add(unary_union(_zebras(cross)), ROAD_TOP, ROAD_TOP + 0.03, STRIPE)
        return parts

    def sample(self, rng):
        mk = lambda pts, hw, **kw: {"rings": [pts], "params": {"highway": hw, "width": WIDTHS.get(hw) or PATHS[hw], **kw}}
        return ([mk([(-40, 0), (40, 0)], "secondary"), mk([(0, -40), (0, 40)], "residential"),
                 mk([(-40, -30), (-10, -10), (20, 30)], "service"), mk([(10, -35), (30, -10)], "footway"),
                 mk([(8, 10), (14, 10)], "footway", footway="crossing"),
                 mk([(-6, -18), (6, -18)], "footway", footway="crossing")],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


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
