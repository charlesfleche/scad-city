"""Ground: base slab (the cull area) plus colored landuse/leisure polygons."""

from __future__ import annotations

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..palette import hex_color
from ..mesh import extrude_geom
from .base import AssetType, Param, Part

PARKS = {"park", "garden", "grass", "recreation_ground", "village_green", "meadow", "common"}
GREEN = PARKS | {"forest", "wood", "playground", "pitch", "cemetery", "scrub"}
LANDUSE_TAGS = {"residential", "industrial", "commercial", "retail", "railway", "cemetery",
                "grass", "forest", "meadow", "recreation_ground", "village_green", "construction",
                "brownfield", "parking"}
LEISURE_TAGS = {"park", "garden", "pitch", "playground", "common"}
# diorama colors (sRGB hex)
SOIL = "#7a5a3c"        # slab sides
TOPSOIL = "#b89a68"     # thin layer under the landuse colors (visible on the slab edge)
LANDUSE_COLORS = {
    "park": "#6cc556", "garden": "#6cc556", "grass": "#7fcf5e", "recreation_ground": "#8bd46a",
    "playground": "#b9df72", "pitch": "#5fc06a", "forest": "#4fae58", "wood": "#4fae58",
    "village_green": "#7fd05e", "cemetery": "#8fc97a", "meadow": "#9ad978", "scrub": "#7fc060",
    "parking": "#7a8090", "industrial": "#c4b8a2", "railway": "#9c9487", "retail": "#d9c0b4",
    "commercial": "#d9c9b4", "residential": "#b5d88a", "construction": "#d1b990",
    "brownfield": "#cdb98f", "default": "#b5d88a",
}
PRIORITY = {"residential": 1, "industrial": 1, "commercial": 1, "retail": 1, "railway": 1,
            "construction": 1, "brownfield": 1}  # everything else is drawn above (2-3)


BANK = 0.6  # canal wall thickness (m)
CANAL_BED = -2.4  # canal floor level (m)


def classify(tags: dict) -> str | None:
    if tags.get("leisure") in LEISURE_TAGS:
        return "park" if tags["leisure"] == "common" else tags["leisure"]
    if tags.get("amenity") == "parking":
        return "parking"
    if tags.get("landuse") in LANDUSE_TAGS:
        return tags["landuse"]
    if tags.get("natural") in ("grass", "wood", "scrub"):
        return "forest" if tags["natural"] == "wood" else "grass"
    return None


def rings_to_polygon(rings) -> Polygon:
    return Polygon(rings[0], rings[1:])


class Ground(AssetType):
    name = "ground"
    layer = "ground"
    kind = "aggregate"
    geometry = "polygon"
    variant_count = 1
    svg_color = "#9ad77a"
    params = [
        Param("landuse", str, "residential", "Land class of each polygon (per-shape SVG param)",
              choices=sorted(LANDUSE_COLORS), from_svg=True),
        Param("slab_depth", float, 8.0, "Thickness of the diorama base slab (m)", range=(8.0, 8.0)),
    ]

    def overpass(self):
        return ['way["landuse"]', 'relation["landuse"]', 'way["leisure"]', 'relation["leisure"]',
                'way["amenity"="parking"]', 'way["natural"~"^(grass|wood|scrub)$"]']

    def match(self, tags):
        return classify(tags) is not None

    def svg_params(self, tags):
        return {"landuse": classify(tags)}

    def svg_style(self, shape):
        c = LANDUSE_COLORS.get(shape.params.get("landuse"), LANDUSE_COLORS["default"])
        return f"fill:{c};fill-opacity:0.75;stroke:#555555;stroke-width:0.3"

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        """Diorama slab: soil block, a thin topsoil cap, then landuse tiles; the canal is carved
        out (water.py builds its walls and water on the same footprint)."""
        d = float(params["slab_depth"])
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(w["rings"]) for w in water]).buffer(BANK) if water else None
        land = ext.difference(wat) if wat is not None else ext
        parts = [Part(s, hex_color(SOIL)) for s in extrude_geom(ext, -d, CANAL_BED)]
        parts += [Part(s, hex_color(SOIL)) for s in extrude_geom(land, CANAL_BED, -0.4)]
        parts += [Part(s, hex_color(TOPSOIL)) for s in extrude_geom(land, -0.4, 0)]
        for sh in shapes:
            cls = sh["params"].get("landuse", "default")
            prio = PRIORITY.get(cls, 3 if cls in ("parking", "pitch", "playground") else 2)
            poly = rings_to_polygon(sh["rings"])
            poly = (poly if poly.is_valid else poly.buffer(0)).intersection(land)
            hexc = LANDUSE_COLORS.get(cls, LANDUSE_COLORS["default"])
            for s in extrude_geom(poly, 0, 0.012 * prio):
                parts.append(Part(s, hex_color(hexc)))
        return parts

    def sample(self, rng):
        ext = [(-40, -40), (40, -40), (40, 40), (-40, 40)]
        sh = [{"rings": [[(-35, -35), (0, -35), (0, 10), (-35, 10)]], "params": {"landuse": "park"}},
              {"rings": [[(5, -30), (35, -30), (35, 0), (5, 0)]], "params": {"landuse": "industrial"}},
              {"rings": [[(-30, 20), (30, 20), (30, 35), (-30, 35)]], "params": {"landuse": "residential"}},
              {"rings": [[(10, 5), (30, 5), (30, 15), (10, 15)]], "params": {"landuse": "parking"}}]
        water = [{"rings": [[(-40, 12), (40, 12), (40, 18), (-40, 18)]]}]
        return sh, ext, water


if __name__ == "__main__":
    from .base import script_main
    script_main(Ground())
