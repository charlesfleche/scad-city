"""Civic buildings and churches (Quebec Catholic churches: grey limestone, silver tin roofs, steeples).

The oriented bounding rectangle of the footprint gives the nave axis (long) and the front end
(short side, picked by `pick_front`). Walls come from the real footprint; the nave gets a tin gable
roof with standing seams, an apse at the back, side windows (pointed or round arches) between
buttresses, and a front with portal, steps, rose window and one or two bell towers with spires.
Variants are named in `variant_names` (same footprint/height).
"""

from __future__ import annotations

import math

from .. import palette
from ..palette import hex_color, shade
from .base import Part
from .building import BuildingBase, Style, edge_point, mrr_info, pick_front

GOLD = hex_color("#e0b23a")

# kind: tower layout; arch: window style; roof: nave roof colour key
VARIANTS = [
    dict(name="stone_single_spire_tin_roof", wall="LIMESTONE", roof="TIN", tower="single", spire="octagon", arch="pointed", buttress=True),
    dict(name="twin_towers_gothic", wall="LIMESTONE", roof="TIN_DARK", tower="twin", spire="octagon", arch="pointed", buttress=True),
    dict(name="romanesque_belfry", wall="LIMESTONE_WARM", roof="SLATE", tower="single", spire="low", arch="round", buttress=False),
    dict(name="copper_spire", wall="LIMESTONE", roof="COPPER", tower="single", spire="octagon_tall", arch="pointed", buttress=True),
    dict(name="brick_parish_church", wall="BRICK", roof="SLATE", tower="single", spire="pyramid", arch="round", buttress=False),
    dict(name="twin_copper_towers", wall="LIMESTONE", roof="COPPER", tower="twin", spire="octagon_tall", arch="pointed", buttress=True),
    dict(name="red_brick_ex_church_cupola", wall="BRICK_DARK", roof="SLATE", tower="single", spire="low", arch="pointed", buttress=False),
    dict(name="onion_dome_chapel", wall="CREAM", roof="TIN_DARK", tower="domes", spire="none", arch="round", buttress=False),
]


class CivicBuilding(BuildingBase):
    name = "building_civic"
    layer = "civic"
    height_range = (11.0, 17.0)
    palette = ["#c8c0ae", "#bdb5a2", "#d2cab8"]
    guide_color = "#8f7fd0"
    sample_scale = 1.6
    front_prefers = "short"
    variant_count = len(VARIANTS)
    variant_names = [v["name"] for v in VARIANTS]

    def style(self, poly, variant, rng):
        c = hex_color
        cfg = VARIANTS[variant % len(VARIANTS)]
        pool = getattr(palette, cfg["wall"])
        base = int(poly.area * 10) % len(pool)
        wall = shade(c(pool[base]), rng.uniform(0.97, 1.03))
        roofc = {"TIN": c(palette.TIN_ROOF), "TIN_DARK": c(palette.TIN_ROOF_DARK), "SLATE": c(palette.SLATE),
                 "COPPER": c(palette.COPPER)}[cfg["roof"]]
        brick = cfg["wall"].startswith("BRICK")
        trim = c(palette.LIMESTONE[2]) if brick else shade(wall, 1.1)
        return Style(wall=wall, trim=trim, cornice=shade(wall, 0.85), frame=trim, parapet=shade(wall, 0.9),
                     plinth=shade(wall, 0.72), roof=roofc, spire=shade(roofc, 0.95),
                     seam=shade(roofc, 0.8), glass=c("#34476e"), glass_alt=None, door=c("#5a3a26"),
                     cfg=cfg, stone_dark=shade(wall, 0.7))

    def floor_count(self, h):
        return 1

    def pick_floors(self, h):
        return 1

    # ------------------------------------------------------------------ frame
    def frame(self, ctx):
        info = mrr_info(ctx.poly)
        if info is None:
            return None
        (cx, cy), ul, us, L, S, fill = info
        if fill < 0.85:  # cross / T plans: take the nave = central long strip of the footprint
            from shapely.geometry import Polygon as _P
            ws = max(4.5, min(S, ctx.poly.area / L * 1.05))
            wc = (ctx.poly.centroid.x - cx) * us[0] + (ctx.poly.centroid.y - cy) * us[1]
            pts = [(cx + ul[0] * a + us[0] * (wc + w), cy + ul[1] * a + us[1] * (wc + w))
                   for a, w in ((-L, -ws / 2), (L, -ws / 2), (L, ws / 2), (-L, ws / 2))]
            strip = ctx.poly.intersection(_P(pts))
            if strip.geom_type == "MultiPolygon":
                strip = max(strip.geoms, key=lambda g: g.area)
            i2 = mrr_info(strip) if strip.geom_type == "Polygon" and not strip.is_empty else None
            if i2 and i2[5] > 0.8:
                (cx, cy), ul, us, L, S, fill = i2
                fill = 1.0 if fill > 0.8 else fill
        if L < 8 or S < 4.5:
            return None
        e = ctx.front
        # front end = the end of the long axis nearest to the picked front edge
        mx, my = (e.a[0] + e.b[0]) / 2 - cx, (e.a[1] + e.b[1]) / 2 - cy
        end = 1 if (mx * ul[0] + my * ul[1]) >= 0 else -1
        return dict(c=(cx, cy), ul=ul, us=us, L=L, S=S, fill=fill, end=end)

    def A(self, f, a, w):
        return (f["c"][0] + f["ul"][0] * a + f["us"][0] * w, f["c"][1] + f["ul"][1] * a + f["us"][1] * w)

    # ------------------------------------------------------------------ facade
    def facade(self, ctx, parts, b):
        st, h = ctx.st, ctx.h
        cfg = st.cfg
        f = ctx.f = self.frame(ctx)
        wh = min(5.2, h * 0.42)
        ww = 1.3
        for e in ctx.edges:
            if e.L < 4.5:
                continue
            if f is not None:
                fx, fy = f["ul"][0] * f["end"], f["ul"][1] * f["end"]
                if e.n[0] * fx + e.n[1] * fy > 0.85:
                    continue  # front wall: handled by the portal/tower code
            n = max(1, int((e.L - 2.0) / 4.4))
            pitch = (e.L - 2.0) / n
            o = edge_point(e, 0)
            door_s = e.L / 2 if (e is ctx.side and e.L >= 8) else None  # corner lot: side door mid-wall
            if door_s is not None:
                self.side_door(b, o, e.t, e.n, door_s, st, cfg["arch"])
            for i in range(n):
                s = 1.0 + pitch * (i + 0.5)
                if door_s is not None and abs(s - door_s) < 2.4:
                    continue
                self.lancet(b, o, e.t, e.n, s, 2.3 if h > 8 else 1.2, ww, wh, st, cfg["arch"])
            if cfg["buttress"] and h > 8:
                for i in range(n + 1):
                    s = 1.0 + pitch * i
                    if door_s is not None and abs(s - door_s) < 1.6:
                        continue
                    b.prism(o, e.n, e.t, [(-0.15, 0), (0.95, 0), (0.95, h * 0.55), (0.3, h * 0.92), (-0.15, h * 0.92)],
                            s - 0.35, s + 0.35, st.trim)
            b.box(o, e.t, e.n, 0, e.L, -0.05, 0.3, h - 0.55, h, st.cornice)
        if f is None:
            return
        self.front_face(ctx, b, f)

    def side_door(self, b, o_edge, t, n, s, st, kind):
        """Arched side entrance with a stone surround and two steps (churches on a corner lot)."""
        o = (o_edge[0] + t[0] * s, o_edge[1] + t[1] * s)
        R = 1.0
        b.box(o, t, n, -R - 0.3, R + 0.3, -0.05, 0.3, 0, 2.9, st.trim, skip=("back", "left", "right"))
        b.prism(o, t, n, self.arch_prof(R + 0.3, 2.9, kind), -0.05, 0.3, st.trim)
        b.quad(o, t, n, -R, R, 0.32, 0.0, 2.6, st.door)
        b.prism(o, t, n, self.arch_prof(R, 2.6, kind), 0.0, 0.33, shade(st.door, 0.85))
        b.quad(o, t, n, -0.04, 0.04, 0.36, 0.0, 2.6, st.stone_dark)
        for k in range(2):
            b.box(o, t, n, -R - 0.6 - 0.15 * k, R + 0.6 + 0.15 * k, 0.3, 0.7 + 0.35 * (2 - k), 0, 0.17 * (k + 1), st.trim,
                  skip=("back", "left", "right"))

    def arch_prof(self, R, zb, kind):
        if kind == "pointed":
            return [(-R, zb), (R, zb), (R * 0.92, zb + R * 0.7), (0, zb + R * 1.65), (-R * 0.92, zb + R * 0.7)]
        pts = [(-R, zb), (R, zb)]
        for k in range(1, 6):
            a = math.pi * k / 6
            pts.append((R * math.cos(a), zb + R * math.sin(a) * 0.95))
        return pts

    def lancet(self, b, o_edge, t, n, s, z0, w, hh, st, kind):
        o = (o_edge[0] + t[0] * s, o_edge[1] + t[1] * s)
        R = w / 2 + 0.28
        b.box(o, t, n, -R, R, -0.1, 0.22, z0 - 0.3, z0 + hh, st.frame)
        b.prism(o, t, n, self.arch_prof(R, z0 + hh, kind), -0.1, 0.22, st.frame)
        r2 = w / 2
        b.quad(o, t, n, -r2, r2, 0.24, z0, z0 + hh, st.glass)
        b.prism(o, t, n, self.arch_prof(r2, z0 + hh, kind), 0.0, 0.25, st.glass)
        b.quad(o, t, n, -0.05, 0.05, 0.27, z0, z0 + hh + r2 * 0.9, st.frame)  # mullion
        b.box(o, t, n, -R - 0.12, R + 0.12, -0.1, 0.4, z0 - 0.5, z0 - 0.3, st.frame)  # sill

    def rose(self, b, o, t, n, s, zc, R, st):
        p = (o[0] + t[0] * s, o[1] + t[1] * s)
        k = 14
        circ = [(R * math.cos(2 * math.pi * i / k), zc + R * math.sin(2 * math.pi * i / k)) for i in range(k)]
        b.prism(p, t, n, [(1.2 * x, zc + 1.2 * (z - zc)) for x, z in circ], -0.1, 0.2, st.frame)
        b.prism(p, t, n, circ, 0.0, 0.24, st.glass)
        for i in range(8):
            a = math.pi * i / 8
            dx, dz = math.cos(a) * R, math.sin(a) * R
            b.bar((p[0] + t[0] * dx + n[0] * 0.27, p[1] + t[1] * dx + n[1] * 0.27, zc + dz),
                  (p[0] - t[0] * dx + n[0] * 0.27, p[1] - t[1] * dx + n[1] * 0.27, zc - dz), 0.1, st.frame, 0.06,
                  ends=False)

    def front_face(self, ctx, b, f):
        st, h = ctx.st, ctx.h
        cfg = st.cfg
        L, S, end = f["L"], f["S"], f["end"]
        ul, us = f["ul"], f["us"]
        n = (ul[0] * end, ul[1] * end)
        t = us
        o = self.A(f, end * L / 2, 0)
        tw = cfg["tower"]
        # portal + steps
        pw = 2.6 if tw != "twin" else 3.0
        b.box(o, t, n, -pw / 2 - 0.6, pw / 2 + 0.6, -0.1, 0.5, 0, 4.3, st.trim)
        b.prism(o, t, n, self.arch_prof(pw / 2 + 0.6, 4.3, "pointed" if cfg["arch"] == "pointed" else "round"), -0.1, 0.5, st.trim)
        b.quad(o, t, n, -pw / 2, pw / 2, 0.52, 0.0, 3.6, st.door)
        b.prism(o, t, n, self.arch_prof(pw / 2, 3.6, "pointed" if cfg["arch"] == "pointed" else "round"), 0.0, 0.53,
                shade(st.door, 0.85))
        b.quad(o, t, n, -0.04, 0.04, 0.56, 0.0, 3.6, st.stone_dark)
        for k in range(5):
            b.box(o, t, n, -pw / 2 - 1.1 - 0.15 * k, pw / 2 + 1.1 + 0.15 * k, 0.4, 0.5 + 0.38 * (5 - k), 0, 0.17 * (k + 1), st.trim)
        # rose window above the portal (towers flank / sit in front of the gable)
        rose_z = min(h * 0.78, 4.3 + 3.6 + 1.0)
        if tw in ("twin", "domes"):
            self.rose(b, o, t, n, 0, rose_z + 1.2, min(S * 0.14, 2.0), st)
        if tw in ("single", "twin"):
            self.towers(ctx, b, f)
        if tw == "domes":
            self.domes(ctx, b, f)
        # apse at the back
        r = S * 0.3
        pa = self.A(f, -end * (L / 2 - S * 0.3), 0)
        b.column(pa, r, r, 0, h * 0.82, st.wall, n=10, rot=math.atan2(ul[1], ul[0]))
        b.column(pa, r + 0.35, r + 0.35, h * 0.82 - 0.3, h * 0.82, st.cornice, n=10, rot=math.atan2(ul[1], ul[0]))
        b.column(pa, r + 0.3, 0.1, h * 0.82, h * 0.82 + r * 1.3, st.roof, n=10, rot=math.atan2(ul[1], ul[0]))

    # ------------------------------------------------------------------ towers
    def towers(self, ctx, b, f):
        st, h = ctx.st, ctx.h
        cfg = st.cfg
        L, S, end = f["L"], f["S"], f["end"]
        twin = cfg["tower"] == "twin"
        ts = max(4.2, min(8.0, S * (0.27 if twin else 0.42)))
        d = L / 2 - ts / 2 + 0.2
        offs = [0.0] if not twin else [-(S / 2 - ts / 2 - 0.1), (S / 2 - ts / 2 - 0.1)]
        for off in offs:
            p = self.A(f, end * d, off)
            self.one_tower(b, st, p, f["ul"], f["us"], ts, h, cfg, end)

    def one_tower(self, b, st, p, ul, us, ts, h, cfg, end):
        zs = h + (6.0 if cfg["spire"] != "low" else 3.0)
        x0, x1 = -ts / 2, ts / 2
        wallc, trim = st.wall, st.trim
        # shaft, with string courses and a lancet + louvres
        b.box(p, ul, us, x0, x1, x0, x1, 0.0, zs, wallc)
        for z in (zs * 0.34, zs * 0.67):
            b.box(p, ul, us, x0 - 0.15, x1 + 0.15, x0 - 0.15, x1 + 0.15, z, z + 0.3, trim)
        b.box(p, ul, us, x0 - 0.15, x1 + 0.15, x0 - 0.15, x1 + 0.15, 0.0, 0.8, st.plinth)
        nfr = (ul[0] * end, ul[1] * end)
        tfr = (-nfr[1], nfr[0])
        self.lancet(b, (p[0] + nfr[0] * ts / 2, p[1] + nfr[1] * ts / 2), tfr, nfr, 0, zs * 0.37, 1.1, 3.0, st, cfg["arch"])
        for sgn in (-1, 1):  # lancets on the sides of the tower shaft
            ns = (us[0] * sgn, us[1] * sgn)
            ts_ = (-ns[1], ns[0])
            self.lancet(b, (p[0] + ns[0] * ts / 2, p[1] + ns[1] * ts / 2), ts_, ns, 0, zs * 0.37, 1.1, 3.0, st, cfg["arch"])
        # belfry: slightly narrower, tall dark arched openings on 4 faces
        bh = ts * 0.8
        i = 0.18
        b.box(p, ul, us, x0 + i, x1 - i, x0 + i, x1 - i, zs, zs + bh, wallc)
        b.box(p, ul, us, x0 - 0.2, x1 + 0.2, x0 - 0.2, x1 + 0.2, zs - 0.35, zs, st.cornice)
        dark = hex_color("#232838")
        for ax in ((ul, us), (us, ul)):
            for sg in (1, -1):
                nn = (ax[0][0] * sg, ax[0][1] * sg)
                tt = (-nn[1], nn[0])
                q = (p[0] + nn[0] * (ts / 2 - i), p[1] + nn[1] * (ts / 2 - i))
                R = ts * 0.17
                for sx in (-0.5, 0.5):
                    pp = (q[0] + tt[0] * sx * ts * 0.5, q[1] + tt[1] * sx * ts * 0.5)
                    b.box(pp, tt, nn, -R - 0.12, R + 0.12, 0.0, 0.1, zs + 0.45, zs + bh * 0.62, trim)
                    b.quad(pp, tt, nn, -R, R, 0.12, zs + 0.55, zs + bh * 0.62, dark)
                    b.prism(pp, tt, nn, self.arch_prof(R, zs + bh * 0.62, cfg["arch"]), 0.0, 0.11, dark)
        zb = zs + bh
        b.box(p, ul, us, x0 - 0.3, x1 + 0.3, x0 - 0.3, x1 + 0.3, zb, zb + 0.5, st.cornice)
        zb += 0.5
        # corner pinnacles
        if cfg["spire"] in ("octagon", "octagon_tall") and ts > 4.5:
            for sx in (-1, 1):
                for sy in (-1, 1):
                    q = (p[0] + ul[0] * sx * (ts / 2 + 0.05) + us[0] * sy * (ts / 2 + 0.05),
                         p[1] + ul[1] * sx * (ts / 2 + 0.05) + us[1] * sy * (ts / 2 + 0.05))
                    b.box(q, ul, us, -0.3, 0.3, -0.3, 0.3, zb - 0.5, zb + 1.2, wallc)
                    b.column(q, 0.42, 0.0, zb + 1.2, zb + 2.6, st.spire, n=4, rot=math.pi / 4)
        rot = math.atan2(ul[1], ul[0])
        sp = cfg["spire"]
        top = zb
        if sp in ("octagon", "octagon_tall"):
            sh = ts * (3.4 if sp == "octagon_tall" else 2.7)
            b.column(p, ts * 0.62, ts * 0.06, zb, zb + sh, st.spire, n=8, rot=math.pi / 8 + rot)
            # lucarnes (small gabled openings) on the spire
            for k in range(4):
                a = rot + math.pi / 2 * k
                rr = ts * 0.62 * (1 - 0.3) - 0.1
                q = (p[0] + math.cos(a) * rr, p[1] + math.sin(a) * rr)
                nn = (math.cos(a), math.sin(a))
                tt = (-nn[1], nn[0])
                b.box(q, tt, nn, -0.35, 0.35, -0.1, 0.45, zb + sh * 0.3, zb + sh * 0.3 + 1.1, st.wall)
                b.prism(q, tt, nn, [(-0.45, zb + sh * 0.3 + 1.1), (0.45, zb + sh * 0.3 + 1.1), (0, zb + sh * 0.3 + 1.9)], -0.1, 0.5, st.spire)
                b.quad(q, tt, nn, -0.18, 0.18, 0.47, zb + sh * 0.3 + 0.2, zb + sh * 0.3 + 1.0, dark)
            top = zb + sh
        elif sp == "pyramid":
            sh = ts * 1.1
            b.column(p, ts * 0.78, 0.0, zb, zb + sh, st.spire, n=4, rot=math.pi / 4 + rot)
            top = zb + sh
        elif sp == "low":
            sh = ts * 0.75
            b.column(p, ts * 0.74, 0.0, zb, zb + sh, st.spire, n=4, rot=math.pi / 4 + rot)
            top = zb + sh
        # cross
        b.box(p, ul, us, -0.1, 0.1, -0.1, 0.1, top, top + 2.0, GOLD)
        b.box(p, ul, us, -0.55, 0.55, -0.08, 0.08, top + 1.1, top + 1.35, GOLD)

    def domes(self, ctx, b, f):
        """Three onion domes on drums along the nave ridge (Ukrainian church)."""
        st, h = ctx.st, ctx.h
        L, S = f["L"], f["S"]
        rise = min(S * 0.38, 6.0)
        dome = hex_color("#2f9aa0")
        for k, a in enumerate((-0.32, 0.0, 0.32)):
            p = self.A(f, a * L, 0)
            r = min(2.2, S * 0.2) * (1.0 if k == 1 else 0.75)
            z0 = h + rise
            b.column(p, r, r, z0, z0 + 1.8, st.wall, n=8)
            b.column(p, r + 0.15, r + 0.15, z0 + 1.8, z0 + 2.1, st.trim, n=8)
            zz = z0 + 2.1
            for rr, dz in ((r * 1.35, r * 0.7), (r * 1.1, r * 0.8), (r * 0.5, r * 0.8), (r * 0.12, r * 0.6)):
                nxt = rr
                b.column(p, r * 0.9 if zz == z0 + 2.1 else prev, nxt, zz, zz + dz, dome, n=10)
                prev = nxt
                zz += dz
            b.box(p, f["ul"], f["us"], -0.07, 0.07, -0.07, 0.07, zz, zz + 1.6, GOLD)
            b.box(p, f["ul"], f["us"], -0.45, 0.45, -0.06, 0.06, zz + 0.9, zz + 1.1, GOLD)

    # ------------------------------------------------------------------ roof
    def roof(self, ctx, parts, b):
        st, poly, h = ctx.st, ctx.poly, ctx.h
        f = getattr(ctx, "f", None)
        if f is None or f["fill"] < 0.72 or poly.area > f["L"] * f["S"] * 1.12:
            self.flat_roof(ctx, parts, cornice=0.7, parapet=1.0)
        if f is not None and f["fill"] >= 0.72:
            self.gable(ctx, b, f)

    def gable(self, ctx, b, f):
        st, h = ctx.st, ctx.h
        L, S = f["L"], f["S"]
        ul, us = f["ul"], f["us"]
        rise = min(S * 0.38, 6.0)
        ov = 0.6
        hs = S / 2
        o = f["c"]
        b.prism(o, us, ul, [(-hs, h), (hs, h), (0, h + rise)], -L / 2, L / 2, st.wall)
        th = 0.35
        P = lambda a, w, z: (o[0] + ul[0] * a + us[0] * w, o[1] + ul[1] * a + us[1] * w, z)  # noqa: E731
        for sg in (-1, 1):
            ext = hs + ov
            x1, z1 = sg * ext, h + rise - rise * ext / hs
            b.prism(o, us, ul, [(0, h + rise + 0.05), (x1, z1 + 0.05), (x1, z1 - th), (0, h + rise - th)],
                    -L / 2 - ov, L / 2 + ov, st.roof)
            # standing seams (tin look)
            k = max(2, int((L + 2 * ov) / 1.5))
            for i in range(k + 1):
                a = -L / 2 - ov + (L + 2 * ov) * i / k
                b.bar(P(a, 0, h + rise + 0.09), P(a, x1, z1 + 0.09), 0.07, st.seam, 0.04, ends=False)
        b.bar(P(-L / 2 - ov, 0, h + rise + 0.12), P(L / 2 + ov, 0, h + rise + 0.12), 0.16, st.seam, 0.1)
        # eave cross at the back gable
        pe = self.A(f, -f["end"] * L / 2, 0)
        b.box(pe, ul, us, -0.08, 0.08, -0.08, 0.08, h + rise, h + rise + 2.0, GOLD)
        b.box(pe, ul, us, -0.08, 0.08, -0.5, 0.5, h + rise + 1.1, h + rise + 1.3, GOLD)
        if st.cfg["tower"] != "single":
            pf = self.A(f, f["end"] * L / 2, 0)
            b.box(pf, ul, us, -0.08, 0.08, -0.08, 0.08, h + rise, h + rise + 2.2, GOLD)
            b.box(pf, ul, us, -0.08, 0.08, -0.5, 0.5, h + rise + 1.2, h + rise + 1.4, GOLD)


if __name__ == "__main__":
    from .base import script_main
    script_main(CivicBuilding())
