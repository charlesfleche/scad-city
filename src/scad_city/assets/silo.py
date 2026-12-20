"""Concrete silos (OSM building=silo), e.g. the climbing silos of the former Redpath sugar refinery.

A cylinder fitted to the footprint (radius from its area, centre from its centroid), weathered light
concrete with darker pour bands and vertical streaks (flat colours per part), a top cap ring and a head
house, plus vertical routes of small coloured climbing holds on the outside.
"""

from __future__ import annotations

import math

from .. import palette
from ..palette import hex_color, shade
from .base import Part
from .building import BuildingBase, Builder, footprint_polygon

VARIANTS = ["weathered_concrete_routes", "clean_concrete_routes", "painted_band"]


class Silo(BuildingBase):
    name = "silo"
    layer = "industrial"
    height_range = (34.0, 42.0)
    palette = [palette.CONCRETE_LIGHT]
    guide_color = "#b5b2aa"
    min_area = 6.0
    sample_scale = 0.35
    variant_count = len(VARIANTS)
    variant_names = list(VARIANTS)

    def __init__(self):
        super().__init__()
        for p in self.params:
            if p.name == "height":
                p.default = 38.0

    def build(self, params, variant, rng):
        try:
            poly = footprint_polygon(params)
            return self.cylinder(poly, float(params.get("height") or 38.0), variant, rng)
        except Exception:
            return self.build_plain(footprint_polygon(params), max(5.0, float(params.get("height") or 38.0)), variant)

    # ------------------------------------------------------------------
    @staticmethod
    def tube(b, c, r, z0, z1, color, n, a0=0.0, a1=2 * math.pi, segs=None):
        """Outward-facing side surface of a cylinder (angles a0..a1)."""
        segs = segs or n
        raw = b._r(color)
        for i in range(segs):
            t0 = a0 + (a1 - a0) * i / segs
            t1 = a0 + (a1 - a0) * (i + 1) / segs
            p0 = (c[0] + r * math.cos(t0), c[1] + r * math.sin(t0))
            p1 = (c[0] + r * math.cos(t1), c[1] + r * math.sin(t1))
            raw.poly([(p0[0], p0[1], z0), (p1[0], p1[1], z0), (p1[0], p1[1], z1), (p0[0], p0[1], z1)])

    def cylinder(self, poly, h, variant, rng):
        b = Builder()
        c = (poly.centroid.x, poly.centroid.y)
        r = math.sqrt(poly.area / math.pi)
        n = 20 if r > 2.5 else 14
        weathered = variant == 0
        base = hex_color(palette.CONCRETE_LIGHT)
        dark = hex_color(palette.CONCRETE_DARK)
        # plinth
        b.column(c, r + 0.3, r + 0.3, 0.0, 1.0, shade(dark, 0.9), n=n)
        # pour bands (lifts), alternating tones; thin darker joints
        lift = 2.4
        nb = max(2, round(h / lift))
        bh = h / nb
        for i in range(nb):
            z0, z1 = i * bh, (i + 1) * bh
            k = 1.0 + (rng.uniform(-0.07, 0.04) if weathered else rng.uniform(-0.025, 0.025))
            if weathered and z0 < 3:
                k *= 0.86
            col = shade(base, k) if i % 2 == 0 else shade(base, k * 0.955)
            if variant == 2 and z1 > h - 4.5:
                col = hex_color("#d8672a") if z1 > h - 2.2 else hex_color("#f4efe0")
            self.tube(b, c, r, z0 if i else 1.0, z1 - 0.06, col, n)
            self.tube(b, c, r + 0.012, z1 - 0.06, z1 + (0.0 if i < nb - 1 else -0.02), shade(dark, 0.95), n)
        # streaks (stains), more on the weathered one
        for _ in range(26 if weathered else 6):
            a = rng.uniform(0, 2 * math.pi)
            w = rng.uniform(0.05, 0.14)
            zt = rng.uniform(h * 0.3, h - 0.5)
            zb = max(1.0, zt - rng.uniform(5, 16))
            self.tube(b, c, r + 0.02, zb, zt, shade(base, rng.uniform(0.72, 0.82)), n, a, a + w, segs=1)
        # top cap ring, parapet and head house
        self.tube(b, c, r + 0.2, h - 0.2, h + 0.7, shade(base, 0.88), n)
        raw = b._r(shade(base, 0.9))
        top = [(c[0] + (r + 0.2) * math.cos(2 * math.pi * i / n), c[1] + (r + 0.2) * math.sin(2 * math.pi * i / n), h + 0.7)
               for i in range(n)]
        raw.poly(top)  # roof disc (CCW from above: normal up)
        b.column(c, r + 0.25, r + 0.25, h - 0.3, h - 0.2, shade(dark, 0.8), n=n)
        b.box(c, (1, 0), (0, 1), -r * 0.4, r * 0.4, -r * 0.35, r * 0.35, h + 0.7, h + 3.2, shade(base, 0.82))
        b.box(c, (1, 0), (0, 1), -r * 0.44, r * 0.44, -r * 0.39, r * 0.39, h + 3.2, h + 3.5, shade(dark, 0.8))
        # climbing routes: columns of coloured holds on a sector of the wall facing one direction
        face = -math.pi / 2 + rng.uniform(-0.9, 0.9)  # mostly the south side (towards the street / viewer)
        nr = 5 if r > 3.2 else 4
        span = 1.5 if r > 3.2 else 1.3  # angular sector (rad)
        ztop = min(h - 5.0, 27.0)
        cols = [hex_color(x) for x in palette.HOLDS]
        for k in range(nr):
            a = face + (k - (nr - 1) / 2) * span / max(1, nr - 1)
            col = cols[(k * 3 + int(abs(c[0]) * 7)) % len(cols)]
            tape = shade(col, 0.9)
            ca, sa = math.cos(a), math.sin(a)
            t = (-sa, ca)
            nrm = (ca, sa)
            step = 1.0
            zl = 1.6
            while zl < ztop:  # dashed route line (tape) along the holds
                self.tube(b, c, r + 0.015, zl, min(ztop, zl + 1.5), tape, n, a - 0.035, a + 0.035, segs=1)
                zl += 2.4
            z = 1.6 + rng.uniform(0, 0.4)
            while z < ztop:
                off = rng.uniform(-0.2, 0.2)
                q = (c[0] + (r + 0.0) * ca + t[0] * off, c[1] + (r + 0.0) * sa + t[1] * off)
                b.box(q, t, nrm, -0.2, 0.2, 0.0, rng.uniform(0.2, 0.32), z, z + rng.uniform(0.2, 0.3), col)
                z += step * rng.uniform(0.85, 1.15)
            # route tape: thin vertical strip at the base to mark the start
            self.tube(b, c, r + 0.03, 0.6, 1.5, tape, n, a - 0.04, a + 0.04, segs=1)
        return b.parts()


if __name__ == "__main__":
    from .base import script_main
    script_main(Silo())
