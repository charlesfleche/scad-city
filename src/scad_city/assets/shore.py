"""Streams, ditches and drains (`waterway=stream|ditch|drain`): a shallow channel ribbon in an earth bank, draped on the
terrain. Rivers, lakes and canals are the `water` polygons (`water.py`, which also adds the riprap along natural banks)."""

from __future__ import annotations

import shapely
from shapely.geometry import LineString
from shapely.ops import unary_union

from .. import ground_ctx
from ..mesh import flat_parts
from ..palette import hex_color
from .base import AssetType, Param
from .ground import rings_to_polygon

CHANNEL = "#5cc9e6"
CHANNEL_DEEP = "#3fb0d8"
BANK = "#8d8068"
WIDTHS = {"stream": 2.4, "ditch": 1.6, "drain": 1.2}


class Stream(AssetType):
    name = "stream"
    layer = "waterways"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#4aa3d8"
    params = [
        Param("waterway", str, "stream", "OSM waterway class", choices=sorted(WIDTHS), from_osm=True),
        Param("width", float, 2.4, "Channel width in meters (OSM `width` when tagged)", range=(0.8, 8), from_osm=True),
    ]

    def overpass(self):
        return ['way["waterway"~"^(stream|ditch|drain)$"]["tunnel"!="yes"]["tunnel"!="culvert"]']

    def match(self, tags):
        return tags.get("waterway") in WIDTHS and tags.get("tunnel") in (None, "", "no")

    def osm_params(self, tags):
        w = WIDTHS[tags["waterway"]]
        try:
            w = max(0.8, min(8.0, float(str(tags.get("width", w)).split()[0])))
        except ValueError:
            pass
        return {"waterway": tags["waterway"], "width": float(w)}

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(w["rings"]) for w in water]).buffer(1.0) if water else None
        banks, chans, deep = [], [], []
        for s in shapes:
            line = LineString(s["rings"][0])
            if line.length < 1.0:
                continue
            w = float(s["params"].get("width", 2.4))
            banks.append(line.buffer(w / 2 + 0.9, cap_style=2, join_style=1, quad_segs=2))
            chans.append(line.buffer(w / 2, cap_style=2, join_style=1, quad_segs=2))
            deep.append(line.buffer(w / 4, cap_style=2, join_style=1, quad_segs=1))
        parts = []
        terrain = ground_ctx.active()
        for geoms, z, col in ((banks, 0.03, BANK), (chans, 0.05, CHANNEL), (deep, 0.06, CHANNEL_DEEP)):
            if not geoms:
                continue
            g = unary_union(geoms).intersection(ext)
            if wat is not None:
                g = g.difference(wat)
            g = g.buffer(0).simplify(0.08)
            if g.is_empty:
                continue
            if terrain:  # long ribbons triangulate into short triangles
                g = shapely.segmentize(g, 6.0)
            parts += flat_parts(g, z, hex_color(col))
        return parts

    def sample(self, rng):
        mk = lambda pts, w, k: {"rings": [pts], "params": {"waterway": k, "width": w}}
        return ([mk([(-40, -20), (-15, -10), (10, -14), (40, 6)], 2.4, "stream"), mk([(-40, 20), (40, 24)], 1.6, "ditch")],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Stream())
