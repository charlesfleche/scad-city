"""Water (canal, river): turquoise water well below ground level, framed by stone walls."""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .. import ground_ctx
from ..mesh import Model
from ..palette import hex_color
from ..trim import extrude_geom_nb as extrude_geom
from .base import AssetType, Param, Part
from .ground import BANK, CANAL_BED, rings_to_polygon

WATER = "#2fa6d4"  # mid cyan-blue
WATER_DEEP = "#2a92c8"
WATER_SHALLOW = "#5cc9e6"
FOAM = "#eefcfd"
RIPPLE = "#a9e6f4"
STONE = "#7f7d72"  # canal quay wall
LIP = "#c9c3b0"
WATER_LEVEL = -1.3
WALL_TOP = 0.0
QUAY_KINDS = {"canal", "basin", "lock", "reservoir", "moat", "wastewater", "lock_gate", "fountain"}  # stone walls
EARTH = "#8d8068"  # natural bank (rivers, lakes, ponds): earth slope with riprap at its foot
EARTH_LIP = "#b9a98a"
ROCKS = ["#8d8a82", "#77746d", "#a29d90", "#6a6862"]
MAX_ROCKS = 650  # per water body and tile: shores must stay a small share of the triangles


class Water(AssetType):
    name = "water"
    layer = "water"
    kind = "aggregate"
    geometry = "polygon"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#4aa3d8"
    params = [Param("water", str, "", "OSM water=* / waterway=* kind: canal basin lock reservoir get stone quay walls, "
                    "river lake pond ... a natural earth bank with riprap rocks", from_osm=True)]
    drape_lift = 0.0

    def overpass(self):
        return ['way["natural"="water"]', 'relation["natural"="water"]', 'way["waterway"="riverbank"]']

    def match(self, tags):
        return tags.get("natural") == "water" or tags.get("waterway") == "riverbank"

    def osm_params(self, tags):
        kind = tags.get("water") or ("canal" if tags.get("waterway") == "canal" else tags.get("waterway", ""))
        return {"water": kind or "natural"}

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        # one flat water body per (level, bank style): plan gives each OSM water polygon the level of its shore
        by_key: dict[tuple, list] = {}
        for s in shapes:
            kind = s["params"].get("water")  # None: imported before the bank styles existed -> the old quay walls
            quay = kind is None or kind in QUAY_KINDS
            lv = round(float(s["params"].get("level", 0.0)), 2) if ground_ctx.active() else 0.0
            by_key.setdefault((lv, quay), []).append(rings_to_polygon(s["rings"]))
        parts = []
        for (lv, quay) in sorted(by_key):
            parts += self.build_body(unary_union(by_key[(lv, quay)]).buffer(0), ext, rng, lv, quay)
        return parts

    def build_body(self, wat, ext, rng, lv, quay=True):
        """Quay walls, the water block and its surface layers of one body (`lv` = the level the flat model is shifted by)."""
        geom = wat.intersection(ext)
        wall = wat.buffer(BANK).difference(wat).intersection(ext)
        stone = hex_color(STONE if quay else EARTH)
        lip_color = LIP if quay else EARTH_LIP
        on_terrain = ground_ctx.active()
        if on_terrain:
            # quay walls follow the bank (top >= the water surface + 0.15), bottom stays at the bed
            wl = (lv + CANAL_BED, lv + WATER_LEVEL + 0.15)
            parts = [Part(s, stone, wall=wl) for s in extrude_geom(wall, -1.0, WALL_TOP)]
            parts += [Part(s, hex_color(lip_color), wall=wl) for s in extrude_geom(wall, WALL_TOP, WALL_TOP + 0.08)]
            parts += [Part(s, hex_color(WATER), fixed=True)
                      for s in extrude_geom(geom, lv + CANAL_BED - 0.6, lv + WATER_LEVEL)]
        else:
            lip = [Part(s, hex_color(lip_color)) for s in extrude_geom(wall, WALL_TOP, WALL_TOP + 0.08)]
            parts = [Part(s, stone) for s in extrude_geom(wall, CANAL_BED, WALL_TOP)] + lip
            parts += [Part(s, hex_color(WATER)) for s in extrude_geom(geom, CANAL_BED, WATER_LEVEL)]

        def layer(g, color, dz):
            g = g.intersection(ext).simplify(0.05)
            return [Part(s, hex_color(color), fixed=on_terrain)
                    for s in extrude_geom(g, lv + WATER_LEVEL + dz - 0.02, lv + WATER_LEVEL + dz)]

        # depth gradient: deeper blue core, light shallow band along the banks, thin foam line at the wall
        parts += layer(wat.buffer(-4.0, 2), WATER_DEEP, 0.02)
        parts += layer(wat.difference(wat.buffer(-3.5, 2)), WATER_SHALLOW, 0.03)
        parts += layer(wat.difference(wat.buffer(-1.6, 2)), "#b4ecf2", 0.04)
        parts += layer(wat.difference(wat.buffer(-0.45, 2)), FOAM, 0.05)
        # sparse seeded ripple lozenges on the open water
        field = wat.buffer(-2.0)
        if not field.is_empty:
            n = min(int(field.area / 55), 500)
            minx, miny, maxx, maxy = field.bounds
            ripples, tries = [], 0
            while len(ripples) < n and tries < n * 20:
                tries += 1
                x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
                L, W = rng.uniform(1.2, 2.4), rng.uniform(0.16, 0.26)
                ang = rng.uniform(-0.25, 0.25)
                c, sn = math.cos(ang), math.sin(ang)
                pts = [(x + c * dx - sn * dy, y + sn * dx + c * dy)
                       for dx, dy in ((-L, 0), (0, -W), (L, 0), (0, W))]
                poly = Polygon(pts)
                if field.contains(poly):
                    ripples.append(poly)
            if ripples:
                parts += layer(unary_union(ripples), RIPPLE, 0.08)
        if not quay:
            parts += riprap(wat, ext, rng, lv)
        return parts

    def sample(self, rng):
        return ([{"rings": [[(-40, -8), (40, -8), (40, 8), (-40, 8)]], "params": {"water": "canal"}},
                 {"rings": [[(-40, 14), (-5, 18), (30, 15), (40, 32), (-40, 32)]], "params": {"water": "river"}}],
                [(-40, -40), (40, -40), (40, 40), (-40, 40)], [])


def riprap(wat, ext, rng, lv) -> list[Part]:
    """Rocks along the foot of a natural bank (the outline of the water body inside this tile), standing on the shore."""
    m = Model()
    rings = []
    for g in getattr(wat, "geoms", [wat]):
        if g.geom_type != "Polygon" or g.is_empty:
            continue
        g = orient(g, 1.0)  # water on the left of every ring: land is on the right
        rings += [g.exterior, *g.interiors]
    clipped = [(r, r.intersection(ext)) for r in rings]
    total = sum(c.length for _, c in clipped if not c.is_empty)
    if total < 3:
        return []
    step = max(2.4, total / MAX_ROCKS)
    on_terrain = ground_ctx.active()
    xs, ys, nx, ny = [], [], [], []
    for r, _ in clipped:
        L = r.length
        d = rng.uniform(0, step)
        while d < L:
            p, q = r.interpolate(d), r.interpolate(min(L, d + 0.6))
            tx, ty = q.x - p.x, q.y - p.y
            ln = math.hypot(tx, ty) or 1.0
            off = rng.uniform(0.35, 1.3)
            x, y = p.x + ty / ln * off, p.y - tx / ln * off
            if ext.contains(Point(x, y)):
                xs.append(x), ys.append(y)
            d += step * rng.uniform(0.6, 1.4)
    if not xs:
        return []
    top = (ground_ctx.height(np.array(xs), np.array(ys)) if on_terrain else np.zeros(len(xs)))
    for x, y, h in zip(xs, ys, top):
        z = max(float(h), lv + WATER_LEVEL + 0.15) if on_terrain else 0.0
        r0 = rng.uniform(0.45, 1.0)
        m.cyl(hex_color(rng.choice(ROCKS)), x, y, r0, r0 * rng.uniform(0.35, 0.6), z - 0.35, z + rng.uniform(0.25, 0.7), n=5,
              rot=rng.uniform(0, 6.28))
    return [Part(r, k, fixed=True) for k, r in m.raws.items() if r.t]


if __name__ == "__main__":
    from .base import script_main
    script_main(Water())
