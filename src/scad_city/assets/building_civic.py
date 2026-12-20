"""Civic buildings and churches: stone nave with a gable roof, steeple tower with a pointed spire.

Near-rectangular footprints (fill ratio of the oriented bounding rectangle >= 0.8): gable roof
(two slanted slabs over a wall-colored gable) along the long axis of the rectangle, tower(s)
at one short end. Irregular footprints fall back to a flat roof + tower at one end.
Variants (same footprint/height): 0 = one tower + slate roof, 1 = tower at the other end +
copper green roof, 2 = twin towers + brown-red roof.
"""

from __future__ import annotations

import math

from .. import palette
from ..palette import hex_color, shade
from .base import Part
from .building import BuildingBase, Style, bay_centers, edge_point, list_edges, mrr_info, window
from .building import Edge


class CivicBuilding(BuildingBase):
    name = "building_civic"
    layer = "civic"
    height_range = (11.0, 17.0)
    palette = ["#c8c0ae", "#bdb5a2", "#d2cab8"]
    svg_color = "#8f7fd0"
    sample_scale = 1.6
    front_prefers = "short"

    def style(self, poly, variant, rng):
        c = hex_color
        base = int(poly.area * 10) % 3
        wall = shade(c(palette.STONE[(base + variant) % 3]), rng.uniform(0.97, 1.03))
        roofc = [c(palette.SLATE), c(palette.COPPER), c("#8f4a42")][variant % 3]
        return Style(wall=wall, trim=c(palette.TRIM_LIGHT), cornice=shade(wall, 0.8), frame=c(palette.TRIM_LIGHT),
                     parapet=shade(wall, 0.9), plinth=shade(wall, 0.7), roof=roofc,
                     spire=shade(roofc, 0.9), glass=c("#3a4f78"), glass_alt=None, door=c("#6a3f2a"))

    def floor_count(self, h):
        return 1

    def build_detailed(self, poly, h, variant, rng):
        self._info = mrr_info(poly)
        return super().build_detailed(poly, h, variant, rng)

    def nave(self, ctx):
        info = mrr_info(ctx.poly)
        if info and info[5] >= 0.8 and info[3] > 8 and info[4] > 5:
            return info
        return None

    def facade(self, ctx, parts, b):
        st, h = ctx.st, ctx.h
        wh = min(4.2, h * 0.38)
        for e in ctx.edges:
            if e.L < 4:
                continue
            for s in bay_centers(e.L, 4.2, 1.8, margin=1.5, max_n=12):
                z0 = 2.2 if h > 8 else 1.2
                window(b, e, s, z0, 1.3, wh, st, border=0.3, sill=False, mullion=True, rng=None)
                # pointed top: little triangle in frame color above the glass
                o = edge_point(e, s)
                b.prism(o, e.t, e.n, [(-0.95, z0 + wh + 0.3), (0.95, z0 + wh + 0.3), (0, z0 + wh + 1.3)],
                        -0.1, 0.3, st.frame)

    def roof(self, ctx, parts, b):
        st, poly, h, v = ctx.st, ctx.poly, ctx.h, ctx.variant
        info = self.nave(ctx)
        if info is None:
            self.flat_roof(ctx, parts, cornice=0.7, parapet=1.0)
            info = mrr_info(poly)
            if info is None:
                return
            self.towers(ctx, parts, b, info, h)
            return
        (cx, cy), ul, us, L, S, _ = info
        self.gable(ctx, b, info)
        self.towers(ctx, parts, b, info, h)

    def gable(self, ctx, b, info):
        st, h = ctx.st, ctx.h
        (cx, cy), ul, us, L, S, _ = info
        rise = min(S * 0.38, 6.0)
        ov = 0.7
        o = (cx, cy)
        hs = S / 2
        # wall-colored gable triangle (fills the ends)
        b.prism(o, us, ul, [(-hs, h), (hs, h), (0, h + rise)], -L / 2, L / 2, st.wall)
        for sg in (-1, 1):
            ext = hs + ov
            x1, z1 = sg * ext, h + rise - rise * ext / hs  # eave
            th = 0.4
            b.prism(o, us, ul, [(0, h + rise + 0.05), (x1, z1 + 0.05), (x1, z1 - th), (0, h + rise - th)],
                    -L / 2 - ov, L / 2 + ov, st.roof)

    def towers(self, ctx, parts, b, info, h):
        st, v = ctx.st, ctx.variant
        (cx, cy), ul, us, L, S, _ = info
        end = -1 if v % 2 else 1
        n_tow = 2 if v == 2 and S > 9 else 1
        ts = max(4.0, min(7.0, S * (0.55 if n_tow == 1 else 0.38)))
        th = h * 0.7 + 8.0
        for k in range(n_tow):
            off = 0 if n_tow == 1 else (-1 if k == 0 else 1) * (S / 2 - ts / 2 - 0.3)
            d = L / 2 - ts / 2 + 0.1
            p = (cx + ul[0] * d * end + us[0] * off, cy + ul[1] * d * end + us[1] * off)
            self.one_tower(b, st, p, ul, us, ts, h, th, end)

    def one_tower(self, b, st, p, ul, us, ts, h, th, end):
        zt = h + th  # top of the shaft
        x0, x1 = -ts / 2, ts / 2
        # shaft (stone), reaching from the ground
        b.box(p, ul, us, x0, x1, x0, x1, 0.0, zt, st.wall)
        # stone band + belfry slightly narrower with dark openings
        b.box(p, ul, us, x0 - 0.25, x1 + 0.25, x0 - 0.25, x1 + 0.25, zt - 0.5, zt, st.cornice)
        bz = zt + 2.8
        i = 0.2
        b.box(p, ul, us, x0 + i, x1 - i, x0 + i, x1 - i, zt, bz, st.wall)
        b.box(p, ul, us, x0 - 0.15, x1 + 0.15, x0 - 0.15, x1 + 0.15, bz, bz + 0.5, st.cornice)
        # belfry openings on the 4 sides (dark arches approximated by tall quads)
        dark = hex_color("#2c3144")
        for ax, nr, sgn in ((ul, us, 1), (ul, us, -1), (us, ul, 1), (us, ul, -1)):
            n = (ax[0] * sgn, ax[1] * sgn)
            t = (-n[1], n[0])
            b.quad(p, t, n, -0.55, 0.55, ts / 2 - i + 0.03, zt + 0.6, zt + 2.3, dark)
        # pointed spire (pyramid)
        r = ts / 2 + 0.25
        corners = [(p[0] + ul[0] * sx * r + us[0] * sy * r, p[1] + ul[1] * sx * r + us[1] * sy * r, bz + 0.5)
                   for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        b.pyramid(corners, (p[0], p[1], bz + 0.5 + ts * 2.0), st.spire)
        # gold cross/ball at the tip
        b.box((p[0], p[1]), ul, us, -0.1, 0.1, -0.1, 0.1, bz + 0.5 + ts * 2.0, bz + 0.5 + ts * 2.0 + 1.1, hex_color("#e6b83c"))
        b.box((p[0], p[1]), ul, us, -0.4, 0.4, -0.08, 0.08, bz + 0.5 + ts * 2.0 + 0.6, bz + 0.5 + ts * 2.0 + 0.85,
              hex_color("#e6b83c"))
        # main door at the foot of the tower, on the tower face pointing outward (end direction)
        n = (ul[0] * end, ul[1] * end)
        t = (-n[1], n[0])
        po = p
        b.box(po, t, n, -1.2, 1.2, ts / 2 - 0.05, ts / 2 + 0.3, 0.0, 3.6, st.trim)
        b.quad(po, t, n, -0.9, 0.9, ts / 2 + 0.32, 0.0, 3.3, st.door)


if __name__ == "__main__":
    from .base import script_main
    script_main(CivicBuilding())
