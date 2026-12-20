"""Railway tracks: ballast strip with a darker rail bed."""

from __future__ import annotations

import shapely
from shapely.geometry import LineString

from .. import ground_ctx
from shapely.ops import unary_union

from ..palette import hex_color
from ..trim import extrude_geom_nb as extrude_geom
from . import bridge as bridge_mod
from .base import AssetType, Param, Part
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
    params = [
        Param("highway", str, "rail", "Marker for the deck code: rail", from_osm=True),
        Param("bridge", bool, False, "OSM bridge=yes: on the terrain a deck with piers (bridge.py)", from_osm=True),
        Param("layer", int, 0, "OSM layer", range=(0, 0), from_osm=True),
        Param("name", str, "", "OSM name of the bridge", from_osm=True),
        Param("structure", str, "", "Bridge type: girder box truss cantilever arch", choices=["", *bridge_mod.STRUCTURES], from_osm=True),
    ]

    def overpass(self):
        return ['way["railway"~"^(rail|light_rail|tram|siding|spur)$"]["tunnel"!="yes"]']

    def match(self, tags):
        if tags.get("tunnel") not in (None, "", "no"):  # the Mont-Royal tunnel is not on the surface
            return False
        return tags.get("railway") in ("rail", "light_rail", "tram", "siding", "spur")

    def osm_params(self, tags):
        out = {"width": 4.0}
        if tags.get("bridge") not in (None, "", "no"):
            out.update(bridge=True, highway="rail")
            layer = str(tags.get("layer", "")).lstrip("+")
            if layer.isdigit():
                out["layer"] = int(layer)
            if tags.get("name") and bridge_mod.named(tags["name"]):
                out["name"] = tags["name"]
            if bridge_mod.structure_of(tags):
                out["structure"] = bridge_mod.structure_of(tags)
        return out

    def prepare(self, by_type):
        bridge_mod.prepare(by_type.get("railway", []), by_type.get("water", []), rail=True)

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        terrain = ground_ctx.active()
        decks = [s for s in shapes if terrain and bridge_mod.wants_deck(s["params"])]
        shapes = [s for s in shapes if s not in decks]
        deck_parts = bridge_mod.build(decks, ext, water, rail=True) if decks else []
        if not shapes:
            return deck_parts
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
        bed, rails = bed.simplify(0.1), rails.simplify(0.03)
        if ground_ctx.active():  # vertices every 6 m along the outline: a 1 km strip triangulates into short triangles
            bed, rails = shapely.segmentize(bed, 6.0), shapely.segmentize(rails, 6.0)
        return ([Part(s, hex_color(BED)) for s in extrude_geom(bed, 0, 0.16)]
                + [Part(s, hex_color(RAIL)) for s in extrude_geom(rails, 0.16, 0.28)] + deck_parts)

    def sample(self, rng):
        mk = lambda pts: {"rings": [pts], "params": {}}
        return ([mk([(-40, -6), (40, -6)]), mk([(-40, 6), (40, 4)])],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Railway())
