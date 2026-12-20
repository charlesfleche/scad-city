"""Trees: cylinder trunk + sphere (or cone) canopy, deliberately low-poly."""

from __future__ import annotations

from shapely.geometry import Point
from shapely.geometry import Polygon

from ..mesh import cone, cylinder, sphere
from ..palette import TRUNK, hex_color, shade
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .ground import PARKS, rings_to_polygon

GREEN_CLASSES = PARKS | {"forest", "wood"}


class Tree(AssetType):
    name = "tree"
    layer = "vegetation"
    kind = "instanced"
    geometry = "point"
    variant_names = ["round", "round_large", "round_small", "columnar", "conifer", "autumn_maple", "light_round", "conifer_tall"]
    variant_count = 8
    guide_color = "#2f9e44"
    guide_radius = 3.0
    tolerance = 0.9
    angular = 1.7
    params = [
        Param("height", float, 8.5, "Total tree height (m)", range=(7.0, 11.0)),
        Param("shape", str, "round", "Canopy shape", choices=["round", "round", "cone"]),
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360),
              from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only (stylized 1.3x exaggeration)", range=(1.1, 1.55),
              from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["natural"="tree"]']

    def match(self, tags):
        return tags.get("natural") == "tree"

    # variant -> (style, canopy colors bottom/mid/top, size factor)
    STYLES = [
        ("round", ["#2f9a52", "#4fb85a", "#7fd65a"], 1.0),
        ("round", ["#3a9a5a", "#58bf62", "#8bdc62"], 1.25),
        ("round", ["#2b8a5e", "#3fa66b", "#6cc77a"], 0.8),
        ("column", ["#2f9a52", "#4fb85a", "#77d05a"], 1.0),
        ("cone", ["#1f7a4a", "#2f9a5a", "#4cb86a"], 1.0),
        ("round", ["#c9822c", "#e0a43c", "#f2cf5a"], 1.0),
        ("round", ["#44a860", "#70c85a", "#a5dc5c"], 1.1),
        ("cone", ["#256f48", "#34915a", "#52b46c"], 1.3),
    ]

    def build(self, params, variant, rng):
        style, cols, k = self.STYLES[variant % len(self.STYLES)]
        cols = [hex_color(c) for c in cols]
        h = params["height"] * k * rng.uniform(0.95, 1.05)
        parts = [Part(cylinder(0.3 + h * 0.012, h * 0.45), TRUNK)]
        if style == "cone":
            for i, (rb, z, ch) in enumerate([(0.34, 0.18, 0.4), (0.26, 0.42, 0.36), (0.17, 0.66, 0.34)]):
                parts.append(Part(cone(h * rb, 0.05, h * ch, (0, 0, h * z)), cols[i]))
        elif style == "column":
            r = h * 0.25
            for i, z in enumerate([0.32, 0.55, 0.78]):
                parts.append(Part(sphere(r * (1.1 - 0.17 * i), (0, 0, h * z)), cols[i]))
        else:
            r = h * 0.3
            zc = h * 0.62
            parts.append(Part(sphere(r, (0, 0, zc - r * 0.25)), cols[0]))
            parts.append(Part(sphere(r * 0.8, (r * 0.55, r * 0.3, zc + r * 0.1)), cols[1]))
            parts.append(Part(sphere(r * 0.75, (-r * 0.45, -r * 0.3, zc + r * 0.25)), cols[1]))
            parts.append(Part(sphere(r * 0.65, (0, 0, zc + r * 0.65)), cols[2]))
        return parts

    def generate(self, shapes_by_asset, seed):
        """Scatter trees in parks as sparse clumps (deterministic, >= MIN_DIST apart, off roads/paths)."""
        from shapely.geometry import LineString
        from shapely.ops import unary_union

        MIN_DIST, CLUMP_STEP = 9.0, 34.0
        out = []
        placed = [s.rings[0][0] for s in shapes_by_asset.get(self.name, [])]
        lines = []
        for r in shapes_by_asset.get("road", []):
            try:
                lines.append(LineString(r.rings[0]).buffer(float(r.params.get("width", 4)) / 2 + 1.5))
            except Exception:
                pass
        roads = unary_union(lines) if lines else None
        for g in shapes_by_asset.get("ground", []):
            if g.params.get("landuse") not in GREEN_CLASSES or g.params.get("landuse") == "pitch":
                continue
            poly = rings_to_polygon(g.rings).buffer(-2.5)
            if poly.is_empty:
                continue
            if roads is not None:
                poly = poly.difference(roads)
            rng = make_rng(seed, "tree-scatter", g.id)
            x0, y0, x1, y1 = poly.bounds
            n = 0
            y = y0
            while y < y1:
                x = x0
                while x < x1:
                    cx, cy = x + rng.uniform(0, CLUMP_STEP), y + rng.uniform(0, CLUMP_STEP)
                    x += CLUMP_STEP
                    if rng.random() > 0.38:
                        continue
                    for _ in range(rng.randint(1, 4)):
                        p = Point(cx + rng.uniform(-8, 8), cy + rng.uniform(-8, 8))
                        if poly.contains(p) and all((p.x - ex) ** 2 + (p.y - ey) ** 2 >= MIN_DIST ** 2
                                                    for ex, ey in placed):
                            placed.append((p.x, p.y))
                            out.append(Shape("point", [[(p.x, p.y)]], {}, f"scatter/tree/{g.id}/{n}", self.name))
                            n += 1
                y += CLUMP_STEP
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Tree())
