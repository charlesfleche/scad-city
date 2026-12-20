"""Street lamps: thin pole, arm and a small lamp head."""

from __future__ import annotations

import math

from shapely.geometry import LineString

from ..mesh import box, cylinder
from ..palette import hex_color
from .base import AssetType, Param, Part, Shape
from .road import WIDTHS

LAMP_ROADS = {"residential", "secondary", "tertiary", "primary", "unclassified", "living_street"}


class StreetLamp(AssetType):
    name = "street_lamp"
    layer = "street_furniture"
    kind = "instanced"
    geometry = "point"
    variant_names = ["green_pole", "black_pole", "brown_pole"]
    variant_count = 3
    guide_color = "#f2c230"
    guide_radius = 1.2
    tolerance = 0.2
    angular = 1.2
    params = [
        Param("height", float, 5.5, "Pole height (m)", range=(4.8, 6.5)),
        Param("angle", float, 0.0, "Rotation around Z (deg): the arm points to +Y",
              from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0),
              from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["highway"="street_lamp"]']

    def match(self, tags):
        return tags.get("highway") == "street_lamp"

    def build(self, params, variant, rng):
        h = params["height"]
        pole = hex_color(["#2f5a45", "#2b2d33", "#4a3a30"][variant % 3])
        glow = hex_color("#ffe38a")
        return [Part(cylinder(0.28, 0.9), pole),
                Part(cylinder(0.14, h), pole),
                Part(box(0.2, 0.9, 0.2, (0, 0.45, h - 0.2)), pole),
                Part(box(0.8, 0.8, 0.85, (0, 0.9, h - 0.85)), glow),
                Part(box(0.55, 0.55, 0.15, (0, 0.9, h)), pole)]

    def generate(self, shapes_by_asset, seed):
        """One lamp every ~32 m along roads (alternating sides), skipping spots near OSM lamps."""
        existing = [s.rings[0][0] for s in shapes_by_asset.get(self.name, [])]
        out = []
        for r in shapes_by_asset.get("road", []):
            if r.params.get("highway") not in LAMP_ROADS:
                continue
            line = LineString(r.rings[0])
            off = float(r.params.get("width", 8)) / 2 + 1.1
            n = int(line.length // 32)
            for i in range(n):
                d = 16 + i * 32
                if d + 1 > line.length:
                    break
                p, q = line.interpolate(d), line.interpolate(d + 1)
                dx, dy = q.x - p.x, q.y - p.y
                ln = math.hypot(dx, dy) or 1
                dx, dy = dx / ln, dy / ln
                side = 1 if i % 2 == 0 else -1
                nx, ny = -dy * side, dx * side  # normal toward the lamp's side
                pos = (p.x + nx * off, p.y + ny * off)
                ax, ay = -nx, -ny  # arm points to the road
                angle = round(math.degrees(math.atan2(-ax, ay)), 1)
                if any((pos[0] - ex) ** 2 + (pos[1] - ey) ** 2 < 144 for ex, ey in existing):
                    continue
                out.append(Shape("point", [[pos]], {"angle": angle}, f"gen/lamp/{r.id}/{i}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(StreetLamp())
