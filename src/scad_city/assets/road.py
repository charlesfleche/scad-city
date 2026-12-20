"""Roads: highway centerlines buffered by class width, with sidewalks."""

from __future__ import annotations

from shapely.geometry import LineString
from shapely.ops import unary_union

from .. import palette
from ..mesh import extrude_geom
from .base import AssetType, Param, Part
from .ground import rings_to_polygon

WIDTHS = {"motorway": 20, "trunk": 16, "primary": 14, "secondary": 12, "tertiary": 10,
          "unclassified": 8, "residential": 8, "living_street": 6, "service": 4.5,
          "motorway_link": 8, "trunk_link": 8, "primary_link": 8, "secondary_link": 8,
          "tertiary_link": 8}
NO_SIDEWALK = {"service", "motorway", "motorway_link", "trunk_link"}


class Road(AssetType):
    name = "road"
    layer = "roads"
    kind = "aggregate"
    geometry = "line"
    variant_count = 1
    svg_color = "#6a6f7c"
    params = [
        Param("highway", str, "residential", "OSM highway class", choices=sorted(WIDTHS), from_svg=True),
        Param("width", float, 8.0, "Carriageway width in meters", range=(4, 20), from_svg=True),
        Param("sidewalk", float, 2.2, "Sidewalk width on each side (m)", range=(2.2, 2.2)),
    ]

    def overpass(self):
        return ['way["highway"~"^(' + "|".join(WIDTHS) + ')$"]["tunnel"!="yes"]["area"!="yes"]']

    def match(self, tags):
        return tags.get("highway") in WIDTHS

    def svg_params(self, tags):
        hw = tags["highway"]
        w = WIDTHS[hw]
        if tags.get("lanes", "").isdigit() and hw not in ("service",):
            w = max(w, int(tags["lanes"]) * 3.2 + 1)
        return {"highway": hw, "width": float(w)}

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        bufs, walk_bufs = [], []
        for sh in shapes:
            w = float(sh["params"].get("width", 8))
            line = LineString(sh["rings"][0])
            bufs.append(line.buffer(w / 2, cap_style=2, join_style=1, quad_segs=2))
            if sh["params"].get("highway") not in NO_SIDEWALK:
                walk_bufs.append(line.buffer(w / 2 + params["sidewalk"], cap_style=2, join_style=1, quad_segs=2))
        road = unary_union(bufs).intersection(ext).simplify(0.1)
        parts = [Part(s, palette.ASPHALT) for s in extrude_geom(road, 0, 0.08)]
        if walk_bufs:
            walk = unary_union(walk_bufs).difference(unary_union(bufs)).intersection(ext).simplify(0.1)
            if water:
                walk = walk.difference(unary_union([rings_to_polygon(w["rings"]) for w in water]))
            parts += [Part(s, palette.SIDEWALK) for s in extrude_geom(walk, 0, 0.16)]
        return parts

    def sample(self, rng):
        mk = lambda pts, hw: {"rings": [pts], "params": {"highway": hw, "width": WIDTHS[hw]}}
        return ([mk([(-40, 0), (40, 0)], "secondary"), mk([(0, -40), (0, 40)], "residential"),
                 mk([(-40, -30), (-10, -10), (20, 30)], "service")],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Road())
