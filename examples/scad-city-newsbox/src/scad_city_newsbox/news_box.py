"""Newspaper vending box (Montreal sidewalks): a chunky box on a short base, with a coin slot and a roof."""

from __future__ import annotations

from scad_city.assets.base import AssetType, Param, Part
from scad_city.mesh import box, cylinder
from scad_city.palette import hex_color


class NewsBox(AssetType):
    name = "news_box"
    layer = "street_furniture"  # shares the layer with benches and lamps
    kind = "instanced"  # one shared library, one referencing prim per OSM node
    geometry = "point"
    variant_count = 3
    variant_names = ["blue_cabinet", "red_cabinet", "orange_drum"]  # shown in usdview's variant set
    guide_color = "#2b6cb0"  # displayColor of the flat guide in osm.usda
    guide_radius = 1.0  # radius (m) of the guide disc
    params = [
        Param("height", float, 1.35, "Box height (m)", range=(1.2, 1.5)),
        Param("width", float, 0.55, "Box width (m)", range=(0.45, 0.65)),
        Param("angle", float, 0.0, "Rotation around Z (deg)", range=(0, 360), from_osm=True,
              placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0),
              from_osm=True, placement=True),
    ]

    # Overpass QL statement (the bbox is added by `scad-city fetch`)
    def overpass(self):
        return ['node["vending"="newspapers"]']

    def match(self, tags):
        return tags.get("vending") == "newspapers"

    # to_guide() is inherited: a point shape carrying osm_params(); we have none to read from OSM.

    def build(self, params, variant, rng):
        h, w = params["height"], params["width"]
        red = hex_color(["#2b62b8", "#c8102e", "#e0832f"][variant % 3])
        dark = hex_color("#2c2c34")
        parts = [Part(box(w, w * 0.8, 0.12, (0, 0, 0)), dark)]  # base
        if variant == 2:  # rounded: a drum
            parts.append(Part(cylinder(w * 0.55, h - 0.12, (0, 0, 0.12)), red))
        else:  # square cabinet
            parts.append(Part(box(w, w * 0.8, h - 0.12, (0, 0, 0.12)), red))
        parts.append(Part(box(w * 0.7, 0.04, 0.07, (0, -w * 0.4 - 0.005, h - 0.35)), dark))  # slot
        parts.append(Part(box(w * 1.1, w * 0.9, 0.08, (0, 0, h)), hex_color("#9d0d24")))  # lid
        return parts
