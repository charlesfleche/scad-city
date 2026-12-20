"""Residential buildings: Montreal plexes (brick, flat roof, cornice, exterior staircases).

Front facade = see `building.pick_front` (short side of an elongated footprint). Front and back get
regular framed windows; the other edges get sparser ones (toy look: no blind walls).
Variants (same footprint and height): 0 = brick + stair & balconies, 1 = cream/other brick +
balconies on every floor, 2 = painted siding + stoop and porch.
"""

from __future__ import annotations

import math

from .. import palette
from ..palette import hex_color, shade
from .base import Part
from .building import (BuildingBase, Style, bay_centers, door, edge_point, window)


class ResidentialBuilding(BuildingBase):
    name = "building_residential"
    layer = "residential"
    height_range = (7.0, 11.5)
    palette = palette.BRICK + palette.CREAM[:2]
    svg_color = "#d98a6a"
    sample_scale = 1.0

    def style(self, poly, variant, rng):
        c = lambda h: hex_color(h)  # noqa: E731
        base = int(poly.area * 10) % len(palette.BRICK)
        if variant == 0:
            wall = c(palette.BRICK[base])
            trim, cornice = c(palette.TRIM_LIGHT), c(palette.TRIM_LIGHT)
        elif variant == 1:
            if rng.random() < 0.5:
                wall = c(palette.CREAM[base % len(palette.CREAM)])
                cornice = c(palette.BRICK[(base + 2) % len(palette.BRICK)])
            else:
                wall = c(palette.BRICK[(base + 3) % len(palette.BRICK)])
                cornice = c(palette.CREAM[0])
            trim = c(palette.TRIM_LIGHT)
        else:
            wall = c(palette.PASTEL[(base + rng.randint(0, 5)) % len(palette.PASTEL)])
            trim = (1.0, 0.98, 0.93)
            cornice = trim
        wall = shade(wall, rng.uniform(0.96, 1.04))
        return Style(wall=wall, trim=trim, cornice=cornice, frame=trim, parapet=shade(wall, 0.92),
                     plinth=hex_color("#8f8579"), roof=hex_color((palette.ROOFS_WARM + palette.ROOFS_COOL)[(base * 3 + variant * 4 + rng.randint(0, 2)) % 10]),
                     glass=hex_color(palette.GLASS[variant % 3]), glass_alt=hex_color(palette.GLASS_WARM),
                     door=hex_color(palette.DOORS[rng.randint(0, 4)]),
                     stair=hex_color(["#3d3d48", "#4a3a35", "#2f4a45"][rng.randint(0, 2)]),
                     conc=hex_color("#c4bcae"))

    def floor_count(self, h):
        return max(1, min(4, round(h / 3.3)))

    def facade(self, ctx, parts, b):
        st, front, hf, rng, v = ctx.st, ctx.front, ctx.hf, ctx.rng, ctx.variant
        fn = front.n
        # --- which edges get windows
        for e in ctx.edges:
            dot = e.n[0] * fn[0] + e.n[1] * fn[1]
            is_front = e.idx == front.idx
            if e.L < 4:
                continue
            self.edge_windows(ctx, b, e, full=is_front)
        # string courses on the front (chunky horizontal bands between floors)
        o = edge_point(front, front.L / 2)
        for fl in range(1, ctx.floors):
            b.box(o, front.t, fn, -front.L / 2, front.L / 2, -0.05, 0.12, fl * hf - 0.15, fl * hf + 0.15, st.cornice)
        # --- front extras
        L = front.L
        if L < 4.5:
            return
        if v == 0 and L >= 6:
            self.staircase(ctx, b)
        elif v == 1:
            self.balconies(ctx, b, floors=range(1, ctx.floors))
        else:
            self.stoop(ctx, b)

    def edge_windows(self, ctx, b, e, full):
        st, hf, rng = ctx.st, ctx.hf, ctx.rng
        wh = min(2.3, hf * 0.64)
        w = 1.45
        centers = bay_centers(e.L, 2.7 if full else 4.2, w + 0.5, margin=1.0, max_n=4 if e.L < 30 else 12)
        if not centers:
            return
        door_i = (0 if (ctx.variant % 2 == 0) else len(centers) - 1) if full else -1
        stair_zone = getattr(ctx, "stair_zone", None)
        for fl in range(ctx.floors):
            z0 = fl * hf + (0.9 if fl == 0 else (hf - wh) / 2 + 0.1)
            for i, s in enumerate(centers):
                if fl == 0 and i == door_i:
                    door(b, e, s, 1.2, 2.3, st, z0=0.7)
                    continue
                window(b, e, s, z0 if fl else 1.0, w, wh if fl else min(wh, hf * 0.58), st, border=0.27,
                       sill=full, mullion=full, rng=rng)

    def staircase(self, ctx, b):
        """Straight exterior staircase to the 2nd floor, climbing along the facade."""
        st, e, hf = ctx.st, ctx.front, ctx.hf
        if ctx.floors < 2:
            return
        Ls = min(4.2, e.L - 2.8)
        if Ls < 2.5:
            return
        flip = ctx.poly.area % 2 > 1
        hs = hf  # height of the landing = 2nd floor level
        t = e.t
        if flip:  # high end near edge end
            s_hi = e.L - 0.6
            o = edge_point(e, s_hi - 1.4 - Ls)
            u = t
        else:
            s_hi = 0.6
            o = edge_point(e, s_hi + 1.4 + Ls)
            u = (-t[0], -t[1])
        n = e.n
        # slanted slab: wedge profile (a along u, z)
        b.prism(o, u, n, [(0, 0), (Ls, 0), (Ls, hs - 0.1), (0, 0.5)], 0.35, 1.55, st.conc)
        # landing at the high end
        hi_c = (o[0] + u[0] * (Ls + 0.7), o[1] + u[1] * (Ls + 0.7))
        b.box(hi_c, u, n, -0.7, 0.7, 0.2, 1.7, hs - 0.25, hs, st.conc)
        # railing along the outer side of the stair + landing
        b.prism(o, u, n, [(0, 0.5), (Ls + 1.4, hs - 0.1), (Ls + 1.4, hs + 0.8), (0, 1.4)], 1.5, 1.7, st.stair)
        b.box(hi_c, u, n, -0.7, 0.7, 1.6, 1.7, hs, hs + 0.8, st.stair)
        # door at the top of the stair
        s_door = e.L - 0.6 - 0.7 if flip else 0.6 + 0.7
        door(b, e, s_door, 1.1, 2.2, st, z0=hs, color=st.door)
        self.balconies(ctx, b, floors=range(2, ctx.floors), s_center=s_door, w=1.8)

    def balconies(self, ctx, b, floors, s_center=None, w=None):
        st, e, hf = ctx.st, ctx.front, ctx.hf
        if s_center is None:
            cs = bay_centers(e.L, 2.7, 1.8, margin=1.0, max_n=4)
            if not cs:
                return
            s_center = cs[len(cs) // 2] if ctx.variant != 2 else cs[0]
            w = min(3.2, e.L * 0.5)
        o = edge_point(e, s_center)
        t, n = e.t, e.n
        for fl in floors:
            z = fl * hf
            b.box(o, t, n, -w / 2, w / 2, 0.0, 1.5, z - 0.3, z, st.trim)
            b.box(o, t, n, -w / 2, w / 2, 1.4, 1.55, z, z + 0.9, st.stair)
            for sgn in (-1, 1):
                b.box(o, t, n, sgn * w / 2 - 0.075, sgn * w / 2 + 0.075, 0.0, 1.55, z, z + 0.9, st.stair)

    def stoop(self, ctx, b):
        """Porch: three steps and a roofed landing at the ground-floor door."""
        st, e = ctx.st, ctx.front
        cs = bay_centers(e.L, 2.7, 1.8, margin=1.0, max_n=4)
        if not cs:
            return
        s = cs[-1]
        o = edge_point(e, s)
        t, n = e.t, e.n
        for i in range(3):
            b.box(o, t, n, -1.1, 1.1, 0.0, 0.5 * (3 - i), 0.0, 0.2 * (i + 1), st.trim)
        b.box(o, t, n, -1.3, 1.3, 0.0, 1.6, 2.9, 3.15, st.stair)  # little porch roof
        for sgn in (-1, 1):
            b.box(o, t, n, sgn * 1.2 - 0.1, sgn * 1.2 + 0.1, 0.0, 1.5, 0.0, 2.9, st.trim)
        if ctx.floors >= 2:
            self.balconies(ctx, b, floors=range(2, ctx.floors), s_center=cs[0], w=min(3.0, e.L * 0.45))

    def roof(self, ctx, parts, b):
        self.flat_roof(ctx, parts)
        # brick chimney + roof hatch
        st, h, rng = ctx.st, ctx.h, ctx.rng
        inner = ctx.poly.buffer(-1.8)
        if inner.is_empty:
            return
        x0, y0, x1, y1 = inner.bounds
        for i in range(2):
            p = inner.representative_point() if i == 0 else inner.centroid
            if not inner.contains(p):
                continue
            if i == 0:
                b.box((p.x, p.y), (1, 0), (0, 1), -0.45, 0.45, -0.45, 0.45, h + 0.1, h + 2.0, hex_color("#a8503c"))
                b.box((p.x, p.y), (1, 0), (0, 1), -0.6, 0.6, -0.6, 0.6, h + 2.0, h + 2.2, hex_color("#6a5a55"))
            elif rng.random() < 0.6:
                b.box((p.x + 1.2, p.y), (1, 0), (0, 1), -0.7, 0.7, -0.5, 0.5, h + 0.1, h + 0.7, hex_color("#cfc8bb"))
        if ctx.poly.area > 40:
            p = ctx.poly.representative_point()
            b.box((p.x, p.y), (1, 0), (0, 1), -1.1, 1.1, -1.1, 1.1, ctx.h + 0.1, ctx.h + 1.4,
                  shade(ctx.st.wall, 0.85))


if __name__ == "__main__":
    from .base import script_main
    script_main(ResidentialBuilding())
