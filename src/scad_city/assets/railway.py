"""Railway tracks: ballast strip with a darker rail bed."""

from __future__ import annotations

from shapely.geometry import LineString
from shapely.ops import unary_union

from .. import palette
from ..mesh import extrude_geom
from .base import AssetType, Part
from .ground import rings_to_polygon


class Railway(AssetType):
    name = "railway"
    layer = "railway"
    kind = "aggregate"
    geometry = "line"
    variant_count = 1
    svg_color = "#3a3a42"
    params: list = []

    def overpass(self):
        return ['way["railway"~"^(rail|light_rail|tram|siding|spur)$"]["tunnel"!="yes"]']

    def match(self, tags):
        return tags.get("railway") in ("rail", "light_rail", "tram", "siding", "spur")

    def svg_params(self, tags):
        return {"width": 4.0}

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        lines = [LineString(s["rings"][0]) for s in shapes]
        bed = unary_union([l.buffer(2.2, cap_style=2, quad_segs=2) for l in lines]).intersection(ext)
        core = unary_union([l.buffer(1.0, cap_style=2, quad_segs=2) for l in lines]).intersection(ext)
        return ([Part(s, palette.RAIL_BED) for s in extrude_geom(bed.simplify(0.1), 0, 0.14)]
                + [Part(s, palette.RAIL) for s in extrude_geom(core.simplify(0.1), 0.14, 0.2)])

    def sample(self, rng):
        mk = lambda pts: {"rings": [pts], "params": {}}
        return ([mk([(-40, -6), (40, -6)]), mk([(-40, 6), (40, 4)])],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Railway())
