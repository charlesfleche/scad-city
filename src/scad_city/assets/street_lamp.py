"""Street lamps: thin pole, arm and a small lamp head."""

from __future__ import annotations

import math

from shapely.geometry import LineString

from ..mesh import LIT_COLOR, Model
from ..palette import hex_color, shade
from .base import AssetType, Param, Part, Shape
from .road import WIDTHS

LAMP_ROADS = {"residential", "secondary", "tertiary", "primary", "unclassified", "living_street"}


class StreetLamp(AssetType):
    name = "street_lamp"
    layer = "street_furniture"
    kind = "instanced"
    geometry = "point"
    variant_names = ["heritage_acorn", "cobra_head", "twin_globe"]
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
        """Heritage lamps of Montreal: fluted cast base, tapered pole, scrolled brackets and acorn/globe
        lanterns (variant 0, 2) or the ubiquitous cobra-head cantilever (variant 1)."""
        h = params["height"]
        pole = hex_color(["#2f5a45", "#2b2d33", "#4a3a30"][variant % 3])
        trim = shade(pole, 1.5)
        glow = hex_color("#ffe38a")
        m = Model()
        m.cyl(pole, 0, 0, 0.32, 0.28, 0, 0.18, n=6, bottom=True)  # plinth
        m.cyl(trim, 0, 0, 0.27, 0.2, 0.18, 0.5, n=6)  # base
        m.cyl(pole, 0, 0, 0.24, 0.24, 0.5, 0.62, n=6)  # collar
        m.cyl(pole, 0, 0, 0.19, 0.11, 0.62, h - 0.4, n=6)  # tapered shaft
        m.cyl(trim, 0, 0, 0.15, 0.15, 1.6, 1.7, n=6)  # decorative ring
        m.cyl(trim, 0, 0, 0.14, 0.14, h - 0.9, h - 0.8, n=6)
        if variant == 1:  # cobra head
            m.cyl(pole, 0, 0, 0.12, 0.1, h - 0.4, h - 0.1, n=6)
            m.tube(pole, (0, 0, h - 0.3), (0.0, 0.8, h + 0.05), 0.07, 0.06, n=6, caps=False)
            m.tube(pole, (0, 0.8, h + 0.05), (0, 1.7, h + 0.0), 0.06, 0.05, n=6, caps=False)
            m.box(hex_color("#b9bdc4"), -0.2, 0.2, 1.4, 2.2, h - 0.12, h + 0.08)
            m.box(glow, -0.15, 0.15, 1.5, 2.1, h - 0.16, h - 0.12)
            m.lit.box(LIT_COLOR, -0.17, 0.17, 1.47, 2.13, h - 0.19, h - 0.12)  # lit lens (night, see sun.py)
        else:
            twin = variant == 2
            m.cyl(pole, 0, 0, 0.1, 0.08, h - 0.4, h - 0.2, n=6)
            arms = [(0.0, 1.0), (0.0, -1.0)] if twin else [(0.0, 1.0)]
            for ax, ay in arms:  # scrolled bracket
                m.tube(pole, (0, 0, h - 0.6), (ax, ay * 0.45, h - 0.85), 0.045, n=5, caps=False)
                m.tube(pole, (ax, ay * 0.45, h - 0.85), (ax, ay * 0.9, h - 0.55), 0.04, n=5, caps=False)
                m.tube(pole, (0, 0, h - 0.3), (ax, ay * 0.55, h - 0.4), 0.05, n=5, caps=False)
                m.tube(pole, (ax, ay * 0.55, h - 0.4), (ax, ay * 0.9, h - 0.55), 0.04, n=5, caps=False)
                lx, ly = ax, ay * 0.95
                m.cyl(pole, lx, ly, 0.13, 0.13, h - 0.55, h - 0.5, n=6)
                m.blob(glow, (lx, ly, h - 0.22), 0.24, 0.24, 0.3, n=8, rings=3)  # globe
                m.lit.blob(LIT_COLOR, (lx, ly, h - 0.22), 0.26, 0.26, 0.32, n=8, rings=3)  # lit globe (night)
                m.cyl(pole, lx, ly, 0.28, 0.06, h - 0.02, h + 0.22, n=6)  # acorn cap
                m.blob(pole, (lx, ly, h + 0.25), 0.07, n=6, rings=3)
            if not twin:  # top finial and banner arm
                m.blob(pole, (0, 0, h - 0.15), 0.1, n=6, rings=3)
                m.tube(pole, (0, 0, h - 2.0), (-0.7, 0, h - 2.0), 0.03, n=4, caps=False)
                m.box(hex_color("#e4572e"), -0.66, -0.16, -0.015, 0.015, h - 3.3, h - 2.05)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        """One lamp every ~32 m along roads (alternating sides), skipping spots near OSM lamps."""
        existing = [s.rings[0][0] for s in shapes_by_asset.get(self.name, [])]
        out = []
        for r in shapes_by_asset.get("road", []):
            if r.params.get("highway") not in LAMP_ROADS or r.params.get("bridge"):  # elevated decks are not on the ground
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
