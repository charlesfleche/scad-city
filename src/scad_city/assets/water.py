"""Water (canal, river): slabs sitting below the ground level."""

from __future__ import annotations

from shapely.ops import unary_union

from .. import palette
from ..mesh import extrude_geom
from .base import AssetType, Part
from .ground import rings_to_polygon


class Water(AssetType):
    name = "water"
    layer = "water"
    kind = "aggregate"
    geometry = "polygon"
    variant_count = 1
    svg_color = "#4aa3d8"
    params: list = []

    def overpass(self):
        return ['way["natural"="water"]', 'relation["natural"="water"]', 'way["waterway"="riverbank"]']

    def match(self, tags):
        return tags.get("natural") == "water" or tags.get("waterway") == "riverbank"

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        geom = unary_union([rings_to_polygon(s["rings"]) for s in shapes]).intersection(ext)
        return [Part(s, palette.WATER) for s in extrude_geom(geom, -0.55, -0.3)]

    def sample(self, rng):
        return ([{"rings": [[(-40, -8), (40, -8), (40, 8), (-40, 8)]], "params": {}}],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Water())
