"""Civic buildings and churches: stone nave plus a box tower with a spire."""

from __future__ import annotations

import math

from ..mesh import box, cone, rotated
from ..palette import hex_color, shade
from .base import Part
from .building import BuildingBase


class CivicBuilding(BuildingBase):
    name = "building_civic"
    layer = "civic"
    height_range = (11.0, 17.0)
    palette = ["#c8c0ae", "#bdb5a2", "#d2cab8"]
    svg_color = "#8f7fd0"
    sample_scale = 1.6

    def add_roof_details(self, parts, poly, h, variant, rng):
        """Tower at one end of the long axis of the footprint."""
        mrr = list(poly.minimum_rotated_rectangle.exterior.coords)[:4]
        e0 = (mrr[1][0] - mrr[0][0], mrr[1][1] - mrr[0][1])
        e1 = (mrr[2][0] - mrr[1][0], mrr[2][1] - mrr[1][1])
        long_e, short_e = (e0, e1) if math.hypot(*e0) >= math.hypot(*e1) else (e1, e0)
        L, S = math.hypot(*long_e), math.hypot(*short_e)
        ux, uy = long_e[0] / L, long_e[1] / L
        c = poly.minimum_rotated_rectangle.centroid
        ts = max(2.5, min(5.5, S * 0.55))
        d = L / 2 - ts / 2 - 0.4
        sign = -1 if variant % 2 else 1
        cx, cy = c.x + sign * ux * d, c.y + sign * uy * d
        ang = math.degrees(math.atan2(uy, ux))
        th = h * 0.9 + 6
        tower = rotated(box(ts, ts, th, (cx, cy, h + 0.4)), ang, (cx, cy))
        parts.append(Part(tower, shade(hex_color(self.palette[variant % 3]), 0.92)))
        parts.append(Part(cone(ts * 0.75, 0.05, ts * 1.8, (cx, cy, h + 0.4 + th)),
                          hex_color(["#4f7f8f", "#6f5a8f", "#7f4f4f"][variant % 3])))


if __name__ == "__main__":
    from .base import script_main
    script_main(CivicBuilding())
