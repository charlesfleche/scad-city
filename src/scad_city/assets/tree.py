"""Trees: cylinder trunk + sphere (or cone) canopy, deliberately low-poly."""

from __future__ import annotations

from shapely.geometry import Point
from shapely.geometry import Polygon

from ..mesh import cone, cylinder, sphere
from ..palette import LEAVES, TRUNK, hex_color, shade
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .ground import PARKS, rings_to_polygon

GREEN_CLASSES = PARKS | {"forest", "wood"}


class Tree(AssetType):
    name = "tree"
    layer = "vegetation"
    kind = "instanced"
    geometry = "point"
    variant_count = 4
    svg_color = "#2f9e44"
    svg_radius = 3.0
    tolerance = 0.3
    angular = 0.9
    params = [
        Param("height", float, 8.0, "Total tree height (m)", range=(6.0, 12.0)),
        Param("shape", str, "round", "Canopy shape", choices=["round", "round", "cone"]),
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360),
              from_svg=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(0.85, 1.2),
              from_svg=True, placement=True),
    ]

    def overpass(self):
        return ['node["natural"="tree"]']

    def match(self, tags):
        return tags.get("natural") == "tree"

    def build(self, params, variant, rng):
        h = params["height"]
        leaf = shade(hex_color(LEAVES[variant % len(LEAVES)]), rng.uniform(0.92, 1.08))
        trunk_h = h * 0.4
        parts = [Part(cylinder(0.14 + h * 0.012, trunk_h + 0.5), TRUNK)]
        if params["shape"] == "cone":
            parts.append(Part(cone(h * 0.2, 0.05, h * 0.75, (0, 0, h * 0.25)), shade(leaf, 0.85)))
        else:
            r = h * 0.3
            parts.append(Part(sphere(r, (0, 0, trunk_h + r * 0.75)), leaf))
        return parts

    def generate(self, shapes_by_asset, seed):
        """Scatter trees (jittered grid, deterministic) inside parks."""
        out = []
        existing = [s.rings[0][0] for s in shapes_by_asset.get(self.name, [])]
        for g in shapes_by_asset.get("ground", []):
            if g.params.get("landuse") not in GREEN_CLASSES or g.params.get("landuse") == "pitch":
                continue
            poly = rings_to_polygon(g.rings).buffer(-2.0)
            if poly.is_empty:
                continue
            rng = make_rng(seed, "tree-scatter", g.id)
            step = 18.0
            x0, y0, x1, y1 = poly.bounds
            n = 0
            y = y0
            while y < y1:
                x = x0
                while x < x1:
                    p = Point(x + rng.uniform(0, step), y + rng.uniform(0, step))
                    if poly.contains(p) and rng.random() < 0.8 and not any(
                            (p.x - ex) ** 2 + (p.y - ey) ** 2 < 25 for ex, ey in existing):
                        out.append(Shape("point", [[(p.x, p.y)]], {}, f"scatter/tree/{g.id}/{n}", self.name))
                        n += 1
                    x += step
                y += step
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Tree())
