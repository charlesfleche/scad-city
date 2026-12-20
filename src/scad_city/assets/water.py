"""Water (canal, river): turquoise water well below ground level, framed by stone walls."""

from __future__ import annotations

import math

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..palette import hex_color
from ..trim import extrude_geom_nb as extrude_geom
from .base import AssetType, Part
from .ground import BANK, CANAL_BED, rings_to_polygon

WATER = "#2fa6d4"  # mid cyan-blue
WATER_DEEP = "#2a92c8"
WATER_SHALLOW = "#5cc9e6"
FOAM = "#eefcfd"
RIPPLE = "#a9e6f4"
STONE = "#7f7d72"  # canal quay wall
LIP = "#c9c3b0"
WATER_LEVEL = -1.3
WALL_TOP = 0.0


class Water(AssetType):
    name = "water"
    layer = "water"
    kind = "aggregate"
    geometry = "polygon"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#4aa3d8"
    params: list = []

    def overpass(self):
        return ['way["natural"="water"]', 'relation["natural"="water"]', 'way["waterway"="riverbank"]']

    def match(self, tags):
        return tags.get("natural") == "water" or tags.get("waterway") == "riverbank"

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(s["rings"]) for s in shapes]).buffer(0)
        geom = wat.intersection(ext)
        wall = wat.buffer(BANK).difference(wat).intersection(ext)
        stone = hex_color(STONE)
        lip = [Part(s, hex_color(LIP)) for s in extrude_geom(wall, WALL_TOP, WALL_TOP + 0.08)]
        parts = [Part(s, stone) for s in extrude_geom(wall, CANAL_BED, WALL_TOP)] + lip
        parts += [Part(s, hex_color(WATER)) for s in extrude_geom(geom, CANAL_BED, WATER_LEVEL)]

        def layer(g, color, dz):
            g = g.intersection(ext).simplify(0.05)
            return [Part(s, hex_color(color)) for s in extrude_geom(g, WATER_LEVEL + dz - 0.02, WATER_LEVEL + dz)]

        # depth gradient: deeper blue core, light shallow band along the banks, thin foam line at the wall
        parts += layer(wat.buffer(-4.0, 2), WATER_DEEP, 0.02)
        parts += layer(wat.difference(wat.buffer(-3.5, 2)), WATER_SHALLOW, 0.03)
        parts += layer(wat.difference(wat.buffer(-1.6, 2)), "#b4ecf2", 0.04)
        parts += layer(wat.difference(wat.buffer(-0.45, 2)), FOAM, 0.05)
        # sparse seeded ripple lozenges on the open water
        field = wat.buffer(-2.0)
        if not field.is_empty:
            n = min(int(field.area / 55), 500)
            minx, miny, maxx, maxy = field.bounds
            ripples, tries = [], 0
            while len(ripples) < n and tries < n * 20:
                tries += 1
                x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
                L, W = rng.uniform(1.2, 2.4), rng.uniform(0.16, 0.26)
                ang = rng.uniform(-0.25, 0.25)
                c, sn = math.cos(ang), math.sin(ang)
                pts = [(x + c * dx - sn * dy, y + sn * dx + c * dy)
                       for dx, dy in ((-L, 0), (0, -W), (L, 0), (0, W))]
                poly = Polygon(pts)
                if field.contains(poly):
                    ripples.append(poly)
            if ripples:
                parts += layer(unary_union(ripples), RIPPLE, 0.08)
        return parts

    def sample(self, rng):
        return ([{"rings": [[(-40, -8), (40, -8), (40, 8), (-40, 8)]], "params": {}}],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


if __name__ == "__main__":
    from .base import script_main
    script_main(Water())
