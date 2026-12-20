"""Barriers and steps.

* `barrier` (aggregate, layer `barriers`): fences (chain-link / wood / wrought iron by `fence_type`), hedges
  (chunky green boxes), brick / stone / concrete walls, retaining walls, jersey barriers, guard rails.
* `barrier_post` (instanced): gates, lift gates, bollards, concrete blocks, chains, height restrictors.
* `steps` (aggregate, layer `steps`): `highway=steps`, a flight of solid treads with rails.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from ..mesh import Model
from ..palette import hex_color
from ..util import make_rng
from .base import AssetType, Param, Part
from .ground import rings_to_polygon
from .props import Prop, c, line_bearing, nearest_line, node_way_dirs, placement, road_index
from .road import WIDTHS
from .street_util import facing_angle

KINDS = {"fence": "fence", "yes": "fence", "wicket_gate": "fence", "hedge": "hedge", "wall": "wall",
         "retaining_wall": "retaining_wall", "city_wall": "wall", "jersey_barrier": "jersey", "guard_rail": "guard_rail"}
FENCE_STYLES = {"chain_link": "chain_link", "chain": "chain_link", "wire": "chain_link", "wire_fence": "chain_link",
                "wood": "wood", "wooden": "wood", "boards": "wood", "panel": "wood", "palisade": "wood",
                "metal": "iron", "iron": "iron", "railing": "iron", "metal_bars": "iron", "steel": "iron",
                "wrought_iron": "iron", "metal_poles": "iron", "metal_panels": "iron"}
WALL_STYLES = {"brick": "brick", "stone": "stone", "concrete": "concrete", "cement_block": "concrete",
               "concrete_block": "concrete", "rock": "stone", "stone_block": "stone", "masonry": "stone"}
STEEL = "#8f959e"


def _segments(pts, step):
    """Split a polyline into pieces of about `step` m: [(p0, p1)] with 2D points."""
    line = LineString(pts)
    out = []
    for a, b in zip(pts, pts[1:]):
        L = math.dist(a, b)
        n = max(1, round(L / step))
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            out.append(((a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                        (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)))
    return out, line


class Barrier(AssetType):
    name = "barrier"
    layer = "barriers"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#8a6845"
    params = [
        Param("kind", str, "fence", "fence | hedge | wall | retaining_wall | jersey | guard_rail",
              choices=["fence", "hedge", "wall", "retaining_wall", "jersey", "guard_rail"], from_osm=True),
        Param("style", str, "", "fence: chain_link | wood | iron; wall: brick | stone | concrete (empty: random)", from_osm=True),
        Param("height", float, 0.0, "Height (m); 0 = typical for the kind", from_osm=True),
    ]

    def overpass(self):
        return ['way["barrier"~"^(fence|hedge|wall|retaining_wall|jersey_barrier|guard_rail|city_wall|yes)$"]']

    def match(self, tags):
        return tags.get("barrier") in KINDS and not (tags.get("barrier") == "wicket_gate")

    def osm_params(self, tags):
        k = KINDS[tags["barrier"]]
        out = {"kind": k}
        if k == "fence":
            st = FENCE_STYLES.get(tags.get("fence_type", ""))
            if st:
                out["style"] = st
        elif k in ("wall", "retaining_wall"):
            st = WALL_STYLES.get(tags.get("wall", tags.get("material", "")))
            if st:
                out["style"] = st
        try:
            h = float(str(tags.get("height", "")).replace("m", "").strip())
            if 0.2 < h < 6:
                out["height"] = h
        except ValueError:
            pass
        return out

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        m = Model()
        for sh in shapes:
            pts = [tuple(p) for p in sh["rings"][0]]
            if len(pts) < 2:
                continue
            sp = sh["params"]
            r = make_rng("barrier", round(pts[0][0], 1), round(pts[0][1], 1))
            kind = sp.get("kind", "fence")
            h = float(sp.get("height") or 0.0)
            segs, line = _segments(pts, 3.0)
            segs = [s for s in segs if ext.contains(Point((s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2))]
            if not segs:
                continue
            fn = getattr(self, "_" + kind, self._fence)
            fn(m, segs, sp, h, r)
        return m.parts()

    # ---- kinds ---------------------------------------------------------------------------
    @staticmethod
    def _p(p, z):
        return (p[0], p[1], z)

    def _fence(self, m, segs, sp, h, r):
        style = sp.get("style") or r.choices(["chain_link", "wood", "iron"], [6, 3, 1.3])[0]
        h = h or {"chain_link": 1.8, "wood": 1.7, "iron": 1.5}[style]
        steel, dark = c("#9aa3ad"), c("#3b3f46")
        wood = c(r.choice(["#c9a06a", "#b98b56", "#d6b27c"]))
        post = {"chain_link": steel, "wood": c("#8a6845"), "iron": dark}[style]
        for i, (a, b) in enumerate(segs):
            for pt in (a,):
                m.bar(post, self._p(pt, 0), self._p(pt, h + (0.1 if style == "iron" else 0.0)), 0.09 if style != "chain_link" else 0.07)
            if style == "iron":
                m.bar(dark, self._p(a, h - 0.05), self._p(b, h - 0.05), 0.05, 0.07, caps=False)
                m.bar(dark, self._p(a, 0.25), self._p(b, 0.25), 0.05, 0.07, caps=False)
                L = math.dist(a, b)
                n = max(2, round(L / 0.5))
                for k in range(1, n):
                    t = k / n
                    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                    m.bar(dark, (x, y, 0.25), (x, y, h), 0.025, 0.025, caps=False)
                m.blob(dark, (a[0], a[1], h + 0.14), 0.07, n=5, rings=2)
            elif style == "wood":
                m.bar(wood, self._p(a, h / 2 - 0.02), self._p(b, h / 2 - 0.02), 0.05, h - 0.12, caps=False)
                m.bar(c("#8a6845"), self._p(a, h - 0.03), self._p(b, h - 0.03), 0.09, 0.05, caps=False)
            else:  # chain link: mesh panel + top rail
                m.bar(c("#b9c4cf"), self._p(a, h / 2), self._p(b, h / 2), 0.02, h - 0.2, caps=False)
                m.bar(steel, self._p(a, h - 0.04), self._p(b, h - 0.04), 0.045, 0.045, caps=False)
                m.bar(steel, self._p(a, 0.08), self._p(b, 0.08), 0.03, 0.03, caps=False)
        last = segs[-1][1]
        post = {"chain_link": steel, "wood": c("#8a6845"), "iron": dark}[style]
        m.bar(post, self._p(last, 0), self._p(last, h), 0.09 if style != "chain_link" else 0.07)

    def _hedge(self, m, segs, sp, h, r):
        h = h or 1.3
        greens = [c("#3fa653"), c("#4fb85a"), c("#35965a")]
        for a, b in segs:
            col = r.choice(greens)
            m.bar(col, self._p(a, h / 2), self._p(b, h / 2), 0.8, h, caps=False)
            m.bar(c("#6ccf62"), self._p(a, h + 0.04), self._p(b, h + 0.04), 0.6, 0.14, caps=False)

    def _wall(self, m, segs, sp, h, r):
        style = sp.get("style") or r.choice(["brick", "stone", "concrete"])
        h = h or 1.5
        col = c({"brick": "#b5573a", "stone": "#a99f8a", "concrete": "#bdb9ae"}[style])
        cap = c({"brick": "#d9cdb2", "stone": "#cfc7b4", "concrete": "#d6d2c8"}[style])
        for a, b in segs:
            m.bar(col, self._p(a, h / 2 - 0.05), self._p(b, h / 2 - 0.05), 0.32, h - 0.1, caps=False)
            m.bar(cap, self._p(a, h - 0.05), self._p(b, h - 0.05), 0.42, 0.1, caps=False)

    def _retaining_wall(self, m, segs, sp, h, r):
        h = h or 0.9
        col, cap = c(r.choice(["#a39b88", "#b0a794"])), c("#cfc7b4")
        for a, b in segs:
            m.bar(col, self._p(a, h / 2), self._p(b, h / 2), 0.55, h, caps=False)
            m.bar(cap, self._p(a, h + 0.04), self._p(b, h + 0.04), 0.62, 0.08, caps=False)

    def _jersey(self, m, segs, sp, h, r):
        for a, b in segs:
            m.bar(c("#c9c6bd"), self._p(a, 0.2), self._p(b, 0.2), 0.62, 0.4, caps=False)
            m.bar(c("#d6d3ca"), self._p(a, 0.62), self._p(b, 0.62), 0.34, 0.44, caps=False)
            m.bar(c("#e8782c"), self._p(a, 0.9), self._p(b, 0.9), 0.36, 0.06, caps=False)

    def _guard_rail(self, m, segs, sp, h, r):
        for i, (a, b) in enumerate(segs):
            m.bar(c(STEEL), self._p(a, 0), self._p(a, 0.8), 0.08, 0.08)
            m.bar(c("#c3c8ce"), self._p(a, 0.62), self._p(b, 0.62), 0.06, 0.3, caps=False)
        m.bar(c(STEEL), self._p(segs[-1][1], 0), self._p(segs[-1][1], 0.8), 0.08, 0.08)

    def sample(self, rng):
        mk = lambda pts, **p: {"rings": [pts], "params": p}
        shapes = [mk([(-30, -20), (-5, -22), (10, -18)], kind="fence", style="chain_link"),
                  mk([(-30, -12), (-5, -12), (10, -10)], kind="fence", style="wood"),
                  mk([(-30, -4), (-5, -4)], kind="fence", style="iron"),
                  mk([(-30, 4), (-5, 6), (10, 4)], kind="hedge"),
                  mk([(-30, 12), (0, 12)], kind="wall", style="brick"),
                  mk([(-30, 18), (0, 18)], kind="retaining_wall"),
                  mk([(12, -20), (28, -20)], kind="jersey"),
                  mk([(12, -10), (28, -10)], kind="guard_rail")]
        return shapes, [(-40, -30), (40, -30), (40, 30), (-40, 30)], []


# ---- instanced barrier nodes ---------------------------------------------------------------------
class BarrierPost(Prop):
    name = "barrier_post"
    variant_names = ["bollard_steel", "bollard_yellow", "swing_gate", "lift_gate", "concrete_block", "chain_posts",
                     "height_barrier"]
    variant_count = 7
    guide_color = "#f2c230"
    guide_radius = 0.6
    TAGS = {"barrier": {"gate", "lift_gate", "bollard", "block", "bricks", "chain", "rope", "height_restrictor",
                        "wicket_gate", "cycle_barrier", "turnstile", "stile"}}

    def variant_for(self, tags):
        b = tags.get("barrier")
        rng = make_rng("barrier_post", tags.get("name", ""), len(tags))
        return {"gate": "swing_gate", "wicket_gate": "swing_gate", "lift_gate": "lift_gate", "block": "concrete_block",
                "bricks": "concrete_block", "chain": "chain_posts", "rope": "chain_posts",
                "height_restrictor": "height_barrier"}.get(b) or rng.choice(["bollard_steel", "bollard_yellow"])

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        if not out:
            return []
        s = out[0]
        x, y = s.rings[0][0]
        v = s.params.get("variant")
        if v in ("swing_gate", "lift_gate", "height_barrier", "chain_posts"):
            d = None
            if el["type"] == "node":
                ways = node_way_dirs(osm, proj, el, keys=("barrier", "highway"))
                if v == "swing_gate":  # along the fence
                    ways = [w for w in ways if "barrier" in w[0]["tags"]] or ways
                else:
                    ways = [w for w in ways if w[0]["tags"].get("highway") in WIDTHS] or ways
                if ways:
                    d = ways[0][2]
            elif el["type"] == "way":
                pts = osm.way_points(el, proj)
                if len(pts) >= 2:
                    k = len(pts) // 2
                    d = line_bearing(pts, min(k, len(pts) - 1))
                    d = (d[0], d[1])
            if d is None:
                near = nearest_line(road_index(osm, proj), x, y, 8.0)
                d = near[5] if near else None
            if d:
                # local X must run along the fence (gate) / across the road (lift gate, chain)
                s.params["angle"] = facing_angle(-d[1], d[0]) if v == "swing_gate" else facing_angle(*d)
        return [s]

    def build(self, params, variant, rng):
        m = Model()
        z0 = 0.0
        if variant in (0, 1):
            col = c("#3d4148") if variant == 0 else c("#f2c230")
            m.cyl(col, 0, 0, 0.1, 0.1, 0, 0.95, n=8)
            m.cyl(c("#2a2a2e") if variant == 1 else c("#9aa3ad"), 0, 0, 0.11, 0.11, 0.85, 0.95, n=8)
            m.blob(col, (0, 0, 0.97), 0.1, 0.1, 0.07, n=8, rings=2)
            if variant == 1:
                m.cyl(c("#2a2a2e"), 0, 0, 0.102, 0.102, 0.3, 0.42, n=8)
                m.cyl(c("#2a2a2e"), 0, 0, 0.102, 0.102, 0.6, 0.72, n=8)
        elif variant == 2:  # double swing gate, wrought iron
            dark = c("#2f3238")
            for sx in (-1.7, 1.7):
                m.box(dark, sx - 0.09, sx + 0.09, -0.09, 0.09, 0, 1.9)
                m.blob(dark, (sx, 0, 1.97), 0.1, n=6, rings=2)
            for leaf in (-1, 1):
                x0, x1 = (0.04, 1.6) if leaf > 0 else (-1.6, -0.04)
                m.bar(dark, (x0, 0, 0.3), (x1, 0, 0.3), 0.05, 0.08)
                m.bar(dark, (x0, 0, 1.6), (x1, 0, 1.6), 0.05, 0.08)
                m.bar(dark, (x0, 0, 0.3), (x1, 0, 1.6), 0.04, 0.04)
                for k in range(5):
                    x = x0 + (x1 - x0) * (k + 0.5) / 5
                    m.bar(dark, (x, 0, 0.3), (x, 0, 1.75), 0.03, 0.03)
            m.box(c("#d8c6a0"), -0.12, 0.12, -0.02, 0.02, 1.0, 1.15)
        elif variant == 3:  # lift gate: housing, striped arm, rest post
            m.box(c("#d8d2c4"), -2.5, -2.1, -0.2, 0.2, 0, 1.0)
            m.box(c("#3d4148"), -2.52, -2.08, -0.22, 0.22, 0.95, 1.05)
            for k in range(8):
                x0 = -2.1 + k * 0.55
                m.box(c("#e5392f") if k % 2 == 0 else c("#f4f1e6"), x0, x0 + 0.55, -0.05, 0.05, 1.0, 1.12)
            m.box(c("#3d4148"), 2.2, 2.5, -0.1, 0.1, 0, 0.95)
            m.box(c("#f2c230"), 2.2, 2.5, -0.1, 0.1, 0.55, 0.75)
        elif variant == 4:  # concrete block (ecology / "lego" block)
            m.box(c("#bdb9ae"), -0.8, 0.8, -0.4, 0.4, 0, 0.8)
            for sx in (-0.4, 0.4):
                for sy in (-0.2, 0.2):
                    m.cyl(c("#a9a598"), sx, sy, 0.12, 0.12, 0.8, 0.88, n=6)
            m.box(c("#e8782c"), -0.8, 0.8, 0.4, 0.41, 0.3, 0.5)
        elif variant == 5:  # chain between posts
            for sx in (-1.5, 1.5):
                m.cyl(c("#2f3238"), sx, 0, 0.07, 0.06, 0, 0.9, n=6)
                m.blob(c("#2f3238"), (sx, 0, 0.93), 0.08, n=6, rings=2)
            for k in range(7):
                t = k / 6
                x = -1.5 + 3 * t
                z = 0.8 - 0.25 * 4 * t * (1 - t)
                m.box(c("#d33a2c"), x - 0.1, x + 0.1, -0.025, 0.025, z - 0.03, z + 0.03)
        else:  # height restrictor: two posts + hanging yellow/black bar
            for sx in (-2.0, 2.0):
                m.box(c("#3d4148"), sx - 0.1, sx + 0.1, -0.1, 0.1, 0, 3.0)
            for k in range(8):
                x0 = -2.0 + k * 0.5
                m.box(c("#f2c230") if k % 2 == 0 else c("#2a2a2e"), x0, x0 + 0.5, -0.06, 0.06, 2.8, 3.0)
            for sx in (-1.0, 1.0):
                m.box(c("#3d4148"), sx - 0.01, sx + 0.01, -0.01, 0.01, 2.2, 2.8)
        return m.parts()


# ---- steps -----------------------------------------------------------------------------------
class Steps(AssetType):
    name = "steps"
    layer = "steps"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#b9b3a3"
    params = [
        Param("width", float, 1.6, "Flight width (m)", range=(1.6, 1.6), from_osm=True),
        Param("step_count", int, 0, "Number of steps (0 = by length)", from_osm=True),
        Param("incline", str, "up", "up: the flight rises along the way direction", choices=["up", "down"], from_osm=True),
    ]
    RISE = 0.16

    def overpass(self):
        return ['way["highway"="steps"]']

    def match(self, tags):
        return tags.get("highway") == "steps"

    def osm_params(self, tags):
        out = {}
        try:
            w = float(str(tags.get("width", "")).replace("m", ""))
            if 0.6 < w < 8:
                out["width"] = w
        except ValueError:
            pass
        if tags.get("incline") in ("up", "down"):
            out["incline"] = tags["incline"]
        try:
            out["step_count"] = int(tags["step_count"])
        except (KeyError, ValueError):
            pass
        return out

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        m = Model()
        stone, nose, rail = c("#bdb7a6"), c("#e2dccd"), c("#2f3238")
        for sh in shapes:
            pts = [tuple(p) for p in sh["rings"][0]]
            line = LineString(pts)
            if line.length < 1.0 or not ext.contains(line.interpolate(0.5, normalized=True)):
                continue
            sp = sh["params"]
            if (sp.get("incline") or "up") == "down":
                line = LineString(pts[::-1])
            w = float(sp.get("width") or 1.6)
            n = int(sp.get("step_count") or 0) or round(line.length / 0.32)
            n = max(3, min(n, 9))
            d = max(0.28, min(0.5, line.length / n))
            s0 = (line.length - n * d) / 2
            base = 0.22
            tops = []
            for i in range(n):
                a, b = line.interpolate(s0 + i * d), line.interpolate(s0 + (i + 1) * d)
                zh = (i + 1) * self.RISE
                m.bar(stone, (a.x, a.y, base + zh / 2), (b.x, b.y, base + zh / 2), w, zh)
                m.bar(nose, (a.x, a.y, base + zh), (b.x, b.y, base + zh), w + 0.08, 0.03)
                tops.append((a, b, base + zh))
            # side rails: a sloped handrail through the tread midpoints, posts every third tread
            for side in (-1, 1):
                rp = []
                for a, b, z in tops:
                    tx, ty = b.x - a.x, b.y - a.y
                    ln = math.hypot(tx, ty) or 1.0
                    off = (w / 2 + 0.05) * side
                    rp.append(((a.x + b.x) / 2 - ty / ln * off, (a.y + b.y) / 2 + tx / ln * off, z))
                for (x0, y0, z0), (x1, y1, z1) in zip(rp, rp[1:]):
                    m.tube(rail, (x0, y0, z0 + 0.9), (x1, y1, z1 + 0.9), 0.025, n=4)
                for i, (x0, y0, z0) in enumerate(rp):
                    if i % 3 == 0 or i == len(rp) - 1:
                        m.bar(rail, (x0, y0, z0 - 0.1), (x0, y0, z0 + 0.9), 0.04, 0.04)
        return m.parts()

    def sample(self, rng):
        mk = lambda pts, **p: {"rings": [pts], "params": p}
        return ([mk([(-20, -5), (-10, -5)], width=1.6), mk([(-5, 8), (-5, 16)], width=2.4, step_count=6),
                 mk([(5, -10), (18, -2)], width=1.4)], [(-30, -20), (30, -20), (30, 25), (-30, 25)], [])
