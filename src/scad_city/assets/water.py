"""Water (canal, river): turquoise water well below ground level, framed by stone walls."""

from __future__ import annotations

from shapely.ops import unary_union

from ..palette import hex_color
from ..mesh import extrude_geom
from .base import AssetType, Part
from .ground import BANK, CANAL_BED, rings_to_polygon

WATER = "#33b3dc"  # saturated EoW cyan-blue
STONE = "#7f7d72"  # canal quay wall
LIP = "#c9c3b0"
WATER_LEVEL = -1.3
WALL_TOP = 0.0


class Water(AssetType):
    name = "water"
    layer = "water"
    kind = "aggregate"
    geometry = "polygon"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#4aa3d8"
    params: list = []

    def overpass(self):
        return ['way["natural"="water"]', 'relation["natural"="water"]', 'way["waterway"="riverbank"]']

    def match(self, tags):
        return tags.get("natural") == "water" or tags.get("waterway") == "riverbank"

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(s["rings"]) for s in shapes]).buffer(0)
        geom = wat.intersection(ext)
        wall = wat.buffer(BANK).difference(wat).intersection(ext)
        stone = hex_color(STONE)
        # bevelled lip: a light capping band on the quay wall, and a shallow darker band in the water
        shallow = wat.difference(wat.buffer(-1.2)).intersection(ext)
        return ([Part(s, stone) for s in extrude_geom(wall, CANAL_BED, WALL_TOP)]
                + [Part(s, hex_color(LIP)) for s in extrude_geom(wall, WALL_TOP, WALL_TOP + 0.08)]
                + [Part(s, hex_color("#5fd0e6")) for s in extrude_geom(shallow, WATER_LEVEL, WATER_LEVEL + 0.04)]
                + [Part(s, hex_color(WATER)) for s in extrude_geom(geom, CANAL_BED, WATER_LEVEL)])

    def sample(self, rng):
        return ([{"rings": [[(-40, -8), (40, -8), (40, 8), (-40, 8)]], "params": {}}],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Water())
