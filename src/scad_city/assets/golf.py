"""Golf courses: pins with flags on the greens, tee markers, and the trees that line the fairways.

The flat part of a course is ground (`ground.py`): `leisure=golf_course` is a lawn, `golf=fairway` has mowing stripes,
`golf=green` is a brighter, finer-striped patch, `golf=tee` a small lawn, `golf=bunker` / `natural=sand` pale sand with a
darker lip. This module adds the objects: `GolfProp` is one instanced library (named variants) matched from `golf=pin`
nodes and invented by `generate()`: a pin with a flag at the middle of each green that has none, a pair of tee markers on
every tee, and parkland trees in the rough, thick along the fairways and absent on greens, tees, bunkers and paths.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.ops import unary_union

from ..mesh import Model
from ..palette import hex_color, shade
from . import scatter
from .base import AssetType, Param, Shape
from .forest import lobe
from .ground import rings_to_polygon

C = hex_color
VARIANTS = ["pin_red", "pin_yellow", "pin_white", "tee_blue", "tee_white", "tee_red", "parkland_oak", "parkland_pine",
            "parkland_maple"]
TREE_STEP = 17.0


class GolfProp(AssetType):
    name = "golf_prop"
    layer = "golf"
    kind = "instanced"
    geometry = "point"
    guide_color = "#f4f1e6"
    guide_radius = 1.0
    tolerance = 0.3
    angular = 1.2
    variant_names = VARIANTS
    variant_count = len(VARIANTS)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["golf"~"^(pin|tee)$"]']

    def match(self, tags):
        return tags.get("golf") == "pin" and not tags.get("area")

    def osm_params(self, tags):
        return {}

    def to_guide(self, el, osm, proj):
        if el["type"] != "node":
            return []
        x, y = proj.to_local(el["lat"], el["lon"])
        return [Shape("point", [[(round(x, 2), round(y, 2))]], {"variant": "pin_red"}, f"node/{el['id']}", self.name)]

    def build(self, params, variant, rng):
        m = Model()
        name = VARIANTS[variant % len(VARIANTS)]
        if name.startswith("pin"):
            flag = C({"pin_red": "#e5453b", "pin_yellow": "#f2c230", "pin_white": "#f4f1e6"}[name])
            m.cyl(C("#2a2a2e"), 0, 0, 0.5, 0.5, 0.0, 0.06, n=8)  # the cup, dark
            m.cyl(C("#f4f1e6"), 0, 0, 0.07, 0.05, 0.0, 3.2, n=5)  # the stick
            m.solid(flag, [(0.04, 0, 3.2), (0.04, 0, 2.35), (1.35, 0, 2.78), (0.04, 0.05, 3.2), (0.04, 0.05, 2.35), (1.35, 0.05, 2.78)],
                    [[0, 1, 2], [3, 5, 4], [0, 3, 4, 1], [1, 4, 5, 2], [0, 2, 5, 3]])
        elif name.startswith("tee"):
            col = C({"tee_blue": "#3f78c8", "tee_white": "#f4f1e6", "tee_red": "#e5453b"}[name])
            for sx in (-1.4, 1.4):
                m.blob(col, (sx, 0, 0.32), 0.34, 0.34, 0.34, n=6, rings=3)
                m.cyl(shade(col, 0.7), sx, 0, 0.26, 0.26, 0.0, 0.05, n=6)
        else:
            R = {"parkland_oak": 4.6, "parkland_pine": 3.0, "parkland_maple": 4.2}[name]
            bark = C("#7a4b2c")
            if name == "parkland_pine":
                m.cyl(bark, 0, 0, 0.45, 0.3, 0, 4.0, n=5, top=False)
                for t, (z0, r0, hh) in enumerate(((1.6, R, 4.0), (3.9, R * 0.75, 3.6), (6.0, R * 0.5, 3.2))):
                    m.cyl(shade(C("#2a7a4a"), 0.9 + 0.1 * t), 0, 0, r0, 0.0, z0, z0 + hh, n=7, bottom=(t == 0), rot=t * 0.5)
            else:
                cols = ((C("#26683a"), C("#3f9a48"), C("#72c85a")) if name == "parkland_oak"
                        else (C("#a8671c"), C("#e0a03a"), C("#f6d45e")))
                m.cyl(bark, 0, 0, 0.55, 0.35, 0, 3.4, n=5, top=False)
                lobe(m, (0, 0, 5.4), R, R * 0.8, *cols, n=8)
                for i in range(2):  # two side lobes: a wide, round crown
                    a = i * 3.3 + 0.5
                    lobe(m, (math.cos(a) * R * 0.75, math.sin(a) * R * 0.75, 4.6), R * 0.62, R * 0.5, *cols, n=7, rot=a)
        return m.parts()

    # ---- placement -------------------------------------------------------------------------
    def generate(self, shapes_by_asset, seed):
        greens = scatter.ground_polys(shapes_by_asset, {"golf_green"})
        tees = scatter.ground_polys(shapes_by_asset, {"golf_tee"})
        out: list[Shape] = []
        pins = [s.rings[0][0] for s in shapes_by_asset.get(self.name, []) if s.kind == "point"]
        for g, poly in greens:
            c = poly.representative_point()
            if any(math.dist((c.x, c.y), p) < 25 for p in pins):
                continue
            if scatter.current_clip() is not None:
                x0, y0, x1, y1 = scatter.current_clip()
                if not (x0 <= c.x < x1 and y0 <= c.y < y1):
                    continue
            var = ("pin_red", "pin_yellow", "pin_white")[sum(map(ord, g.id)) % 3]
            out.append(Shape("point", [[(round(c.x, 2), round(c.y, 2))]], {"variant": var, "angle": 0.0}, f"gen/pin/{g.id}", self.name))
        for g, poly in tees:
            c = poly.representative_point()
            if scatter.current_clip() is not None:
                x0, y0, x1, y1 = scatter.current_clip()
                if not (x0 <= c.x < x1 and y0 <= c.y < y1):
                    continue
            r = poly.minimum_rotated_rectangle
            ang = scatter.long_axis_angle(poly) if r.geom_type == "Polygon" else 0.0
            var = ("tee_blue", "tee_white", "tee_red")[sum(map(ord, g.id)) % 3]
            out.append(Shape("point", [[(round(c.x, 2), round(c.y, 2))]], {"variant": var, "angle": round((ang + 90) % 360, 1)},
                             f"gen/tee/{g.id}", self.name))
        out += self.trees(shapes_by_asset, seed)
        return out

    def trees(self, shapes_by_asset, seed):
        courses = scatter.ground_polys(shapes_by_asset, {"golf_course", "golf_rough"})
        if not courses:
            return []
        play = scatter.ground_polys(shapes_by_asset, {"fairway"})
        keep_off = scatter.ground_polys(shapes_by_asset, {"golf_green", "golf_tee", "bunker", "sand"})
        near_fair = unary_union([p.buffer(24) for _, p in play]) if play else None
        no_tree = unary_union([p.buffer(9) for _, p in keep_off] + [p.buffer(3.5) for _, p in play]) if (keep_off or play) else None
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=2.5, path_pad=2.5, building_pad=4.0, water=True, water_pad=3.0,
                                       clearings=set())
        if no_tree is not None:
            avoid = no_tree if avoid is None else unary_union([avoid, no_tree])
        sal = int(seed) % 9973
        out, seen = [], set()
        for g, poly in courses:
            inner = poly.buffer(-3.0)
            if inner.is_empty:
                continue
            xs, ys, ci, cj = scatter.lattice(inner, TREE_STEP, salt=sal + 31, jitter=0.45, avoid=avoid)
            if not len(xs):
                continue
            near = shapely.contains_xy(near_fair, xs, ys) if near_fair is not None else np.zeros(len(xs), dtype=bool)
            clump = scatter.vnoise_arr(xs, ys, 70.0, sal + 4)
            r1, r2, r3 = (scatter.hash01(ci, cj, sal + s) for s in (41, 42, 43))
            for n in range(len(xs)):
                p = 0.8 if near[n] else 0.14
                if r1[n] > p * (0.5 + clump[n]):
                    continue
                key = (int(ci[n]), int(cj[n]))
                if key in seen:
                    continue
                seen.add(key)
                var = "parkland_pine" if r2[n] < 0.25 else ("parkland_maple" if r2[n] > 0.9 else "parkland_oak")
                out.append(Shape("point", [[(round(float(xs[n]), 2), round(float(ys[n]), 2))]],
                                 {"variant": var, "angle": round(float(r3[n]) * 360, 1), "scale": round(0.8 + 0.4 * r3[n], 2)},
                                 f"scatter/golf_tree/{key[0]}_{key[1]}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(GolfProp())
