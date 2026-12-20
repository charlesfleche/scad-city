"""Industrial buildings: big brick/steel boxes, rooftop vents, optional chimney."""

from __future__ import annotations

from ..mesh import box, cylinder
from ..palette import hex_color
from .base import Part
from .building import BuildingBase


class IndustrialBuilding(BuildingBase):
    name = "building_industrial"
    layer = "industrial"
    height_range = (8.0, 18.0)
    palette = ["#a85d45", "#8f9aa6", "#b9a68c", "#7d8a97"]
    svg_color = "#8f9aa6"
    sample_scale = 2.5

    def add_roof_details(self, parts, poly, h, variant, rng):
        if poly.area < 60:
            return
        for _ in range(2):
            p = poly.representative_point()
            parts.append(Part(box(3, 3, 1.6, (p.x, p.y, h + 0.4)), hex_color("#7d7d85")))
        if variant == 2:
            p = poly.centroid
            parts.append(Part(cylinder(0.9, 9, (p.x, p.y, h + 0.4)), hex_color("#9b4a3a")))


if __name__ == "__main__":
    from .base import script_main
    script_main(IndustrialBuilding())
