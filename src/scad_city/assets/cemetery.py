"""Cemetery scatter props: headstones, crosses, obelisks and small mausoleums on `landuse=cemetery` land.

`Gravestone` is an instanced library (6 named variants shared by every stone, so tens of thousands cost
nothing); `generate()` (called by `import`) lays them out in rows over each cemetery polygon: rows follow the
long axis of the polygon, stones face the same way, a few gaps and jitter, never on a road or path or inside
a building. The count is capped per polygon (the spacing grows for huge cemeteries) so a tile stays cheap.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from ..palette import hex_color, shade
from ..util import make_rng
from .base import AssetType, Shape
from .building import Builder
from .ground import rings_to_polygon
from .life_util import placement_params
from .street_util import facing_angle

C = hex_color
VARIANTS = ["rounded_headstone", "cross_stone", "obelisk", "flat_slab", "granite_stele", "mausoleum"]
WEIGHTS = [0.55, 0.14, 0.03, 0.14, 0.14]  # the mausoleum is placed separately (rare)
ROW_STEP, COL_STEP, MAX_PER_POLYGON = 4.6, 3.6, 20000


class Gravestone(AssetType):
    name = "gravestone"
    layer = "cemetery"
    kind = "instanced"
    geometry = "point"
    guide_color = "#8a8d93"
    guide_radius = 0.6
    tolerance = 0.3
    angular = 1.4
    variant_names = list(VARIANTS)
    variant_count = len(VARIANTS)
    params = placement_params()

    def build(self, params, variant, rng):
        b = Builder()
        o, t, n = (0.0, 0.0), (1.0, 0.0), (0.0, 1.0)  # front on +Y
        stone = [C("#b5b2a8"), C("#9a9a98"), C("#c8c4b8"), C("#8f8f94"), C("#6f6f76"), C("#d3cdbd")][variant % 6]
        base = shade(stone, 0.82)
        if variant == 0:  # rounded top headstone
            b.box(o, t, n, -0.45, 0.45, -0.25, 0.25, 0.0, 0.12, base)
            b.prism(o, t, n, [(-0.35, 0.12), (0.35, 0.12), (0.35, 0.75), (0.25, 0.95), (0.0, 1.05), (-0.25, 0.95), (-0.35, 0.75)],
                    -0.09, 0.09, stone)
        elif variant == 1:  # cross
            b.box(o, t, n, -0.5, 0.5, -0.3, 0.3, 0.0, 0.18, base)
            b.box(o, t, n, -0.09, 0.09, -0.08, 0.08, 0.18, 1.5, stone)
            b.box(o, t, n, -0.4, 0.4, -0.08, 0.08, 0.95, 1.13, stone)
        elif variant == 2:  # obelisk
            b.box(o, t, n, -0.6, 0.6, -0.6, 0.6, 0.0, 0.35, base)
            b.box(o, t, n, -0.42, 0.42, -0.42, 0.42, 0.35, 0.7, shade(stone, 0.92))
            b.column((0, 0), 0.3, 0.07, 0.7, 2.6, stone, n=4, rot=math.pi / 4)
        elif variant == 3:  # flat slab with a small back stone
            b.box(o, t, n, -0.5, 0.5, -0.9, 0.9, 0.0, 0.14, stone)
            b.box(o, t, n, -0.4, 0.4, 0.55, 0.75, 0.14, 0.6, shade(stone, 1.05))
        elif variant == 4:  # tall granite stele with a cap
            b.box(o, t, n, -0.55, 0.55, -0.3, 0.3, 0.0, 0.2, base)
            b.box(o, t, n, -0.4, 0.4, -0.12, 0.12, 0.2, 1.25, stone)
            b.prism(o, t, n, [(-0.43, 1.25), (0.43, 1.25), (0.0, 1.5)], -0.14, 0.14, shade(stone, 1.1))
        else:  # small mausoleum: temple front with columns and a dark door
            wall = stone
            b.box(o, t, n, -1.9, 1.9, -2.2, 2.2, 0.0, 0.3, base)
            b.box(o, t, n, -1.6, 1.6, -2.0, 1.4, 0.3, 3.0, wall)
            b.quad((0, 1.4), t, n, -0.55, 0.55, 0.02, 0.3, 2.2, C("#2b2f2b"))
            for s in (-1.35, 1.35):
                b.box((s, 1.9), t, n, -0.2, 0.2, -0.2, 0.2, 0.3, 3.0, shade(wall, 1.1))
            b.box((0, 1.9), t, n, -1.7, 1.7, -0.3, 0.3, 3.0, 3.25, shade(wall, 1.05))
            b.prism((0, 1.5), t, n, [(-1.7, 3.25), (1.7, 3.25), (0.0, 4.3)], -3.6, 0.4, shade(wall, 0.9))
        return b.parts()

    # ---- placement -------------------------------------------------------------------------
    def generate(self, shapes_by_asset, seed):
        roads = []
        for r in shapes_by_asset.get("road", []):
            try:
                roads.append(LineString(r.rings[0]).buffer(float(r.params.get("width", 4)) / 2 + 1.0))
            except Exception:
                pass
        blocked = []
        for a, shapes in shapes_by_asset.items():
            if a.startswith("building") or a in ("silo", "stadium", "olympic_tower"):
                blocked += [rings_to_polygon(s.rings).buffer(1.5) for s in shapes if s.kind == "polygon"]
        avoid = unary_union(roads + blocked) if roads or blocked else None
        out: list[Shape] = []
        for g in shapes_by_asset.get("ground", []):
            if g.params.get("landuse") != "cemetery":
                continue
            poly = rings_to_polygon(g.rings).buffer(-2.5)
            if poly.is_empty or poly.area < 400:
                continue
            if avoid is not None:
                poly = poly.difference(avoid)
            if poly.is_empty:
                continue
            out += self.rows(poly, g.id, seed)
        return out

    def rows(self, poly, gid, seed):
        rng = make_rng(seed, "cemetery", gid)
        r = poly.minimum_rotated_rectangle
        c = list(r.exterior.coords)[:4]
        e0 = (c[1][0] - c[0][0], c[1][1] - c[0][1])
        e1 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
        e = e0 if math.hypot(*e0) >= math.hypot(*e1) else e1
        ln = math.hypot(*e)
        u = (e[0] / ln, e[1] / ln)  # row direction (long axis)
        v = (-u[1], u[0])
        face = facing_angle(v[0], v[1])
        step_r, step_c = ROW_STEP, COL_STEP
        n_est = poly.area / (step_r * step_c)
        if n_est > MAX_PER_POLYGON:
            k = math.sqrt(n_est / MAX_PER_POLYGON)
            step_r, step_c = step_r * k, step_c * k
        ctr = poly.centroid
        x0, y0, x1, y1 = poly.bounds
        R = math.hypot(x1 - x0, y1 - y0) / 2 + 2
        out, i = [], 0
        a = -R
        while a < R:
            b = -R
            while b < R:
                p = Point(ctr.x + u[0] * b + v[0] * a + rng.uniform(-0.4, 0.4), ctr.y + u[1] * b + v[1] * a + rng.uniform(-0.4, 0.4))
                b += step_c
                if rng.random() < 0.12 or not poly.contains(p):
                    continue
                if rng.random() < 0.006:
                    var, ang = "mausoleum", face
                else:
                    var = rng.choices(VARIANTS[:5], WEIGHTS)[0]
                    ang = round(face + rng.uniform(-4, 4), 1)
                out.append(Shape("point", [[(round(p.x, 2), round(p.y, 2))]], {"angle": ang, "variant": var},
                                 f"scatter/gravestone/{gid}/{i}", self.name))
                i += 1
            a += step_r
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Gravestone())
