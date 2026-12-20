"""Trees, Echoes-of-Wisdom style: short chunky trunk, stacked scalloped leaf layers (dark underside, light top), layered pines."""

from __future__ import annotations

from shapely.geometry import Point
from shapely.geometry import Polygon

import math

from ..mesh import Model
from ..palette import TRUNK, hex_color, shade
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .ground import PARKS, rings_to_polygon

GREEN_CLASSES = PARKS  # woods (forest, wood, scrub) are filled by forest.py


class Tree(AssetType):
    name = "tree"
    layer = "vegetation"
    kind = "instanced"
    geometry = "point"
    guide_color = "#2f9e44"
    guide_radius = 3.0
    tolerance = 0.5
    angular = 1.0
    params = [
        Param("height", float, 8.5, "Total tree height (m)", range=(7.0, 11.0)),
        Param("shape", str, "round", "Canopy shape", choices=["round", "round", "cone"]),
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360),
              from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only (stylized 1.3x exaggeration)", range=(0.85, 1.2),
              from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["natural"="tree"]']

    def match(self, tags):
        return tags.get("natural") == "tree"

    # variant -> (style, canopy colors under/side/top, size factor). EoW look: stacked scalloped leaf layers,
    # dark underside, light top, short chunky trunk (~170-230 triangles, shared by all instances).
    STYLES = [
        ("round", ["#2f7a3a", "#58b552", "#8ddb5e"], 1.0),
        ("round", ["#2f7a3a", "#5cb04a", "#90de60"], 1.25),
        ("round", ["#2c7a45", "#4aa85a", "#7bcb5a"], 0.8),
        ("column", ["#2f7a3a", "#58b552", "#8ddb5e"], 1.0),
        ("cone", ["#1f5f3a", "#2f8a4a", "#4cb86a"], 1.0),
        ("round", ["#a86a22", "#e0a43c", "#f4d060"], 1.0),
        ("round", ["#3c8f48", "#6cc055", "#a5e065"], 1.1),
        ("cone", ["#1c5535", "#2c7f48", "#48ad64"], 1.3),
        ("birch", ["#3c8f48", "#7ccb55", "#b4e870"], 1.0),
        ("wide", ["#2f7a3a", "#58b552", "#8ddb5e"], 1.0),
    ]
    variant_names = ["round", "round_large", "round_small", "columnar", "conifer", "autumn_maple", "light_round",
                     "conifer_tall", "birch", "honey_locust"]
    variant_count = 10

    def build(self, params, variant, rng):
        style, cols, k = self.STYLES[variant % len(self.STYLES)]
        under, side, top = (hex_color(c) for c in cols)
        h = params["height"] * k * rng.uniform(0.95, 1.05)
        m = Model()
        tr = 0.34 + h * 0.016  # chunky trunk
        bark = hex_color("#7a4b2c") if style != "birch" else hex_color("#e9e4d6")
        dark = shade(bark, 0.75)
        for i in range(3):  # root flare wedges
            a = i * 2.1 + 0.4
            m.tube(dark, (math.cos(a) * tr * 1.9, math.sin(a) * tr * 1.9, 0.02), (math.cos(a) * tr * 0.5, math.sin(a) * tr * 0.5, 0.5),
                   tr * 0.5, tr * 0.3, n=3, caps=False)
        if style == "cone":
            m.cyl(bark, 0, 0, tr * 1.1, tr * 0.7, 0, h * 0.25, n=7, top=False)
            tiers = 4
            for i in range(tiers):
                f = i / (tiers - 1)
                R = h * 0.36 * (1 - 0.62 * f) + 0.3
                z0 = h * (0.12 + 0.2 * i)
                m.layer(shade(side, 1 + 0.08 * f), top if f > 0.5 else shade(top, 0.9), shade(under, 0.9), 0, 0, z0, z0 + h * 0.22,
                        R, n=8, lobe=0.14, dome=0.0 if i < tiers - 1 else 1.3, taper=0.42 if i < tiers - 1 else 0.28,
                        rot=i * 0.4, rng=rng, droop=h * 0.05, under=i == 0)
        elif style == "column":
            m.cyl(bark, 0, 0, tr * 1.1, tr * 0.7, 0, h * 0.3, n=7, top=False)
            for i in range(4):
                f = i / 3
                R = h * 0.21 * (1.0 - 0.42 * f)
                z0 = h * (0.2 + 0.19 * i)
                m.layer(side, top, under, rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15), z0, z0 + h * 0.26, R, n=8,
                        lobe=0.15, dome=0.35, taper=0.7, rot=i * 0.5, rng=rng, under=i == 0)
        elif style == "birch":
            m.cyl(bark, 0, 0, tr * 0.8, tr * 0.5, 0, h * 0.62, n=6, top=False)
            for i in range(4):  # dark bark marks
                z = h * (0.1 + 0.13 * i)
                m.cyl((0.18, 0.17, 0.16), 0, 0, tr * 0.82, tr * 0.8, z, z + 0.12, n=6, top=False)
            for z0, R, ox, oy in ((0.42, 0.2, 0.05, 0), (0.55, 0.17, -0.12, 0.1), (0.7, 0.14, 0.1, -0.08)):
                m.layer(side, top, under, ox * h, oy * h, h * z0, h * (z0 + 0.22), h * R, n=8, lobe=0.16, dome=0.3, taper=0.72,
                        rot=z0 * 7, rng=rng)
        elif style == "wide":
            m.cyl(bark, 0, 0, tr * 1.1, tr * 0.8, 0, h * 0.42, n=7, top=False)
            for z0, R, ox, oy in ((0.34, 0.4, 0, 0), (0.44, 0.3, 0.22, 0.12), (0.5, 0.28, -0.2, -0.1), (0.6, 0.22, 0, 0)):
                m.layer(side, top, under, ox * h, oy * h, h * z0, h * (z0 + 0.14), h * R, n=10, lobe=0.15, dome=0.2, taper=0.82,
                        rot=z0 * 9, rng=rng)
        else:  # round: 3 stacked scalloped layers + 2 side lumps, hidden short trunk
            m.cyl(bark, 0, 0, tr * 1.1, tr * 0.8, 0, h * 0.42, n=7, top=False)
            for z0, R, ox, oy, n in ((0.26, 0.38, 0, 0, 10), (0.4, 0.3, 0.05, 0.02, 8), (0.56, 0.22, -0.03, 0.02, 8),
                                     (0.3, 0.2, 0.3, 0.12, 8)):
                m.layer(side, top, under, ox * h, oy * h, h * (z0 + 0.1), h * (z0 + 0.3), h * R, n=n, lobe=0.15, dome=0.25, taper=0.8,
                        rot=z0 * 8, rng=rng, under=z0 in (0.26, 0.3))  # undersides of the upper layers sit inside the lower ones
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        """Scatter trees in parks as sparse clumps (deterministic, >= MIN_DIST apart, off roads/paths)."""
        from shapely.geometry import LineString
        from shapely.ops import unary_union

        MIN_DIST, CLUMP_STEP = 9.0, 34.0
        out = []
        placed = [s.rings[0][0] for s in shapes_by_asset.get(self.name, [])]
        cells: dict = {}  # hash grid of `placed` (cell = MIN_DIST): only the 3x3 neighbours can be too close
        for ex, ey in placed:
            cells.setdefault((int(ex // MIN_DIST), int(ey // MIN_DIST)), []).append((ex, ey))
        lines = []
        for r in shapes_by_asset.get("road", []):
            try:
                lines.append(LineString(r.rings[0]).buffer(float(r.params.get("width", 4)) / 2 + 1.5))
            except Exception:
                pass
        woods = [rings_to_polygon(g.rings).buffer(0) for g in shapes_by_asset.get("ground", [])
                 if g.params.get("landuse") in ("forest", "wood")]
        if woods:
            lines.append(unary_union(woods))  # the forest clumps stand there: no extra park trees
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
                        ci, cj = int(p.x // MIN_DIST), int(p.y // MIN_DIST)
                        if poly.contains(p) and all((p.x - ex) ** 2 + (p.y - ey) ** 2 >= MIN_DIST ** 2
                                                    for i in (ci - 1, ci, ci + 1) for j in (cj - 1, cj, cj + 1)
                                                    for ex, ey in cells.get((i, j), ())):
                            placed.append((p.x, p.y))
                            cells.setdefault((ci, cj), []).append((p.x, p.y))
                            out.append(Shape("point", [[(p.x, p.y)]], {}, f"scatter/tree/{g.id}/{n}", self.name))
                            n += 1
                y += CLUMP_STEP
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Tree())
