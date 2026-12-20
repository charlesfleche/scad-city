"""Forests: dense, cheap tree clumps over `natural=wood`, `landuse=forest` and scrub polygons.

A real wood is far too big for one prim (or one mesh) per tree, so the forest is made of *clumps*: ONE instanced
library asset of 11 named variants, each a small group of 3-5 chunky canopy lobes (or stacked cones for conifers) that
stands for a handful of trees. `generate()` (called by `import`, once per 1 km tile) puts one clump on every cell of a
jittered 10.5 m lattice inside the wood (a global lattice, so tiles agree), mixes the variants by smooth noise (patches of
conifers, patches of deciduous, a few autumn-colored accents, birches), shrinks the clumps near the outline, leaves
clearings where OSM says grass / meadow / pitch / parking... and keeps paths, streets and buildings free.
All clumps of a tile go into one `PointInstancer`; a clump is 90-150 triangles, a fully wooded km2 about 1.1 M.
"""

from __future__ import annotations

import math

import numpy as np

from ..mesh import Model
from ..palette import hex_color, shade
from . import scatter
from .base import AssetType, Param, Shape
from .ground import CLEARINGS, FOREST

C = hex_color
STEP = 10.5  # lattice step (m): about one clump per 110 m2

# name, kind, (under, side, top) canopy colors (the lobes are darker below, lighter on top), size factor, lobes
CLUMPS = [
    ("oak_mix", "round", ("#26683a", "#3f9a48", "#72c85a"), 1.0, 4),
    ("dark_green", "round", ("#1f5a36", "#2f8044", "#55ad55"), 1.0, 4),
    ("light_green", "round", ("#2f8240", "#58b84e", "#96de62"), 0.95, 4),
    ("maple_gold", "round", ("#a8671c", "#e0a03a", "#f6d45e"), 1.0, 4),
    ("maple_red", "round", ("#8e2f22", "#d2512f", "#f08a46"), 1.0, 4),
    ("spruce", "cone", ("#17492f", "#24704a", "#3d9a63"), 1.0, 5),
    ("pine_dark", "cone", ("#1e5a36", "#2e7f4a", "#4fae6c"), 1.15, 4),
    ("mixed", "mixed", ("#26683a", "#3f9a48", "#72c85a"), 1.05, 5),
    ("birch_grove", "round", ("#3a8a44", "#6cc454", "#a8e468"), 0.85, 4),
    ("shrubs", "shrub", ("#2f7a3a", "#5cb04a", "#94dc62"), 0.5, 3),
    ("scrub_olive", "shrub", ("#4d7a3a", "#7fa84c", "#b6cf66"), 0.45, 3),
]
VARIANT_NAMES = [c[0] for c in CLUMPS]
IDX = {n: i for i, n in enumerate(VARIANT_NAMES)}


def lobe(m: Model, c, R, rz, under, side, top, n=7, rot=0.0):
    """A chunky canopy lump: dark underside, mid band, light cap (28 triangles)."""
    x, y, z = c
    lat = [(-math.radians(20), 1.0), (math.radians(38), 0.92)]
    rows = [[(x + R * f * math.cos(math.radians(lg) + rot) * math.cos(la), y + R * f * math.sin(math.radians(lg) + rot) * math.cos(la),
              z + rz * math.sin(la)) for lg in np.linspace(0, 360, n, endpoint=False)] for la, f in lat]
    low, hi = (x, y, z - rz), (x, y, z + rz)
    ra, rb, rc = m.raw(under), m.raw(side), m.raw(top)
    for j in range(n):
        k = (j + 1) % n
        ra.poly([low, rows[0][k], rows[0][j]])
        rb.poly([rows[0][j], rows[0][k], rows[1][k], rows[1][j]])
        rc.poly([rows[1][j], rows[1][k], hi])


class ForestClump(AssetType):
    name = "forest_clump"
    layer = "vegetation"
    kind = "instanced"
    geometry = "point"
    guide_color = "#2f8f46"
    guide_radius = 4.0
    tolerance = 0.6
    angular = 1.2
    variant_names = VARIANT_NAMES
    variant_count = len(CLUMPS)
    params = [
        Param("height", float, 9.0, "Clump height (m)", range=(8.0, 11.0)),
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(0.85, 1.2), from_osm=True, placement=True),
    ]

    def overpass(self):
        return []  # forests are ground polygons (ground.py); the clumps are invented by generate()

    def build(self, params, variant, rng):
        _, kind, cols, k, nlobes = CLUMPS[variant % len(CLUMPS)]
        under, side, top = (C(c) for c in cols)
        h = params["height"] * k
        m = Model()
        bark = C("#7a4b2c")
        # lobe layout: a ring around the middle, random but spread (a clump is ~11 m across)
        a0 = rng.uniform(0, 6.28)
        spots = []
        for i in range(nlobes):
            if i == 0:
                spots.append((rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 1.0))
            else:
                a = a0 + 6.283 * (i - 1) / (nlobes - 1) + rng.uniform(-0.35, 0.35)
                r = rng.uniform(2.9, 3.8) * k
                spots.append((math.cos(a) * r, math.sin(a) * r, rng.uniform(0.78, 0.95)))
        for i, (x, y, s) in enumerate(spots):
            tone = rng.uniform(0.94, 1.06)
            if kind == "shrub":
                R = rng.uniform(1.6, 2.2) * k * 2
                z = R * 0.55
                lobe(m, (x, y, z), R, R * 0.8, shade(under, tone), shade(side, tone), shade(top, tone), rot=rng.uniform(0, 1.0))
                continue
            conifer = kind == "cone" or (kind == "mixed" and i % 2 == 1)
            sc = s * (1.0 if kind != "cone" else 0.92)
            if conifer:
                cu, cs, ct = (C("#17492f"), C("#24704a"), C("#3d9a63")) if kind == "mixed" else (under, side, top)
                H = h * sc * rng.uniform(0.92, 1.08)
                R = rng.uniform(2.3, 2.9) * k
                m.cyl(bark, x, y, 0.32, 0.22, 0, H * 0.25, n=4, top=False)
                tiers = 3
                for t in range(tiers):  # stacked cones: dark lower tier, lighter upper ones
                    f = t / (tiers - 1)
                    z0 = H * (0.14 + 0.25 * t)
                    r0 = R * (1.0 - 0.38 * f)
                    m.cyl(shade(cs, tone * (0.92 + 0.12 * f)), x, y, r0, 0.0, z0, z0 + H * (0.46 - 0.1 * f), n=6, bottom=(t == 0),
                          rot=t * 0.5)
                continue
            H = h * sc * rng.uniform(0.9, 1.1)
            R = rng.uniform(3.1, 4.0) * s * (0.85 if kind == "round" and i else 1.0) * (0.85 if "birch" in "".join(map(str, cols)) else 1)
            z = H * 0.42 + R * 0.55
            m.cyl(bark, x, y, 0.35, 0.25, 0, z - R * 0.3, n=4, top=False)
            lobe(m, (x, y, z), R, R * 0.85, shade(under, tone), shade(side, tone), shade(top, tone), rot=rng.uniform(0, 1.0))
        return m.parts()

    # ---- placement -------------------------------------------------------------------------
    def generate(self, shapes_by_asset, seed):
        woods = scatter.ground_polys(shapes_by_asset, FOREST | {"scrub"})
        if not woods:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=2.0, path_pad=2.4, building_pad=2.5,
                                       clearings=CLEARINGS - {"scrub"}, water=True, water_pad=1.0, rail=True)
        sal = int(seed) % 9973
        out, seen = [], set()
        for g, poly in woods:
            scrub = g.params.get("landuse") == "scrub"
            inner = poly.buffer(-1.0) if poly.area > 60 else poly
            if inner.is_empty:
                continue
            step = STEP * (1.6 if scrub else 1.0)
            xs, ys, ci, cj = scatter.lattice(inner, step, salt=sal + 11, jitter=0.36, avoid=avoid)
            if not len(xs):
                continue
            edge = scatter.dist_to_edge(poly, xs, ys)
            kind = scatter.vnoise_arr(xs, ys, 150.0, sal + 3)   # conifer patches
            tone = scatter.vnoise_arr(xs, ys, 45.0, sal + 5)    # birch / light patches
            acc = scatter.vnoise_arr(xs, ys, 60.0, sal + 8)     # autumn accents
            r1, r2, r3 = (scatter.hash01(ci, cj, sal + s) for s in (21, 22, 23))
            for n in range(len(xs)):
                key = (int(ci[n]), int(cj[n]))
                if key in seen:
                    continue
                seen.add(key)
                if scrub:
                    var = "scrub_olive" if r1[n] < 0.5 else "shrubs"
                elif edge[n] < 5.0 and r1[n] < 0.55:
                    var = "shrubs" if r2[n] < 0.5 else ("light_green" if tone[n] > 0.5 else "oak_mix")
                elif acc[n] > 0.74 and r2[n] < 0.55:
                    var = "maple_red" if acc[n] > 0.86 and r3[n] < 0.5 else "maple_gold"
                elif kind[n] > 0.62:
                    var = "spruce" if r1[n] < 0.55 else ("pine_dark" if r1[n] < 0.85 else "mixed")
                elif kind[n] > 0.5:
                    var = "mixed" if r1[n] < 0.7 else "dark_green"
                elif tone[n] > 0.68:
                    var = "birch_grove" if r1[n] < 0.4 else "light_green"
                else:
                    var = "oak_mix" if r1[n] < 0.5 else ("dark_green" if r1[n] < 0.75 else "light_green")
                sc = round(0.7 + 0.18 * min(edge[n], 8.0) / 8.0 + 0.3 * r2[n], 2) if not scrub else round(0.8 + 0.4 * r2[n], 2)
                out.append(Shape("point", [[(round(float(xs[n]), 2), round(float(ys[n]), 2))]],
                                 {"variant": var, "angle": round(float(r3[n]) * 360, 1), "scale": sc},
                                 f"scatter/forest/{key[0]}_{key[1]}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(ForestClump())
