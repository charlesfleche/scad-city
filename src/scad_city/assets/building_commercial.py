"""Commercial buildings: tall glazed shopfront with striped awnings under 1-3 floors of windows.

Front facade = longest side of the oriented bounding rectangle (storefronts are wide).
Variants (same footprint/height): different wall/awning palette, sign band, upper window rhythm.
"""

from __future__ import annotations

from .. import palette
from ..palette import hex_color, shade
from .base import Param, Part
from .building import BuildingBase, Style, bay_centers, brackets, brick_patches, door, edge_point, window


class CommercialBuilding(BuildingBase):
    name = "building_commercial"
    layer = "commercial"
    height_range = (6.0, 14.0)
    palette = ["#f2a7a0", "#9fd0e8", "#f5d68a", "#b7e0a8", "#d9b3e6"]
    guide_color = "#e8b04a"
    sample_scale = 1.4
    front_prefers = "long"
    variant_count = 4
    variant_names = ["brick_shopfront_striped_awnings", "cream_cornice_shopfront", "pastel_modern_storefront",
                     "metal_clad_gym"]

    def extra_params(self):
        return [Param("style", str, "auto", "auto = by variant / OSM tags (climbing gym), or force a look",
                      choices=["auto", "storefront", "metal_clad_gym"], from_osm=True)]

    def osm_params(self, tags):
        out = super().osm_params(tags)
        text = " ".join([tags.get("name", ""), tags.get("sport", ""), tags.get("leisure", "")]).lower()
        if "climbing" in text or "allez up" in text:
            out["style"] = "metal_clad_gym"
        return out

    def randomize(self, osm_params, rng):
        out = super().randomize(osm_params, rng)
        if "style" not in osm_params:
            out["style"] = "auto"
        return out

    def gym(self, variant):
        sty = getattr(self, "style_now", "auto")
        return sty == "metal_clad_gym" or (sty == "auto" and variant == 3)

    def build(self, params, variant, rng):
        self.style_now = params.get("style", "auto")
        return super().build(params, variant, rng)

    def style(self, poly, variant, rng):
        c = hex_color
        base = int(poly.area * 10) % 5
        pool = [palette.BRICK[base % 6], palette.CREAM[base % 4], palette.PASTEL[(base + variant) % 6]]
        gym = self.gym(variant)
        wall = c(pool[variant % 3]) if not gym else c("#9aa6b0")
        wall = shade(wall, rng.uniform(0.96, 1.04))
        aw = [c(palette.AWNINGS[(base + variant + i) % 5]) for i in range(2)]
        return Style(wall=wall, trim=c(palette.TRIM_LIGHT), cornice=shade(wall, 0.72) if variant else c(palette.TRIM_LIGHT),
                     frame=c(palette.TRIM_LIGHT), parapet=shade(wall, 0.95),
                     plinth=c("#7d7a80"), roof=c((palette.ROOFS_BIG if poly.area > 1200 else palette.ROOFS_BIG + palette.ROOFS_COOL[:2] + palette.ROOFS_WARM[:2])[(base + variant * 2) % (3 if poly.area > 1200 else 7)]), glass=c(palette.GLASS[variant % 3]) if not gym else c("#2c3e55"),
                     glass_alt=c(palette.GLASS_WARM), door=c(palette.DOORS[(base + variant) % 5]),
                     gym=gym, awning=aw, sign=shade(c(palette.IRON), 1.1) if variant != 1 else c("#6b4a35"))

    def floor_count(self, h):
        return max(1, round((h - 3.8) / 3.2) + 1) if h > 6.5 else 1

    def ground_height(self, ctx):
        return min(ctx.h * 0.6, 4.0) if ctx.floors > 1 else ctx.h

    def body(self, ctx, parts, b):
        # storefront band slightly darker than the upper floors
        super().body(ctx, parts, b)

    def facade(self, ctx, parts, b):
        if ctx.st.gym:
            return self.gym_facade(ctx, parts, b)
        st, front, rng = ctx.st, ctx.front, ctx.rng
        gh = self.ground_height(ctx)
        upper = max(0, ctx.floors - 1)
        hf = (ctx.h - gh) / upper if upper else 0
        total_len = sum(e.L for e in ctx.edges if e.L >= 4)
        k = max(1.0, total_len * max(1, upper) / 90.0)  # window budget: stretch pitch on huge walls
        # upper floors: framed windows on every edge >= 4 m (front gets sills)
        for e in ctx.edges:
            if upper == 0 or e.L < 4:
                continue
            wh = min(1.9, hf * 0.58)
            dress = e.idx == front.idx or e is ctx.side  # front and corner side get sills + lintels
            centers = bay_centers(e.L, (2.6 if dress else 3.4) * k, 1.9, margin=1.0,
                                  max_n=60)
            for fl in range(upper):
                z0 = gh + fl * hf + (hf - wh) / 2
                for s in centers:
                    window(b, e, s, z0, 1.2, wh, st, sill=dress, mullion=True, rng=rng, lintel=dress)
        # ground floor: shopfront on the front edge, small windows elsewhere
        self.shopfront(ctx, b, gh)
        if ctx.side is not None:  # corner shop: glazing wraps round onto the second street
            self.shopfront(ctx, b, gh, ctx.side, door_on=ctx.side.L > 9)
        for e in ctx.edges:
            if e.idx == front.idx or e is ctx.side or e.L < 5:
                continue
            for s in bay_centers(e.L, 3.6 * k, 1.9, margin=1.2, max_n=40):
                window(b, e, s, 1.1, 1.3, min(1.8, gh * 0.45), st, sill=False, mullion=False, rng=rng)

    def gym_facade(self, ctx, parts, b):
        """Corrugated metal cladding (vertical stripes of slightly different greys/blues), big glazing,
        an entrance canopy and a sign band, a few coloured climbing holds on a wall panel."""
        st, rng = ctx.st, ctx.rng
        tones = [st.wall, shade(st.wall, 0.93), shade(st.wall, 1.06), shade(st.wall, 0.86)]
        h = ctx.h
        budget = 900
        total = sum(e.L for e in ctx.edges)
        pitch = max(0.75, total * 2 / budget * 1.0)
        for e in ctx.edges:
            if e.L < 0.5:
                continue
            o = edge_point(e, 0)
            n = max(1, int(e.L / pitch))
            w = e.L / n
            for i in range(n):
                b.quad(o, e.t, e.n, i * w, (i + 1) * w, 0.015, 0.8, h - 0.6, tones[(i * 7 + (i // 3)) % 4])
            # horizontal ribs
            for z in (h * 0.5,) if e.L > 2 else ():
                b.box(o, e.t, e.n, 0, e.L, -0.02, 0.05, z, z + 0.12, shade(st.wall, 0.8))
            # big windows
            if e.L > 7:
                k = max(1, int((e.L - 3) / (7.0 if e.idx == ctx.front.idx else 11.0)))
                for j in range(k):
                    s = 2.0 + (e.L - 4.0) * (j + 0.5) / k
                    window(b, e, s, 1.3, 3.2, min(3.0, h * 0.35), st, border=0.25, sill=False, mullion=True, rng=None)
                    if h > 6.5:
                        window(b, e, s, h * 0.62, 3.2, min(1.6, h * 0.2), st, border=0.2, sill=False, mullion=True)
        e = ctx.front
        o = edge_point(e, e.L / 2)
        b.box(o, e.t, e.n, -2.2, 2.2, -0.1, 2.3, 3.4, 3.65, hex_color("#e63946"))  # entrance canopy
        for sgn in (-1, 1):
            b.box(o, e.t, e.n, sgn * 2.0 - 0.08, sgn * 2.0 + 0.08, 2.1, 2.26, 0.0, 3.4, hex_color("#46464f"))
        door(b, e, e.L / 2, 1.8, 2.6, st, z0=0.0, color=hex_color("#2c3e55"))
        b.box(o, e.t, e.n, -min(5.0, e.L / 2 - 0.5), min(5.0, e.L / 2 - 0.5), -0.05, 0.35, h - 1.6, h - 0.5, hex_color("#2b2f3a"))
        cols = [hex_color(c) for c in palette.HOLDS]
        for i in range(34):  # holds on the front wall
            s = e.L / 2 + rng.uniform(-6, 6) if e.L > 14 else rng.uniform(1, e.L - 1)
            z = rng.uniform(4.0, h - 2.0)
            b.box(edge_point(e, s), e.t, e.n, -0.12, 0.12, 0.0, 0.2, z, z + 0.2, cols[i % len(cols)])

    def shopfront(self, ctx, b, gh, e=None, door_on=True):
        """Glazed shop ground floor along `e` (default the front); `door_on=False` = glazing only."""
        st, rng = ctx.st, ctx.rng
        e = e or ctx.front
        L = e.L
        n_pane = max(1, min(24, int((L - 1.0) / 3.2)))
        pane = (L - 1.0) / n_pane
        door_i = (n_pane - 1 if ctx.variant % 2 == 0 else 0) if door_on else -1
        if e is ctx.side:  # the side door (if any) sits at the end away from the corner shop's front
            door_i = n_pane - 1 if door_i >= 0 else -1
        wh = min(2.5, gh * 0.62)
        for i in range(n_pane):
            s = 0.5 + pane * (i + 0.5)
            if i == door_i and n_pane > 1:
                door(b, e, s, 1.3, 2.4, st, z0=0.6, color=st.door)
            else:
                window(b, e, s, 0.95, pane - 0.9, wh, st, border=0.25, sill=False, mullion=pane > 2.2, rng=rng)
            # striped awning above each pane
            col = st.awning[i % 2]
            o = edge_point(e, s)
            z = 0.95 + wh + 0.55
            b.prism(o, e.n, e.t, [(0, z + 0.55), (1.5, z + 0.05), (1.5, z - 0.1), (0, z + 0.4)],
                    -pane / 2, pane / 2, col)
        # sign band under the cornice line of the ground floor
        o = edge_point(e, L / 2)
        b.box(o, e.t, e.n, -L / 2 + 0.2, L / 2 - 0.2, -0.05, 0.25, gh - 0.1, gh + 0.55, st.sign)

    def roof(self, ctx, parts, b):
        self.flat_roof(ctx, parts, cornice=0.6, parapet=0.9)
        if not ctx.st.gym and ctx.front.L > 5:
            brackets(b, ctx.front, ctx.st, ctx.h, color=ctx.st.cornice)
            if ctx.side is not None:
                brackets(b, ctx.side, ctx.st, ctx.h, color=ctx.st.cornice)
        self.roof_units(ctx, b, pitch=12.0, max_n=60)
        if 60 < ctx.poly.area < 220 and ctx.variant != 1:
            p = ctx.poly.representative_point()
            b.box((p.x, p.y), (1, 0), (0, 1), -1.2, 1.2, -1.0, 1.0, ctx.h + 0.1, ctx.h + 1.5,
                  hex_color("#8a8a90"))


if __name__ == "__main__":
    from .base import script_main
    script_main(CommercialBuilding())
