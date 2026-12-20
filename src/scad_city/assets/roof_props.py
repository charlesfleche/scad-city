"""Seeded rooftop variety for flat-roofed buildings: membrane colours, patches and small props.

`membrane(...)` picks the roof colour (dark tar / white roof / light grey / a few green) and
`roof_variety(...)` scatters props on the roof inside the parapet. Everything is deterministic from the
footprint (area + centroid), NOT the variant, so a roof never changes between variants of the same lot.
Props are placed by rejection sampling in the front-edge frame; every placed footprint goes into
`ctx.taken` (shapely polygons) so nothing overlaps (also roof cats, roof_units / roof_boxes grids).
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Polygon

from ..palette import hex_color, shade
from ..util import make_rng

TAR = "tar"
WHITE_ROOFS = ["#d9d7cf", "#cfd0cb", "#e0ddd2", "#c8c9c6"]
LIGHT_GREY = ["#a4a6a6", "#b3b0a8", "#9a9d9f"]
GREEN_ROOFS = ["#6f8d62", "#7b9468", "#62866f"]

AC_BODY, AC_DARK = hex_color("#d2d5da"), hex_color("#4a4f5a")
METAL, METAL_DARK = hex_color("#8a8a90"), hex_color("#6b6d73")
PVC = hex_color("#e8e5dc")
GLASS = hex_color("#9cc4de")
DECK, WOOD_DARK = hex_color("#b98a56"), hex_color("#6a4a35")
LEAF = [hex_color("#5f8a4a"), hex_color("#6f9a4f"), hex_color("#7aa65a")]
CHAIR = [hex_color("#d9593d"), hex_color("#4f86c6"), hex_color("#e7c14a"), hex_color("#f1ede2")]
BRICK_CH = [hex_color("#a8503c"), hex_color("#8c4a38"), hex_color("#b4654a")]


def _rng(tag, poly):
    c = poly.centroid
    return make_rng("roofvar", tag, round(poly.area, 2), round(c.x, 1), round(c.y, 1))


def membrane(poly, base, kind="res"):
    """Roof colour: keep `base` (dark tar etc.) mostly, else white / light grey / green membrane."""
    r = _rng("membrane", poly).random()
    p_white, p_grey, p_green = {"res": (0.24, 0.12, 0.07), "com": (0.22, 0.08, 0.06), "ind": (0.18, 0.08, 0.04)}[kind]
    rng = _rng("membrane2", poly)
    if r < p_white:
        return hex_color(rng.choice(WHITE_ROOFS))
    if r < p_white + p_grey:
        return hex_color(rng.choice(LIGHT_GREY))
    if r < p_white + p_grey + p_green:
        return hex_color(rng.choice(GREEN_ROOFS))
    return base


class Placer:
    """Rejection-samples oriented rectangles on the roof (front-edge frame), avoiding `ctx.taken`."""

    def __init__(self, ctx, rng, margin=1.3, front_clear=2.3):
        self.ctx, self.rng = ctx, rng
        e = ctx.front
        self.t, self.n = e.t, e.n
        region = ctx.poly.buffer(-margin, join_style=2)
        if not region.is_empty and front_clear:
            region = region.difference(LineString([e.a, e.b]).buffer(front_clear))
        self.region = region
        self.minx, self.miny, self.maxx, self.maxy = region.bounds if not region.is_empty else (0, 0, 0, 0)

    def rect(self, x, y, a, b, rot=None):
        t, n = self.t, self.n
        pts = [(x + t[0] * s + n[0] * r, y + t[1] * s + n[1] * r) for s, r in ((-a, -b), (a, -b), (a, b), (-a, b))]
        return Polygon(pts)

    def place(self, a, b, tries=30, gap=0.3, near=None):
        """Centre (x, y) of a free a x b (half sizes) rectangle, or None. `near=(x,y,r)` biases to a spot."""
        if self.region.is_empty:
            return None
        rng, taken = self.rng, self.ctx.taken
        for _ in range(tries):
            if near is not None:
                x, y = near[0] + rng.uniform(-near[2], near[2]), near[1] + rng.uniform(-near[2], near[2])
            else:
                x, y = rng.uniform(self.minx, self.maxx), rng.uniform(self.miny, self.maxy)
            r = self.rect(x, y, a, b)
            if not self.region.contains(r):
                continue
            g = r.buffer(gap)
            if any(g.intersects(o) for o in taken):
                continue
            taken.append(r)
            return x, y
        return None


# ---- props ------------------------------------------------------------------------------------------
def _box(b, p, t, n, a, bb, z0, z1, col):
    b.box(p, t, n, -a, a, -bb, bb, z0, z1, col)


def ac_unit(b, pl, h, rng):
    """One or two heat-pump boxes, with a dark fan grille on top."""
    k = 1 if rng.random() < 0.6 else 2
    s = rng.uniform(0.55, 0.8)
    p = pl.place(s * k + 0.2, 0.7)
    if p is None:
        return
    t, n = pl.t, pl.n
    for i in range(k):
        c = (p[0] + t[0] * (i * 2 - (k - 1)) * s, p[1] + t[1] * (i * 2 - (k - 1)) * s)
        hh = rng.uniform(0.6, 0.9)
        b.box(c, t, n, -s, s, -0.6, 0.6, h + 0.1, h + 0.1 + hh, AC_BODY)
        b.box(c, t, n, -s * 0.6, s * 0.6, -0.38, 0.38, h + 0.1 + hh, h + 0.16 + hh, AC_DARK)


def hatch(b, pl, h, rng):
    p = pl.place(0.7, 0.6)
    if p is None:
        return
    b.box(p, pl.t, pl.n, -0.6, 0.6, -0.5, 0.5, h + 0.1, h + 0.75, METAL)
    b.box(p, pl.t, pl.n, -0.7, 0.7, -0.6, 0.6, h + 0.75, h + 0.9, METAL_DARK)


def vents(b, pl, h, rng):
    """1-3 thin plumbing stacks; one has a little cap."""
    for i in range(rng.choice((1, 2, 2, 3))):
        p = pl.place(0.2, 0.2, gap=0.5)
        if p is None:
            return
        hh = rng.uniform(0.9, 1.6)
        b.column(p, 0.1, 0.1, h + 0.1, h + 0.1 + hh, PVC, n=5)
        if rng.random() < 0.4:
            b.column(p, 0.2, 0.2, h + 0.1 + hh, h + 0.2 + hh, METAL, n=5)


def skylight(b, pl, h, rng):
    a, bb = rng.uniform(0.7, 1.1), rng.uniform(0.6, 0.9)
    p = pl.place(a + 0.1, bb + 0.1)
    if p is None:
        return
    b.box(p, pl.t, pl.n, -a - 0.1, a + 0.1, -bb - 0.1, bb + 0.1, h + 0.1, h + 0.35, METAL)
    b.box(p, pl.t, pl.n, -a, a, -bb, bb, h + 0.35, h + 0.5, GLASS)


def dish(b, pl, h, rng):
    p = pl.place(0.5, 0.5)
    if p is None:
        return
    col = rng.choice((hex_color("#e8e8ea"), hex_color("#c9ccd2")))
    b.column(p, 0.07, 0.07, h + 0.1, h + 1.0, METAL_DARK, n=4)
    b.column((p[0], p[1]), 0.15, 0.5, h + 1.0, h + 1.35, col, n=7)


def terrace(b, pl, h, rng):
    """Wooden deck, two planters, a couple of chairs and a parasol."""
    a, bb = 1.7, 1.4
    p = pl.place(a, bb, tries=60)
    if p is None:
        return False
    t, n = pl.t, pl.n
    b.box(p, t, n, -a, a, -bb, bb, h + 0.1, h + 0.28, DECK)
    for sgn in (-1, 1):
        c = (p[0] + t[0] * sgn * (a - 0.45) + n[0] * (bb - 0.35), p[1] + t[1] * sgn * (a - 0.45) + n[1] * (bb - 0.35))
        b.box(c, t, n, -0.4, 0.4, -0.25, 0.25, h + 0.28, h + 0.72, WOOD_DARK)
        b.box(c, t, n, -0.35, 0.35, -0.2, 0.2, h + 0.72, h + 0.84, rng.choice(LEAF))
    for sgn in (-1, 1):
        c = (p[0] + t[0] * sgn * 0.55 - n[0] * 0.2, p[1] + t[1] * sgn * 0.55 - n[1] * 0.2)
        col = rng.choice(CHAIR)
        b.box(c, t, n, -0.28, 0.28, -0.28, 0.28, h + 0.28, h + 0.62, col)
        b.box(c, t, n, -0.28, 0.28, -0.34, -0.22, h + 0.62, h + 0.95, col)
    if rng.random() < 0.7:
        c = (p[0] + t[0] * 0.0, p[1] + t[1] * 0.0)
        b.column(c, 0.05, 0.05, h + 0.28, h + 2.0, METAL_DARK, n=4)
        b.column(c, 1.0, 0.1, h + 1.95, h + 2.4, rng.choice(CHAIR), n=8)
    return True


def green_patch(b, pl, h, rng):
    a, bb = rng.uniform(1.0, 1.6), rng.uniform(0.8, 1.2)
    p = pl.place(a, bb)
    if p is None:
        return
    t, n = pl.t, pl.n
    b.box(p, t, n, -a, a, -bb, bb, h + 0.1, h + 0.3, rng.choice(LEAF))
    for _ in range(3):
        c = (p[0] + t[0] * rng.uniform(-a * 0.6, a * 0.6) + n[0] * rng.uniform(-bb * 0.6, bb * 0.6),
             p[1] + t[1] * rng.uniform(-a * 0.6, a * 0.6) + n[1] * rng.uniform(-bb * 0.6, bb * 0.6))
        r = rng.uniform(0.25, 0.4)
        b.box(c, t, n, -r, r, -r, r, h + 0.3, h + 0.3 + rng.uniform(0.25, 0.5), rng.choice(LEAF))


def hvac_cluster(b, pl, h, rng, n_units=3):
    """Two to four chunky HVAC boxes in a row with a low duct joining them."""
    k = rng.randint(2, n_units + 1)
    w = rng.uniform(0.8, 1.1)
    p = pl.place(w * k + 0.3, 1.0, tries=40)
    if p is None:
        return
    t, n = pl.t, pl.n
    hh = rng.uniform(1.0, 1.5)
    for i in range(k):
        c = (p[0] + t[0] * (i * 2 - (k - 1)) * w, p[1] + t[1] * (i * 2 - (k - 1)) * w)
        b.box(c, t, n, -w * 0.85, w * 0.85, -0.75, 0.75, h + 0.1, h + 0.1 + hh, AC_BODY)
        b.box(c, t, n, -w * 0.55, w * 0.55, -0.5, 0.5, h + 0.1 + hh, h + 0.18 + hh, AC_DARK)
    b.box(p, t, n, -w * k, w * k, -0.12, 0.12, h + 0.1, h + 0.3, METAL_DARK)


def water_tank(b, pl, h, rng):
    """Wooden roof tank on a steel frame (typical Montreal)."""
    p = pl.place(1.3, 1.3, tries=40)
    if p is None:
        return
    t, n = pl.t, pl.n
    for dx in (-0.75, 0.75):
        for dy in (-0.75, 0.75):
            c = (p[0] + t[0] * dx + n[0] * dy, p[1] + t[1] * dx + n[1] * dy)
            b.box(c, t, n, -0.08, 0.08, -0.08, 0.08, h + 0.1, h + 1.5, hex_color("#4a4f5a"))
    b.column(p, 1.1, 1.1, h + 1.5, h + 3.1, hex_color("#9b6a45"), n=10, bottom=True)
    b.column(p, 1.2, 0.1, h + 3.1, h + 3.7, hex_color("#6a4a35"), n=10)


def chimney(b, pl, h, rng, party=True):
    """Brick stack (sometimes a pair), metal flue, or none; sits near a side (party) wall when possible."""
    r = rng.random()
    if r < 0.22:
        return
    ctx = pl.ctx
    near = None
    if party:
        # near the middle of the lot along a side wall (not on the front/back strip)
        c = ctx.poly.centroid
        near = (c.x, c.y, max(2.0, min(ctx.poly.bounds[2] - ctx.poly.bounds[0], ctx.poly.bounds[3] - ctx.poly.bounds[1])))
    t, n = pl.t, pl.n
    if r < 0.62:  # brick stack
        p = pl.place(0.55, 0.55, near=near, tries=40) or pl.place(0.55, 0.55)
        if p is None:
            return
        col = rng.choice(BRICK_CH)
        hh = rng.uniform(1.4, 2.4)
        w = rng.uniform(0.4, 0.55)
        b.box(p, t, n, -w, w, -w, w, h + 0.1, h + hh, col)
        b.box(p, t, n, -w - 0.12, w + 0.12, -w - 0.12, w + 0.12, h + hh, h + hh + 0.2, hex_color("#6a5a55"))
        if rng.random() < 0.35:
            q = (p[0] + t[0] * (2 * w + 0.5), p[1] + t[1] * (2 * w + 0.5))
            if pl.region.contains(pl.rect(q[0], q[1], 0.55, 0.55)):
                b.box(q, t, n, -w, w, -w, w, h + 0.1, h + hh * 0.85, col)
                b.box(q, t, n, -w - 0.12, w + 0.12, -w - 0.12, w + 0.12, h + hh * 0.85, h + hh * 0.85 + 0.2, hex_color("#6a5a55"))
    else:  # metal flue with a cap
        p = pl.place(0.4, 0.4, near=near, tries=40) or pl.place(0.4, 0.4)
        if p is None:
            return
        hh = rng.uniform(1.4, 2.2)
        col = rng.choice((hex_color("#8a8a90"), hex_color("#a9abb0"), hex_color("#5f6168")))
        b.column(p, 0.2, 0.2, h + 0.1, h + hh, col, n=6)
        b.column(p, 0.38, 0.05, h + hh, h + hh + 0.4, col, n=6)


def bulkhead(b, pl, h, rng, wall):
    """Stair-head / roof-access box in the wall colour with a dark door and a slab lid."""
    a, bb = rng.uniform(0.9, 1.2), rng.uniform(0.9, 1.1)
    p = pl.place(a + 0.1, bb + 0.1, tries=40)
    if p is None:
        return
    t, n = pl.t, pl.n
    hh = rng.uniform(1.9, 2.3)
    b.box(p, t, n, -a, a, -bb, bb, h + 0.1, h + hh, shade(wall, 0.88))
    b.box(p, t, n, -a - 0.12, a + 0.12, -bb - 0.12, bb + 0.12, h + hh, h + hh + 0.15, hex_color("#6a5a55"))
    b.box(p, t, n, -0.35, 0.35, bb, bb + 0.05, h + 0.1, h + 1.6, hex_color("#5a4a45"))


def patches(b, pl, h, rng, roof, k):
    """Subtle tonal rectangles on the membrane (repairs / new layers)."""
    for _ in range(k):
        a, bb = rng.uniform(0.9, 2.0), rng.uniform(0.7, 1.4)
        if pl.region.is_empty:
            return
        for _ in range(8):
            x, y = rng.uniform(pl.minx, pl.maxx), rng.uniform(pl.miny, pl.maxy)
            if pl.region.contains(pl.rect(x, y, a, bb)):
                tone = shade(roof, rng.choice((0.86, 0.9, 1.1, 1.14)))
                b.box((x, y), pl.t, pl.n, -a, a, -bb, bb, h + 0.12, h + 0.2, tone)
                break


# ---- entry points -----------------------------------------------------------------------------------
def roof_variety(b, ctx, kind, taken=()):
    """Add membrane patches and props to the flat roof of `ctx` (kind: 'res' | 'com' | 'ind').

    `taken`: extra shapely footprints already on the roof (e.g. the roof cat)."""
    if not hasattr(ctx, "taken"):
        ctx.taken = []
    ctx.taken.extend(taken)
    poly, h = ctx.poly, ctx.h
    if poly.area < 25:
        return
    rng = _rng("props", poly)
    big = poly.area > 140
    pl = Placer(ctx, rng)
    if pl.region.is_empty:
        return
    if poly.area < 450:
        patches(b, pl, h, rng, ctx.st.roof, rng.choice((0, 1, 1, 2)) if kind != "ind" else 1)

    if kind == "res":
        if rng.random() < 0.5:
            bulkhead(b, pl, h, rng, ctx.st.wall)
        chimney(b, pl, h, rng)
        if rng.random() < 0.05 and poly.area > 70 and terrace(b, pl, h, rng):
            pass
        else:
            menu = [ac_unit, hatch, vents, vents, skylight, skylight, dish, green_patch]
            for fn in rng.sample(menu, rng.choice((2, 3, 3, 4) if big else (1, 2, 2, 3))):
                fn(b, pl, h, rng)
            if rng.random() < 0.06:
                green_patch(b, pl, h, rng)
    elif kind == "com":
        if rng.random() < 0.55:
            chimney(b, pl, h, rng, party=False)
        if rng.random() < 0.06 and poly.area > 90 and terrace(b, pl, h, rng):
            pass
        else:
            hvac_cluster(b, pl, h, rng)
            for fn in rng.sample([ac_unit, hatch, vents, skylight, dish, green_patch], rng.choice((1, 2, 3))):
                fn(b, pl, h, rng)
        if poly.area > 150 and ctx.floors >= 2 and rng.random() < 0.12:
            water_tank(b, pl, h, rng)
    else:  # industrial: light touch
        hvac_cluster(b, pl, h, rng, n_units=4)
        for fn in rng.sample([vents, skylight, hatch, ac_unit], rng.choice((1, 2))):
            fn(b, pl, h, rng)
        if poly.area > 250 and rng.random() < 0.2:
            water_tank(b, pl, h, rng)
