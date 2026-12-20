"""Shared logic of the building asset types: classification, height, footprint helpers."""

from __future__ import annotations

import re

from shapely.geometry import Polygon

from ..mesh import box, cylinder, extrude_geom
from ..palette import ROOF, hex_color, shade
from .base import AssetType, Param, Part

LEVEL_HEIGHT = 3.2


def classify(tags: dict) -> str | None:
    """OSM tags -> building asset type name (None if not a building)."""
    b = tags.get("building")
    if not b or b == "no":
        return None
    text = " ".join([b, tags.get("amenity", ""), tags.get("shop", ""), tags.get("office", ""),
                     tags.get("man_made", ""), tags.get("name", "")]).lower()
    if tags.get("amenity") in ("place_of_worship", "townhall", "school", "library", "fire_station",
                               "community_centre", "college", "university", "hospital") \
            or b in ("church", "cathedral", "chapel", "civic", "public", "school", "hospital",
                     "government", "religious", "temple", "mosque", "synagogue"):
        return "building_civic"
    if b in ("industrial", "warehouse", "manufacture", "factory", "hangar") or "industr" in text:
        return "building_industrial"
    if b in ("commercial", "retail", "office", "supermarket", "kiosk", "hotel") \
            or tags.get("shop") or tags.get("office"):
        return "building_commercial"
    return "building_residential"


def parse_height(tags: dict) -> float | None:
    """`height` (meters) or `building:levels` x 3.2 m, if present."""
    h = tags.get("height")
    if h:
        m = re.match(r"\s*([\d.]+)", h)
        if m:
            return float(m.group(1))
    lv = tags.get("building:levels")
    if lv:
        m = re.match(r"\s*([\d.]+)", lv)
        if m:
            return round(float(m.group(1)) * LEVEL_HEIGHT, 1)
    return None


def footprint_polygon(params: dict) -> Polygon:
    """Footprint (centered on its centroid) stored in params['footprint']."""
    rings = params["footprint"]
    return Polygon(rings[0], rings[1:])


class BuildingBase(AssetType):
    """Extruded footprint with plinth, walls, cornice slab. Subclasses set palette/ranges."""

    kind = "footprint"
    geometry = "polygon"
    height_range = (7.0, 12.0)
    palette: list[str] = []
    min_area = 12.0
    layer = ""
    variant_count = 3
    sample_scale = 1.0

    def __init__(self):
        self.params = [Param("height", float, sum(self.height_range) / 2, "Wall height in meters",
                             range=self.height_range, from_svg=True)]

    def overpass(self):
        return ['way["building"]', 'relation["building"]']

    def match(self, tags):
        return classify(tags) == self.name

    def svg_params(self, tags):
        h = parse_height(tags)
        return {"height": h} if h else {}

    def to_svg(self, el, osm, proj):
        shapes = super().to_svg(el, osm, proj)
        out = []
        for s in shapes:
            poly = Polygon(s.rings[0], s.rings[1:]).simplify(0.3)
            if poly.is_empty or poly.geom_type != "Polygon" or poly.area < self.min_area:
                continue
            s.rings = [list(poly.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in poly.interiors]
            out.append(s)
        return out

    # -- geometry ---------------------------------------------------------------
    def wall_color(self, variant, rng):
        c = hex_color(self.palette[variant % len(self.palette)])
        return shade(c, rng.uniform(0.95, 1.05))

    def build(self, params, variant, rng):
        poly = footprint_polygon(params)
        h = params["height"]
        wall = self.wall_color(variant, rng)
        parts = []
        self.add_body(parts, poly, h, wall, variant, rng)
        # cornice / flat roof slab, slightly oversized
        roof = poly.buffer(0.2, join_style=2)
        for s in extrude_geom(roof, h, h + 0.4):
            parts.append(Part(s, shade(wall, 0.72)))
        self.add_roof_details(parts, poly, h, variant, rng)
        return parts

    def add_body(self, parts, poly, h, wall, variant, rng):
        for s in extrude_geom(poly.buffer(0.12, join_style=2), 0, 0.7):
            parts.append(Part(s, shade(wall, 0.65)))  # plinth
        for s in extrude_geom(poly, 0.7, h):
            parts.append(Part(s, wall))

    def add_roof_details(self, parts, poly, h, variant, rng):
        """Variant >= 1: a small rooftop box (stair head / vent)."""
        if variant >= 1 and poly.area > 40:
            p = poly.representative_point()
            parts.append(Part(box(2.2, 2.2, 1.3, (p.x, p.y, h + 0.4)), shade(hex_color("#8a8480"), 1.0)))
