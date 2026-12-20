"""Industrial buildings: old brick factories (think Nordelec along the Lachine Canal).

Tall bays of big framed windows, a stone belt course on every floor, parapet with stone cap.
Roof variants (same footprint/height): 0 = flat + roof boxes (+ chimney on big footprints),
1 = sawtooth roof on the oriented bounding rectangle (near-rectangular footprints, else flat
with a water tank), 2 = flat + water tower + chimney.
"""

from __future__ import annotations

import math

from .. import palette
from ..mesh import cone, cylinder, extrude_geom
from ..palette import hex_color, shade
from .base import Part
from .building import (BuildingBase, Style, bay_centers, edge_point, mrr_info, window)


class IndustrialBuilding(BuildingBase):
    name = "building_industrial"
    layer = "industrial"
    height_range = (8.0, 18.0)
    palette = ["#a85d45", "#8f9aa6", "#b9a68c", "#7d8a97"]
    svg_color = "#8f9aa6"
    sample_scale = 2.5
    front_prefers = "long"

    def style(self, poly, variant, rng):
        c = hex_color
        base = int(poly.area * 10) % 5
        if variant == 2 and rng.random() < 0.5:
            wall = c(palette.CONCRETE[base % 3])
        else:
            wall = c(palette.BRICK_FACTORY[(base + variant * 2) % 5])
        wall = shade(wall, rng.uniform(0.96, 1.04))
        stone = c(palette.TRIM_STONE)
        return Style(wall=wall, trim=stone, cornice=stone, frame=c("#e9dfc6") if variant != 1 else c("#7c8a96"),
                     parapet=shade(wall, 0.9), plinth=shade(wall, 0.6), roof=c((palette.ROOFS_BIG if poly.area > 1200 else palette.ROOFS_BIG + palette.ROOFS_COOL[:2] + palette.ROOFS_WARM[:2])[(base + variant * 3) % (3 if poly.area > 1200 else 7)]),
                     glass=c(palette.GLASS[variant % 3]), glass_alt=c(palette.GLASS_WARM), door=c("#4a4a52"))

    def floor_count(self, h):
        return max(1, round(h / 4.2))

    def facade(self, ctx, parts, b):
        st, hf, rng = ctx.st, ctx.hf, ctx.rng
        wh = min(3.2, hf * 0.68)
        w = 1.8
        # window budget: grow the pitch on huge walls
        total_len = sum(e.L for e in ctx.edges if e.L >= 4)
        pitch = max(3.9, total_len * ctx.floors / 200)
        for e in ctx.edges:
            if e.L < 4:
                continue
            centers = bay_centers(e.L, pitch, w + 0.6, margin=1.2, max_n=200)
            for fl in range(ctx.floors):
                z0 = fl * hf + (1.0 if fl == 0 else (hf - wh) / 2 + 0.2)
                zh = min(wh, hf - 1.4) if fl == 0 else wh
                for s in centers:
                    window(b, e, s, z0, w, zh, st, border=0.3, sill=False, mullion=True, rng=rng)
            # belt courses
            o = edge_point(e, e.L / 2)
            for fl in range(1, ctx.floors):
                b.box(o, e.t, e.n, -e.L / 2, e.L / 2, -0.05, 0.14, fl * hf - 0.2, fl * hf + 0.15, st.trim)
        # big loading door on the front
        if ctx.front.L > 8:
            e = ctx.front
            s = e.L / 2 if ctx.variant != 1 else e.L * 0.3
            o = edge_point(e, s)
            b.box(o, e.t, e.n, -1.7, 1.7, -0.1, 0.3, 0.7, 4.0, st.trim)
            b.quad(o, e.t, e.n, -1.4, 1.4, 0.32, 0.7, 3.8, hex_color("#4a4f5a"))

    def roof(self, ctx, parts, b):
        st, poly, h, v = ctx.st, ctx.poly, ctx.h, ctx.variant
        info = mrr_info(poly)
        saw = v == 1 and info is not None and info[5] > 0.9 and min(info[3], info[4]) > 8
        self.flat_roof(ctx, parts, cornice=0.6, parapet=0.9 if not saw else 0.5)
        if saw:
            self.sawtooth(ctx, b, info)
        else:
            self.roof_boxes(ctx, parts, b)
            self.roof_units(ctx, b, pitch=13.0, max_n=40)
        if v == 2 or (v == 0 and poly.area > 500) or (v == 1 and not saw and poly.area > 300):
            self.stack_or_tank(ctx, parts, b, tank=(v != 0))

    def sawtooth(self, ctx, b, info):
        st, h = ctx.st, ctx.h
        (cx, cy), ul, us, L, S, _ = info
        # teeth repeat along the long axis, ridges run along the short axis
        pitch = 4.5 if L > 18 else 3.5
        n = max(2, int((L - 1.5) / pitch))
        pitch = (L - 1.5) / n
        hs = 2.3
        origin = (cx - ul[0] * (L - 1.5) / 2, cy - ul[1] * (L - 1.5) / 2)
        for i in range(n):
            o = (origin[0] + ul[0] * pitch * i, origin[1] + ul[1] * pitch * i)
            # vertical glazed face at a=0, slope falls to a=pitch
            b.prism(o, ul, us, [(0, h + 0.1), (0, h + 0.1 + hs), (pitch, h + 0.1)], -(S / 2 - 0.9), S / 2 - 0.9,
                    hex_color("#6c7c8c"))
            b.quad(o, us, (-ul[0], -ul[1]), -(S / 2 - 1.0), S / 2 - 1.0, -0.02, h + 0.4, h + 0.1 + hs - 0.1,
                   hex_color("#9cc4de"))

    def roof_boxes(self, ctx, parts, b):
        poly, h, rng = ctx.poly, ctx.h, ctx.rng
        if poly.area < 60:
            return
        if poly.area > 300:  # grid of skylights: gives the big roofs some scale
            from shapely.geometry import box as sbox
            inner = poly.buffer(-3.0)
            x0, y0, x1, y1 = poly.bounds
            sky = hex_color("#a8d4ea")
            count = 0
            step_x, step_y = 9.0, 7.0
            while (x1 - x0) / step_x * (y1 - y0) / step_y > 45:
                step_x *= 1.3
                step_y *= 1.3
            x = x0 + step_x / 2
            while x < x1:
                y = y0 + step_y / 2
                while y < y1:
                    if not inner.is_empty and inner.contains(sbox(x - 1.6, y - 1.2, x + 1.6, y + 1.2)):
                        b.box((x, y), (1, 0), (0, 1), -1.5, 1.5, -1.0, 1.0, h + 0.1, h + 0.6, sky)
                        count += 1
                    y += step_y
                x += step_x
        for _ in range(2 if poly.area < 400 else 3):
            p = poly.representative_point()
            sx, sy = rng.uniform(2, 4), rng.uniform(2, 4)
            b.box((p.x, p.y), (1, 0), (0, 1), -sx / 2, sx / 2, -sy / 2, sy / 2, h + 0.1, h + rng.uniform(1.2, 2.2),
                  hex_color("#8a8a92"))

    def stack_or_tank(self, ctx, parts, b, tank):
        poly, h = ctx.poly, ctx.h
        inner = poly.buffer(-2.5)
        if inner.is_empty:
            return
        pts = [inner.representative_point(), inner.centroid]
        p = pts[0] if ctx.variant != 2 else (pts[1] if inner.contains(pts[1]) else pts[0])
        if tank:
            # water tank on four legs
            x, y = p.x, p.y
            for dx in (-0.9, 0.9):
                for dy in (-0.9, 0.9):
                    b.box((x + dx, y + dy), (1, 0), (0, 1), -0.12, 0.12, -0.12, 0.12, h + 0.1, h + 2.3, hex_color(palette.IRON))
            parts.append(Part(cylinder(1.5, 2.2, (x, y, h + 2.3)), hex_color("#9b6a45")))
            parts.append(Part(cone(1.6, 0.05, 1.0, (x, y, h + 4.5)), hex_color("#6a4a35")))
        else:
            ch = 8 + 0.4 * min(h, 20)
            parts.append(Part(cone(1.1, 0.75, ch, (p.x, p.y, h + 0.1)), hex_color("#9a4a38")))
            parts.append(Part(cylinder(0.95, 0.5, (p.x, p.y, h + 0.1 + ch)), hex_color("#4a3a35")))


if __name__ == "__main__":
    from .base import script_main
    script_main(IndustrialBuilding())
