"""Residential buildings: Montreal plexes (brick, flat roof)."""

from __future__ import annotations

from .. import palette
from .building import BuildingBase


class ResidentialBuilding(BuildingBase):
    name = "building_residential"
    layer = "residential"
    height_range = (7.0, 11.5)
    palette = palette.BRICK + palette.CREAM[:2]
    svg_color = "#d98a6a"
    sample_scale = 1.0


if __name__ == "__main__":
    from .base import script_main
    script_main(ResidentialBuilding())
