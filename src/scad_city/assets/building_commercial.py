"""Commercial buildings: pastel upper floors over a darker storefront band."""

from __future__ import annotations

from ..mesh import extrude_geom
from ..palette import hex_color, shade
from .base import Part
from .building import BuildingBase


class CommercialBuilding(BuildingBase):
    name = "building_commercial"
    layer = "commercial"
    height_range = (6.0, 14.0)
    palette = ["#f2a7a0", "#9fd0e8", "#f5d68a", "#b7e0a8", "#d9b3e6"]
    svg_color = "#e8b04a"
    sample_scale = 1.4

    def add_body(self, parts, poly, h, wall, variant, rng):
        band = min(4.0, h * 0.45)
        shop = shade(hex_color(["#3f6f8f", "#6f4f8f", "#8f4f4f"][variant % 3]), 1.0)
        for s in extrude_geom(poly.buffer(0.1, join_style=2), 0, band):
            parts.append(Part(s, shop))
        for s in extrude_geom(poly, band, h):
            parts.append(Part(s, wall))


if __name__ == "__main__":
    from .base import script_main
    script_main(CommercialBuilding())
