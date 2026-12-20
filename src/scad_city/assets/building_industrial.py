"""Industrial buildings of the Lachine Canal district.

`style` param: "heritage_brick" (multi-storey brick mill/factory: rusticated stone base, brick piers
running full height with Art Deco caps, long rows of multi-paned steel windows, penthouses, a round
brick chimney on a 2-storey powerhouse corner: Le Nordelec), "sawtooth_works" (low brick works under
a sawtooth roof), "modern_shed" (metal-clad shed with loading docks). "auto" (default): heritage
when `levels` >= 5 (or the walls are >= 20 m), else picked by variant.
Footprints may have holes (courtyards): their walls get facades facing the courtyard.
"""

from __future__ import annotations

import math

from shapely.geometry import Polygon, box as sbox
from shapely.geometry.polygon import orient

from .. import palette
from ..mesh import cone, cylinder, extrude_geom
from ..palette import hex_color, shade
from .base import Param, Part
from .roof_props import membrane, roof_variety
from .building import (BuildingBase, Ctx, Style, bay_centers, edge_point, list_edges, mrr_info,
                       pick_front, window)

STYLES = ["auto", "heritage_brick", "modern_shed", "sawtooth_works"]
VNAMES = ["brick_mill_heritage", "sawtooth_works", "modern_shed_loading_docks", "brick_warehouse_water_tank"]
AUTO_STYLE = ["heritage_brick", "sawtooth_works", "modern_shed", "heritage_brick"]


class IndustrialBuilding(BuildingBase):
    name = "building_industrial"
    layer = "industrial"
    height_range = (8.0, 18.0)
    palette = ["#a85d45", "#8f9aa6", "#b9a68c", "#7d8a97"]
    guide_color = "#8f9aa6"
    sample_scale = 2.5
    front_prefers = "long"
    variant_count = 4
    variant_names = VNAMES

    def extra_params(self):
        return [Param("style", str, "auto", "heritage_brick | modern_shed | sawtooth_works (auto: by levels / variant)",
                      choices=STYLES, from_osm=True)]

    def randomize(self, osm_params, rng):
        out = super().randomize(osm_params, rng)
        if "style" not in osm_params:
            out["style"] = "auto"
        return out

    def resolved_style(self, variant, h):
        sty = getattr(self, "style_now", "auto")
        if sty not in STYLES[1:]:
            sty = "heritage_brick" if (self.levels >= 5 or h >= 20) else AUTO_STYLE[variant % 4]
        return sty

    def build(self, params, variant, rng):
        self.style_now = params.get("style", "auto")
        lv = int(params.get("levels") or 0)
        h = float(params["height"])
        if lv >= 5 and self.resolved_style_levels(lv, h) == "heritage_brick" and h < lv * 3.6:
            params = dict(params, height=lv * 4.1)
        return super().build(params, variant, rng)

    def resolved_style_levels(self, lv, h):
        sty = getattr(self, "style_now", "auto")
        if sty in STYLES[1:]:
            return sty
        return "heritage_brick" if lv >= 5 or h >= 20 else "x"

    # ------------------------------------------------------------------ style
    def style(self, poly, variant, rng):
        c = hex_color
        base = int(poly.area * 10) % 5
        sty = self.sty
        if sty == "modern_shed":
            wall = c(["#9aa6b0", "#b8b2a4", "#a9b0b4"][variant % 3])
        elif sty == "heritage_brick" and not (variant == 3):
            wall = c(["#9a4a36", "#8d4533", "#a0503a", "#8a4636", "#94483a"][(base + variant) % 5])
        else:
            wall = c(palette.BRICK_FACTORY[(base + variant * 2) % 5])
        wall = shade(wall, rng.uniform(0.97, 1.03))
        stone = c(palette.LIMESTONE_WARM[0]) if sty == "heritage_brick" else c(palette.TRIM_STONE)
        frame = {"heritage_brick": c("#d9d4c0"), "sawtooth_works": c("#e9dfc6"), "modern_shed": c("#707a84")}[sty]
        return Style(wall=wall, trim=stone, cornice=stone, frame=frame,
                     parapet=shade(wall, 0.9), plinth=shade(wall, 0.6) if sty != "heritage_brick" else c("#9b9588"),
                     roof=c(["#bdb6a6", "#c4bdac", "#b5b0a4"][(base + variant) % 3]) if sty == "heritage_brick" else membrane(poly, c(palette.ROOFS_BIG[(base + variant * 3) % 6]), "ind"),
                     glass=c("#26364a") if sty == "heritage_brick" else c(palette.GLASS[variant % 3]),
                     glass_alt=c(palette.GLASS_WARM) if sty != "heritage_brick" else None, door=c("#4a4a52"),
                     sty=sty)

    def floor_count(self, h):
        return max(1, round(h / (4.1 if self.sty == "heritage_brick" else 4.2)))

    def pick_floors(self, h):
        if self.sty == "heritage_brick" and self.levels:
            return max(1, min(24, self.levels))
        return self.floor_count(h)

    # ------------------------------------------------------------------ build driver
    def build_detailed(self, poly, h, variant, rng):
        self.sty = self.resolved_style(variant, h)
        self.ph = None
        self.ph_h = 0.0
        main = poly
        if self.sty == "heritage_brick" and poly.area > 1100:
            try:
                main, self.ph = self.split_powerhouse(poly)
            except Exception:
                main, self.ph = poly, None
        if self.ph is not None:
            self.ph_h = 2 * h / max(1, self.pick_floors(h))
        self.orig = poly
        return super().build_detailed(main, h, variant, rng)

    def split_powerhouse(self, poly):
        """Cut a corner block (the powerhouse) off the footprint: (main, powerhouse) or (poly, None)."""
        edges = list_edges(Polygon(poly.exterior))
        n = len(edges)
        best, best_score = None, 0.0
        for i, e in enumerate(edges):  # vertex between edge i (arrives) and edge i+1 (leaves) = e.b
            nx = edges[(i + 1) % n]
            if e.L < 18 or nx.L < 18:
                continue
            cross = e.t[0] * nx.t[1] - e.t[1] * nx.t[0]
            if cross < 0.5:  # CCW polygon: left turn > 30 deg = convex corner
                continue
            score = min(e.L, nx.L)
            if score > best_score:
                best, best_score = (e, nx), score
        if best is None:
            return poly, None
        e, nx = best
        V = e.b
        d1 = nx.t
        d2 = (-e.t[0], -e.t[1])
        A, B = min(15.0, nx.L - 4), min(13.0, e.L - 4)
        quad = Polygon([V, (V[0] + d1[0] * A, V[1] + d1[1] * A),
                        (V[0] + d1[0] * A + d2[0] * B, V[1] + d1[1] * A + d2[1] * B),
                        (V[0] + d2[0] * B, V[1] + d2[1] * B)])
        ph = poly.intersection(quad)
        main = poly.difference(quad.buffer(0.01))
        if ph.geom_type != "Polygon" or ph.area < 60 or main.is_empty:
            return poly, None
        if main.geom_type != "Polygon":
            main = max(main.geoms, key=lambda g: g.area)
        if main.area < poly.area * 0.5:
            return poly, None
        return orient(main.simplify(0.05), 1.0), orient(ph.simplify(0.05), 1.0)

    # ------------------------------------------------------------------ body
    def body(self, ctx, parts, b):
        super().body(ctx, parts, b)
        if self.ph is not None:
            st = ctx.st
            for s in extrude_geom(self.ph.buffer(0.12, join_style=2), 0, 0.7):
                parts.append(Part(s, st.plinth))
            for s in extrude_geom(self.ph, 0.7, self.ph_h):
                parts.append(Part(s, st.wall))

    # ------------------------------------------------------------------ facade
    def facade(self, ctx, parts, b):
        if ctx.st.sty == "heritage_brick":
            self.heritage_facade(ctx, parts, b)
        elif ctx.st.sty == "modern_shed":
            self.shed_facade(ctx, b)
        else:
            self.works_facade(ctx, b)

    def cut_edge(self, e):
        if self.ph is None:
            return False
        mid = ((e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2)
        from shapely.geometry import Point
        p = Point(mid)
        return p.distance(self.ph.exterior) < 0.2 and p.distance(self.orig.boundary) > 0.5

    def heritage_facade(self, ctx, parts, b):
        st, h, rng = ctx.st, ctx.h, ctx.rng
        floors = ctx.floors
        hf = h / floors
        total = sum(e.L for e in ctx.edges if e.L >= 3)
        pitch = max(5.4, total * floors / 640.0)
        for e in ctx.edges:
            if e.L < 3:
                continue
            z_min = self.ph_h if self.cut_edge(e) else 0.0
            self.heritage_edge(b, e, st, h, floors, pitch, z_min=z_min)
        self.entrance(ctx, b)
        if ctx.side is not None:  # corner lot: smaller doorway on the second street
            self.entrance(ctx, b, ctx.side, 0.7)
        if self.ph is not None:
            for e in list_edges(self.ph):
                mid = ((e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2)
                from shapely.geometry import Point
                if e.L < 3 or Point(mid).distance(self.orig.boundary) > 0.3:
                    continue  # only the walls that are really outside
                self.heritage_edge(b, e, st, self.ph_h, 2, pitch, caps=False)

    def heritage_edge(self, b, e, st, h, floors, pitch, z_min=0.0, caps=True):
        L = e.L
        pw = 0.9
        hf = h / floors
        base_h = min(hf, 4.6)
        o = edge_point(e, 0)
        t, n = e.t, e.n
        wall, stone = st.wall, st.trim
        if z_min <= 0:  # rusticated stone base
            b.box(o, t, n, 0, L, -0.02, 0.14, 0, base_h, stone)
            g = shade(stone, 0.78)
            z = 0.55
            while z < base_h - 0.2:
                b.quad(o, t, n, 0, L, 0.145, z, z + 0.05, g)
                z += 0.6
            b.box(o, t, n, 0, L, -0.02, 0.26, base_h, base_h + 0.25, stone)  # string course
        nb = max(1, round((L - pw) / pitch))
        bay = (L - pw) / nb
        pier = shade(wall, 1.08)
        span = shade(wall, 0.9)
        zt = h - 0.8
        z_start = max(base_h + 0.25, z_min)
        for i in range(nb + 1):  # piers
            s = pw / 2 + i * bay
            b.box(o, t, n, s - pw / 2, s + pw / 2, -0.02, 0.2, z_start, zt, pier)
            if caps and zt > 5:  # Art Deco stepped caps at the cornice line
                b.box(o, t, n, s - pw / 2 - 0.2, s + pw / 2 + 0.2, -0.02, 0.32, zt - 0.55, zt - 0.15, stone)
                b.box(o, t, n, s - pw / 2 + 0.05, s + pw / 2 - 0.05, 0.0, 0.36, zt - 0.15, zt + 0.5, shade(stone, 1.06))
        ow = bay - pw - 0.2
        for fl in range(floors):
            zf = fl * hf
            if zf + hf <= z_min + 0.01:
                continue
            if fl == 0:
                z0, z1 = 0.95, base_h - 0.55
            else:
                z0, z1 = zf + 0.85, zf + hf - 0.45
                b.box(o, t, n, 0, L, -0.02, 0.1, zf - 0.12, zf + 0.5, span)  # spandrel band
            if z1 - z0 < 0.8 or z0 < z_min:
                continue
            for i in range(nb):
                s = pw / 2 + bay * (i + 0.5)
                # frame quad then 3x2 dark panes on top
                b.quad(o, t, n, s - ow / 2, s + ow / 2, 0.035, z0, z1, st.frame)
                pw3 = (ow - 0.12) / 2
                ph2 = (z1 - z0 - 0.12) / 2
                for ix in range(2):
                    for iz in range(2):
                        b.quad(o, t, n, s - ow / 2 + 0.04 + ix * (pw3 + 0.04), s - ow / 2 + 0.04 + ix * (pw3 + 0.04) + pw3,
                               0.05, z0 + 0.04 + iz * (ph2 + 0.04), z0 + 0.04 + iz * (ph2 + 0.04) + ph2, st.glass)
            # window sills in stone
            if fl > 0:
                for i in range(nb):
                    s = pw / 2 + bay * (i + 0.5)
                    b.box(o, t, n, s - ow / 2 - 0.1, s + ow / 2 + 0.1, 0.0, 0.18, z0 - 0.12, z0, stone)

    def entrance(self, ctx, b, e=None, k=1.0):
        """Stone-framed doorway; `k` scales the width (the corner-lot side door is narrower)."""
        e = e or ctx.front
        if e.L < 12:
            return
        st = ctx.st
        s = e.L / 2
        o = edge_point(e, s)
        t, n = e.t, e.n
        base = min(ctx.hf, 4.6)
        b.box(o, t, n, -2.5 * k, 2.5 * k, -0.05, 0.6, 0, base + 1.4, shade(st.trim, 1.05), skip=("back", "left", "right"))
        b.box(o, t, n, -2.8 * k, 2.8 * k, -0.05, 0.8, base + 1.4, base + 1.9, st.trim, skip=("back",))
        b.quad(o, t, n, -1.5 * k, 1.5 * k, 0.62, 0.0, base - 0.4, hex_color("#2b2f3a"))
        b.quad(o, t, n, -0.04, 0.04, 0.64, 0.0, base - 0.4, hex_color("#c9b16a"))
        for j in range(3):  # steps
            b.box(o, t, n, (-2.2 - j * 0.2) * k, (2.2 + j * 0.2) * k, 0.6, 1.0 + 0.4 * (3 - j), 0, 0.2 * (j + 1), st.trim,
                  skip=("back", "left", "right"))

    # modern shed ------------------------------------------------------------------
    def shed_facade(self, ctx, b):
        st, h, rng = ctx.st, ctx.h, ctx.rng
        tones = [st.wall, shade(st.wall, 0.92), shade(st.wall, 1.05)]
        total = sum(e.L for e in ctx.edges)
        stripe = max(1.0, total / 600.0)
        dock = hex_color("#3a3f4a")
        for e in ctx.edges:
            if e.L < 1.0:
                continue
            o = edge_point(e, 0)
            n = max(1, int(e.L / stripe))
            w = e.L / n
            for i in range(n):
                b.quad(o, e.t, e.n, i * w, (i + 1) * w, 0.015, 0.7, h - 0.5, tones[(i * 5 + i // 4) % 3])
            b.box(o, e.t, e.n, 0, e.L, -0.02, 0.12, 0, 0.9, shade(st.wall, 0.6))
            if e.L > 12:
                k = max(1, int((e.L - 4) / 12))
                for j in range(k):  # loading dock doors with bumper + canopy
                    s = 3.0 + (e.L - 6.0) * (j + 0.5) / k
                    b.box(o, e.t, e.n, s - 1.8, s + 1.8, -0.05, 0.3, 0.9, 4.0, hex_color("#c9c9cf"))
                    b.quad(o, e.t, e.n, s - 1.5, s + 1.5, 0.32, 1.0, 3.8, dock)
                    b.box(o, e.t, e.n, s - 2.0, s + 2.0, -0.05, 1.6, 4.1, 4.3, hex_color("#5b6270"))
                    b.box(o, e.t, e.n, s - 1.8, s + 1.8, 0.3, 1.0, 0.0, 1.1, hex_color("#8f8d88"))
            if e is ctx.side and e.L > 8:  # corner lot: personnel door with a canopy beside the docks
                s = 1.8
                b.box(o, e.t, e.n, s - 0.7, s + 0.7, -0.05, 0.12, 0.0, 2.4, st.frame)
                b.quad(o, e.t, e.n, s - 0.55, s + 0.55, 0.13, 0.0, 2.2, dock)
                b.box(o, e.t, e.n, s - 1.1, s + 1.1, -0.05, 1.0, 2.5, 2.65, hex_color("#5b6270"), skip=("back",))
            if e.L > 6 and h > 6:  # ribbon window band
                b.quad(o, e.t, e.n, 1.0, e.L - 1.0, 0.03, h - 2.3, h - 1.0, st.glass)

    def works_facade(self, ctx, b):
        st, hf, rng = ctx.st, ctx.hf, ctx.rng
        wh = min(3.4, hf * 0.7)
        total = sum(e.L for e in ctx.edges if e.L >= 4)
        pitch = max(3.9, total * ctx.floors / 200)
        for e in ctx.edges:
            if e.L < 4:
                continue
            centers = bay_centers(e.L, pitch, 2.4, margin=1.2, max_n=200)
            for fl in range(ctx.floors):
                z0 = fl * hf + (1.0 if fl == 0 else (hf - wh) / 2 + 0.2)
                zh = min(wh, hf - 1.4) if fl == 0 else wh
                for s in centers:
                    window(b, e, s, z0, 1.8, zh, st, border=0.3, sill=True, mullion=True, rng=rng, lintel=True)
            o = edge_point(e, e.L / 2)
            for fl in range(1, ctx.floors):
                b.box(o, e.t, e.n, -e.L / 2, e.L / 2, -0.05, 0.14, fl * hf - 0.2, fl * hf + 0.15, st.trim)
        for e, w in ((ctx.front, 1.7), (ctx.side, 1.2)):
            if e is None or e.L <= 8:
                continue
            s = e.L / 2 if ctx.variant != 1 else e.L * 0.3
            o = edge_point(e, s)
            b.box(o, e.t, e.n, -w, w, -0.1, 0.3, 0.7, 4.0, st.trim, skip=("back", "left", "right"))
            b.quad(o, e.t, e.n, -w * 0.82, w * 0.82, 0.32, 0.7, 3.8, hex_color("#4a4f5a"))

    # ------------------------------------------------------------------ roof
    def roof(self, ctx, parts, b):
        st, poly, h, v = ctx.st, ctx.poly, ctx.h, ctx.variant
        sty = st.sty
        info = mrr_info(poly)
        saw = sty == "sawtooth_works" and info is not None and info[5] > 0.88 and min(info[3], info[4]) > 8
        self.flat_roof(ctx, parts, cornice=0.8 if sty == "heritage_brick" else 0.6,
                       parapet=1.1 if sty == "heritage_brick" else (0.9 if not saw else 0.5))
        if self.ph is not None:
            self.ph_roof(ctx, parts, b)
        if saw:
            self.sawtooth(ctx, b, info)
        elif sty == "heritage_brick":
            self.penthouses(ctx, parts, b)
            if poly.area > 1100:
                self.factory_roof(ctx, parts, b)
        else:
            self.roof_boxes(ctx, parts, b)
            self.roof_units(ctx, b, pitch=13.0, max_n=40)
        if sty == "sawtooth_works" and not saw and poly.area > 300:
            self.stack_or_tank(ctx, parts, b, tank=True)
        elif sty == "heritage_brick" and v == 3 and poly.area > 150:
            self.stack_or_tank(ctx, parts, b, tank=True)
        elif sty == "heritage_brick" and self.ph is None and poly.area > 500 and ctx.floors < 5:
            self.stack_or_tank(ctx, parts, b, tank=False)
        if sty != "heritage_brick" and not saw and poly.area < 1500:
            roof_variety(b, ctx, "ind")

    def ph_roof(self, ctx, parts, b):
        st, ph, hp = ctx.st, self.ph, self.ph_h
        for s in extrude_geom(ph.buffer(0.3, join_style=2, mitre_limit=2.5), hp - 0.7, hp):
            parts.append(Part(s, st.cornice))
        inner = ph.buffer(-0.35, join_style=2)
        for s in extrude_geom(inner, hp, hp + 0.12):
            parts.append(Part(s, st.roof))
        # round brick chimney, truncated, with bands
        inn = ph.buffer(-4.0)
        if inn.is_empty:
            return
        p = inn.representative_point()
        ctop = ctx.h * 0.92
        brick = shade(st.wall, 1.02)
        cx, cy = p.x, p.y
        b.column((cx, cy), 2.9, 2.7, 0.0, hp, st.trim, n=16)  # stone foot
        b.column((cx, cy), 2.3, 1.5, hp, ctop, brick, n=16)
        for frac in (0.35, 0.65, 0.9):
            z = hp + (ctop - hp) * frac
            r = 2.3 + (1.5 - 2.3) * frac
            b.column((cx, cy), r + 0.18, r + 0.18, z, z + 0.35, shade(st.trim, 0.9), n=16)
        b.column((cx, cy), 1.7, 1.7, ctop, ctop + 0.5, shade(st.trim, 0.8), n=16)  # truncated top cap
        b.column((cx, cy), 0.8, 0.8, ctop + 0.5, ctop + 0.55, hex_color("#2b2b30"), n=12)

    def penthouses(self, ctx, parts, b):
        """Elevator boxes / stair towers / HVAC on a heritage flat roof."""
        poly, h, rng, st = ctx.poly, ctx.h, ctx.rng, ctx.st
        inner = poly.buffer(-5.0)
        if inner.is_empty:
            return
        x0, y0, x1, y1 = inner.bounds
        step = 26.0
        while (x1 - x0) / step * (y1 - y0) / step > 14:
            step *= 1.3
        brick = shade(st.wall, 0.95)
        n = 0
        x = x0 + step / 2
        while x < x1 and n < 14:
            y = y0 + step / 2
            while y < y1 and n < 14:
                sx, sy = rng.uniform(5.0, 8.0), rng.uniform(4.0, 6.0)
                if inner.contains(sbox(x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2)):
                    hh = rng.uniform(3.0, 4.2)
                    b.box((x, y), (1, 0), (0, 1), -sx / 2, sx / 2, -sy / 2, sy / 2, h + 0.1, h + hh, brick)
                    b.box((x, y), (1, 0), (0, 1), -sx / 2 - 0.25, sx / 2 + 0.25, -sy / 2 - 0.25, sy / 2 + 0.25, h + hh, h + hh + 0.3, st.trim)
                    n += 1
                y += step
            x += step
        self.roof_units(ctx, b, pitch=22.0, max_n=20)

    def factory_roof(self, ctx, parts, b):
        """Big heritage factory: roofed courtyards (lid + long skylight strips), water tower, vents."""
        poly, h, st, rng = ctx.poly, ctx.h, ctx.st, ctx.rng
        glass, frame = hex_color("#9ec6dc"), hex_color("#6b7078")
        hull = poly.convex_hull
        lids = hull.difference(poly).buffer(-0.6)
        zl = h * 0.62  # courtyards are roofed at the 5th floor: the wings rise above the lid
        for g in getattr(lids, "geoms", [lids]):
            if g.is_empty or g.geom_type != "Polygon" or g.area < 120:
                continue
            for s in extrude_geom(g, zl - 0.3, zl):
                parts.append(Part(s, shade(st.roof, 0.95)))
            info = mrr_info(g)
            if info is None:
                continue
            (cx, cy), ul, us, L, S, _ = info
            nstrip = max(1, int(S / 7.0))
            for i in range(nstrip):
                r = (i + 0.5) * S / nstrip - S / 2
                sw, sl = min(2.0, S / nstrip * 0.3), L / 2 - 2.0
                if sl < 3:
                    continue
                o = (cx + us[0] * r, cy + us[1] * r)
                b.box(o, ul, us, -sl - 0.2, sl + 0.2, -sw - 0.2, sw + 0.2, zl, zl + 0.25, frame)
                b.prism(o, us, ul, [(-sw, zl + 0.25), (0, zl + 1.15), (sw, zl + 0.25)], -sl, sl, glass)
        # glazed ridge skylights on the main roof too, long strips along the wings
        info = mrr_info(poly)
        inner = poly.buffer(-4.0)
        if info is not None and not inner.is_empty:
            (cx, cy), ul, us, L, S, _ = info
            for r in (-S * 0.18, S * 0.18):
                line = Polygon([(cx + ul[0] * s + us[0] * (r + d), cy + ul[1] * s + us[1] * (r + d))
                                for s, d in ((-L, -1), (L, -1), (L, 1), (-L, 1))]).intersection(inner)
                for g in getattr(line, "geoms", [line]):
                    if g.geom_type == "Polygon" and g.area > 40:
                        gi = mrr_info(g)
                        if gi is None or gi[3] < 10:
                            continue
                        (gx, gy), gu, gs, GL, GS, _ = gi
                        b.box((gx, gy), gu, gs, -GL / 2 + 1, GL / 2 - 1, -0.9, 0.9, h + 0.1, h + 0.4, frame)
                        b.prism((gx, gy), gs, gu, [(-0.8, h + 0.4), (0, h + 1.2), (0.8, h + 0.4)],
                                -GL / 2 + 1.2, GL / 2 - 1.2, glass)
        # water tower on legs (typical Montreal factory roof)
        wt = poly.buffer(-6.0)
        if not wt.is_empty:
            p = wt.representative_point()
            x, y = p.x, p.y
            leg = hex_color("#4b4540")
            wood = hex_color("#8a6240")
            for dx in (-1.6, 1.6):
                for dy in (-1.6, 1.6):
                    b.box((x + dx, y + dy), (1, 0), (0, 1), -0.14, 0.14, -0.14, 0.14, h + 0.1, h + 3.6, leg)
            for z in (h + 1.4, h + 2.6):  # cross bracing rings
                b.box((x, y), (1, 0), (0, 1), -1.75, 1.75, -1.75, -1.6, z, z + 0.1, leg)
                b.box((x, y), (1, 0), (0, 1), -1.75, 1.75, 1.6, 1.75, z, z + 0.1, leg)
                b.box((x, y), (1, 0), (0, 1), -1.75, -1.6, -1.75, 1.75, z, z + 0.1, leg)
                b.box((x, y), (1, 0), (0, 1), 1.6, 1.75, -1.75, 1.75, z, z + 0.1, leg)
            b.column((x, y), 2.1, 2.1, h + 3.6, h + 7.0, wood, n=16, bottom=True)
            for z in (h + 4.2, h + 5.3, h + 6.4):  # iron hoops
                b.column((x, y), 2.18, 2.18, z, z + 0.12, leg, n=16)
            b.column((x, y), 2.3, 0.1, h + 7.0, h + 8.6, hex_color("#5a4a3c"), n=16)
        # vent stacks along the roof edge
        rim = poly.buffer(-2.0)
        if not rim.is_empty:
            ring = rim.exterior
            for i in range(6):
                q = ring.interpolate((i + 0.5) / 6 * ring.length)
                b.column((q.x, q.y), 0.35, 0.35, h + 0.1, h + 1.6, hex_color("#7c7f85"), n=8)
                b.column((q.x, q.y), 0.6, 0.0, h + 1.6, h + 2.0, hex_color("#5c5f66"), n=8)

    def sawtooth(self, ctx, b, info):
        st, h = ctx.st, ctx.h
        (cx, cy), ul, us, L, S, _ = info
        pitch = 4.5 if L > 18 else 3.5
        n = max(2, int((L - 1.5) / pitch))
        pitch = (L - 1.5) / n
        hs = 2.3
        origin = (cx - ul[0] * (L - 1.5) / 2, cy - ul[1] * (L - 1.5) / 2)
        for i in range(n):
            o = (origin[0] + ul[0] * pitch * i, origin[1] + ul[1] * pitch * i)
            b.prism(o, ul, us, [(0, h + 0.1), (0, h + 0.1 + hs), (pitch, h + 0.1)], -(S / 2 - 0.9), S / 2 - 0.9,
                    hex_color("#6c7c8c"))
            b.quad(o, us, (-ul[0], -ul[1]), -(S / 2 - 1.0), S / 2 - 1.0, -0.02, h + 0.4, h + 0.1 + hs - 0.1,
                   hex_color("#9cc4de"))

    def roof_boxes(self, ctx, parts, b):
        poly, h, rng = ctx.poly, ctx.h, ctx.rng
        if poly.area < 60:
            return
        if poly.area > 300:  # grid of skylights: gives the big roofs some scale
            inner = poly.buffer(-3.0)
            x0, y0, x1, y1 = poly.bounds
            sky = hex_color("#a8d4ea")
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
                        ctx.taken.append(sbox(x - 1.5, y - 1.0, x + 1.5, y + 1.0))
                    y += step_y
                x += step_x
        for _ in range(2 if poly.area < 400 else 3):
            p = poly.representative_point()
            sx, sy = rng.uniform(2, 4), rng.uniform(2, 4)
            b.box((p.x, p.y), (1, 0), (0, 1), -sx / 2, sx / 2, -sy / 2, sy / 2, h + 0.1, h + rng.uniform(1.2, 2.2),
                  hex_color("#8a8a92"))
            ctx.taken.append(sbox(p.x - sx / 2, p.y - sy / 2, p.x + sx / 2, p.y + sy / 2))

    def stack_or_tank(self, ctx, parts, b, tank):
        poly, h = ctx.poly, ctx.h
        inner = poly.buffer(-2.5)
        if inner.is_empty:
            return
        p = inner.representative_point()
        ctx.taken.append(sbox(p.x - 2.0, p.y - 2.0, p.x + 2.0, p.y + 2.0))
        if tank:
            x, y = p.x, p.y
            for dx in (-0.9, 0.9):
                for dy in (-0.9, 0.9):
                    b.box((x + dx, y + dy), (1, 0), (0, 1), -0.12, 0.12, -0.12, 0.12, h + 0.1, h + 2.3, hex_color(palette.IRON))
            b.column((x, y), 1.5, 1.5, h + 2.3, h + 4.5, hex_color("#9b6a45"), n=14, bottom=True)
            b.column((x, y), 1.6, 0.05, h + 4.5, h + 5.5, hex_color("#6a4a35"), n=14)
        else:
            ch = 8 + 0.4 * min(h, 20)
            b.column((p.x, p.y), 1.1, 0.75, h + 0.1, h + 0.1 + ch, hex_color("#9a4a38"), n=12)
            b.column((p.x, p.y), 0.95, 0.95, h + 0.1 + ch, h + 0.6 + ch, hex_color("#4a3a35"), n=12)


if __name__ == "__main__":
    from .base import script_main
    script_main(IndustrialBuilding())
