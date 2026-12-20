"""Railway tracks: ballast strip with a darker rail bed."""

from __future__ import annotations

from shapely.geometry import LineString
from shapely.ops import unary_union

from ..palette import hex_color
from ..trim import extrude_geom_nb as extrude_geom
from .base import AssetType, Part
from .ground import rings_to_polygon

BED = "#9a9284"  # gravel
RAIL = "#3b3b44"


class Railway(AssetType):
    name = "railway"
    layer = "railway"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#3a3a42"
    params: list = []

    def overpass(self):
        return ['way["railway"~"^(rail|light_rail|tram|siding|spur)$"]["tunnel"!="yes"]']

    def match(self, tags):
        return tags.get("railway") in ("rail", "light_rail", "tram", "siding", "spur")

    def osm_params(self, tags):
        return {"width": 4.0}

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        lines = [LineString(s["rings"][0]) for s in shapes]
        bed = unary_union([l.buffer(1.9, cap_style=2, quad_segs=2) for l in lines]).intersection(ext)
        rails = []
        for l in lines:
            for off in (0.72, -0.72):
                try:
                    rails.append(l.offset_curve(off).buffer(0.1, cap_style=2, quad_segs=1))
                except Exception:
                    pass
        rails = unary_union(rails).intersection(ext)
        return ([Part(s, hex_color(BED)) for s in extrude_geom(bed.simplify(0.1), 0, 0.16)]
                + [Part(s, hex_color(RAIL)) for s in extrude_geom(rails.simplify(0.03), 0.16, 0.28)])

    def sample(self, rng):
        mk = lambda pts: {"rings": [pts], "params": {}}
        return ([mk([(-40, -6), (40, -6)]), mk([(-40, 6), (40, 4)])],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Railway())
