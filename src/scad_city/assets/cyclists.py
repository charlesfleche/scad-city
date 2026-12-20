"""Cyclists: riders on bikes (commuter, BIXI, courier, kid, roadie), riding along bike lanes, cycleways and streets.

Montreal has hundreds of kilometres of bike paths: OSM marks them `highway=cycleway`, `cycleway=lane|track|shared_lane`
(and the left/right/both variants) or `bicycle=designated`. Riders are placed in the lane on the right-hand side of
their direction of travel, heading along the line; a few ride on ordinary streets. Same chibi scale as `Person`.
Front = +Y, wheels on z = 0.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString

from ..mesh import Model
from ..palette import hex_color, shade
from ..trim import blob_up
from ..util import make_rng
from .base import AssetType, Shape
from .creatures import SKINS
from .life_util import Scaled, context, heading, pick_weighted, placement_params
from .people_montreal import head, hat
from .street_util import along

C = hex_color
TIRE = C("#2a2b30")
RIM = C("#aab0b8")

# variant -> (bike kind, frame, jacket, trousers, hair, skin, hat, hat color)
RIDERS = {
    "commuter": ("city", "#2f6aa8", "#e8c53a", "#33384a", "#3a2a1e", 0, "helmet", "#f4f1e6"),
    "bixi_rider": ("bixi", "#aeb4bc", "#d3202e", "#2b2d33", "#2a2420", 1, None, ""),
    "courier": ("fixie", "#17181c", "#3a3d46", "#2b2d33", "#1f1a17", 2, "cap", "#e07a2e"),
    "kid_on_bike": ("kid", "#e8486a", "#3fc1c9", "#2f5a9a", "#6b4426", 0, "helmet", "#f4d03f"),
    "roadie": ("road", "#d3202e", "#2f6aa8", "#17181c", "#4a3426", 0, "helmet", "#17181c"),
    "cargo_parent": ("city", "#2f9a5a", "#8a4ad8", "#33384a", "#6b4426", 3, "helmet", "#3fc1c9"),
}


def _wheel(m, y, r, hub=True):
    m.tube(TIRE, (-0.03, y, r), (0.03, y, r), r, n=8)
    if hub:
        m.tube(RIM, (-0.035, y, r), (0.035, y, r), r * 0.55, n=6)


def build_bike(m, kind: str, frame: str, k: float = 1.0):
    f = C(frame)
    wr = 0.36
    if kind == "kid":
        wr = 0.26
    _wheel(m, -0.55, wr)
    _wheel(m, 0.55, wr)
    t = 0.035 if kind != "bixi" else 0.05
    seat_y, seat_z = (-0.05, 0.62) if kind != "road" else (-0.08, 0.66)
    m.tube(f, (0, -0.55, wr), (0, seat_y, seat_z), t, n=4)
    m.tube(f, (0, seat_y, seat_z), (0, 0.45, seat_z + 0.04), t, n=4)
    m.tube(f, (0, 0.45, seat_z + 0.04), (0, 0.55, wr), t, n=4)
    m.tube(f, (0, seat_y, seat_z), (0, 0.0, wr - 0.02), t, n=4)
    m.box(C("#2a2b30"), -0.05, 0.05, seat_y - 0.2, seat_y, seat_z + 0.2, seat_z + 0.26)  # saddle
    bar_z = 0.98 if kind in ("city", "bixi") else 0.92
    m.tube(f, (0, 0.45, seat_z + 0.04), (0, 0.47, bar_z), t, n=4)
    m.tube(C("#2a2b30"), (-0.28, 0.47, bar_z), (0.28, 0.47, bar_z), 0.025, n=4)
    if kind == "bixi":  # mudguards, front basket, chain guard: the BIXI silhouette
        red = C("#d3202e")
        m.box(red, -0.03, 0.03, -0.9, -0.2, 0.68, 0.72)
        m.box(red, -0.03, 0.03, 0.3, 0.9, 0.7, 0.74)
        m.box(C("#5a606a"), -0.22, 0.22, 0.55, 0.75, 0.9, 1.15)  # front rack + basket
        m.box(red, -0.04, 0.04, -0.28, -0.12, 0.88, 0.9)
    if kind == "city":  # rear rack and pannier
        m.box(C("#2a2b30"), -0.22, -0.12, -0.75, -0.3, 0.42, 0.62)
    if kind == "road":  # drop bars
        m.tube(C("#2a2b30"), (-0.2, 0.47, bar_z), (-0.2, 0.55, bar_z - 0.12), 0.022, n=4)
        m.tube(C("#2a2b30"), (0.2, 0.47, bar_z), (0.2, 0.55, bar_z - 0.12), 0.022, n=4)


def build_rider(variant: str) -> list:
    kind, frame, jacket, trousers, hair, si, hk, hc = RIDERS[variant]
    m = Model()
    if variant == "kid_on_bike":
        s = Scaled(m, 0.62)
        build_bike(s, "kid", frame)
        _rider(s, kind, jacket, trousers, hair, si, hk, hc, kid=True)
        return m.parts()
    build_bike(m, kind, frame)
    _rider(m, kind, jacket, trousers, hair, si, hk, hc)
    if variant == "courier":  # messenger bag
        m.box(C("#e07a2e"), -0.25, 0.25, -0.34, -0.12, 1.05, 1.48)
        m.box(C("#b85a1c"), -0.25, 0.25, -0.36, -0.3, 1.1, 1.3)
        m.tube(C("#e07a2e"), (-0.2, 0.2, 1.4), (0.2, -0.05, 1.05), 0.02, n=3)
    if variant == "commuter":  # reflective vest
        m.cyl(C("#e8ff3a"), 0, 0.02, 0.235, 0.205, 1.0, 1.42, n=6, top=False)
    if variant == "cargo_parent":  # child seat behind with a small kid
        m.box(C("#d9d9d4"), -0.17, 0.17, -0.74, -0.34, 0.72, 0.82)
        m.box(C("#d9d9d4"), -0.17, 0.17, -0.76, -0.72, 0.82, 1.15)
        m.blob(C(SKINS[1]), (0, -0.55, 1.22), 0.13, 0.13, 0.14, n=6, rings=3)
        m.blob(C("#f4d03f"), (0, -0.56, 1.28), 0.145, 0.14, 0.11, n=6, rings=3)
    return m.parts()


def _rider(m, kind, jacket, trousers, hair, si, hk, hc, kid=False):
    jc, tc = C(jacket), C(trousers)
    sk = SKINS[si]
    lean = 0.1 if kind in ("city", "bixi", "kid") else 0.28
    drop = 0.0 if kind in ("city", "bixi") else 0.1
    hipz = 0.95 if not kid else 0.95
    topz = 1.45 - drop
    seat_y = -0.05
    m.tube(jc, (0, seat_y, hipz), (0, seat_y + lean, topz), 0.22, 0.19, n=6)
    barz = 0.98 if kind in ("city", "bixi") else 0.92
    for sx in (-1, 1):
        m.tube(tc, (sx * 0.1, seat_y + 0.03, hipz), (sx * 0.12, 0.28, 0.55), 0.085, 0.08, n=5)
        m.tube(tc, (sx * 0.12, 0.28, 0.55), (sx * 0.12, 0.06 + 0.04 * sx, 0.2), 0.07, 0.06, n=5)
        m.box(C("#2a2420"), sx * 0.12 - 0.06, sx * 0.12 + 0.06, 0.0 + 0.04 * sx, 0.2 + 0.04 * sx, 0.1, 0.18)
        m.tube(jc, (sx * 0.25, seat_y + lean, topz - 0.07), (sx * 0.27, 0.47, barz + 0.02), 0.06, n=4)
    hz = topz + 0.2
    head(m, sk, hair, "short" if hk != "helmet" else "short", hz, seat_y + lean + 0.05)
    if hk:
        hat(m, hk, hc, hz, seat_y + lean + 0.05)


RIDERS_LIST = list(RIDERS)


class BikeRider(AssetType):
    name = "bike_rider"
    layer = "people"
    kind = "instanced"
    geometry = "point"
    guide_color = "#2f9a5a"
    guide_radius = 0.7
    tolerance = 0.2
    angular = 1.2
    variant_names = RIDERS_LIST
    variant_count = len(RIDERS_LIST)
    params = placement_params()

    def build(self, params, variant, rng):
        return build_rider(self.variant_names[variant % len(self.variant_names)])

    # ---- placement -------------------------------------------------------------------------
    def generate(self, shapes_by_asset, seed):
        from .life_util import context as _ctx
        ctx = _ctx(shapes_by_asset, seed)
        out: list[Shape] = []
        taken: list[tuple[float, float]] = []

        def put(x, y, ang, variant, sid):
            if ctx.in_building(x, y) or ctx.near((x, y), taken, 3.5):
                return
            taken.append((x, y))
            out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang % 360, 1), "variant": variant}, sid, self.name))

        # dedicated paths: highway=cycleway and bicycle=designated paths; two-way, riders keep to the right
        for r in sorted(shapes_by_asset.get("road", []), key=lambda s: s.id):
            if r.kind != "polyline":
                continue
            tags = r.tags or {}
            hw = r.params.get("highway") or tags.get("highway")
            if not (hw == "cycleway" or (hw in ("path", "footway", "track") and tags.get("bicycle") == "designated")):
                continue
            line = LineString(r.rings[0])
            if line.length < 8:
                continue
            rng = make_rng(seed, "rider-path", r.id)
            for i in range(int(line.length / 100 * 1.5 + rng.random())):
                d = rng.uniform(2, max(3, line.length - 2))
                s = rng.choice((1, -1))
                x, y, tx, ty = along(line, d, -0.55 * s)
                put(x, y, heading(tx * s, ty * s) + rng.uniform(-3, 3), pick_weighted(rng, MIX), f"gen/bike_rider/{r.id}/{i}")
        # streets: bike lanes (cycleway=* tags), otherwise a few riders on ordinary streets
        for shape, line, hw, w in context(shapes_by_asset, seed).roads:
            tags = shape.tags or {}
            lane = any(k.startswith("cycleway") and v not in ("no", "none", "") for k, v in tags.items()) or tags.get("bicycle") == "designated"
            dens = {"primary": 0.6, "secondary": 0.8, "tertiary": 0.7, "residential": 0.45, "living_street": 0.4, "unclassified": 0.3}.get(hw, 0.0)
            if lane:
                dens = max(dens * 2.5, 1.3)
            rng = make_rng(seed, "rider-street", shape.id)
            for i in range(int(line.length / 100 * dens + rng.random())):
                d = rng.uniform(3, max(4, line.length - 3))
                s = rng.choice((1, -1))
                off = -(w / 2 - 0.8) * s
                x, y, tx, ty = along(line, d, off)
                put(x, y, heading(tx * s, ty * s) + rng.uniform(-3, 3), pick_weighted(rng, MIX), f"gen/bike_rider/{shape.id}/{i}")
        return out


MIX = [("commuter", 5), ("bixi_rider", 5), ("courier", 3), ("kid_on_bike", 1), ("roadie", 2), ("cargo_parent", 1.5)]


if __name__ == "__main__":
    from .base import script_main
    script_main(BikeRider())
