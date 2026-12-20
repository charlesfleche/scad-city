"""Residential buildings: Montreal plexes (brick, flat roof, bracketed cornice, wrought-iron stairs).

Front facade = see `building.pick_front` (short side of an elongated footprint). The front gets
one door per dwelling: a ground-floor door with a little stoop and a second-floor door reached by
an exterior iron staircase (straight along the facade, spiral, or perpendicular to it), balconies
with railings on the upper floors, bracketed cornice, window sills + lintels, patchy brick.
Variants (same footprint/height) are named in `variant_names`.
"""

from __future__ import annotations

import math

from .. import palette
from ..palette import hex_color, shade
from ..mesh import Model
from ..util import make_rng
from .base import Part
from .building import (V, BuildingBase, Style, bay_centers, brackets, brick_patches, door, edge_point,
                       iron_flight, iron_rail, iron_spiral, window)
from .creatures import CATS, PEOPLE, build_cat, build_person
from .life_util import heading

# per-variant look: wall palette, trim, rails, stair kinds (list: one stair per entry, "L"/"R" side)
VARIANTS = [
    dict(name="red_brick_spiral_stairs", wall="BRICK", iron="IRON_BLACK", stairs=["spiral"], balc="third"),
    dict(name="brown_brick_straight_stairs", wall="BRICK_BROWN", iron="IRON_GREEN", stairs=["straight"], balc="third"),
    dict(name="cream_brick_balconies", wall="CREAM", iron="IRON_BLACK", stairs=["perp"], balc="wide"),
    dict(name="pastel_siding_porch", wall="PASTEL", iron="WHITE", stairs=[], balc="third", porch=True),
    dict(name="dark_brick_double_spiral_stairs", wall="BRICK_DARK", iron="IRON_GREEN", stairs=["spiral", "spiral"], balc="third"),
    dict(name="yellow_brick_perpendicular_stairs", wall="BRICK_YELLOW", iron="IRON_BLACK", stairs=["perp"], balc="third"),
]


# ---- elevated life ---------------------------------------------------------------------------------
# People and cats on balconies, stair landings, front steps and roofs are baked INTO the building mesh, placed
# on "perches" that the facade code itself records (`ctx.perches`) while it models the balcony / landing / stoop
# (same variables, so geometry and perches cannot disagree), and chosen with an rng keyed by the footprint only.
# Being part of the variant's mesh, they follow variant switches and never float. Probabilities are per building.
P_BALCONY_PERSON, P_BALCONY_CAT = 0.06, 0.06
P_LANDING_PERSON, P_LANDING_CAT = 0.04, 0.04
P_STEP_PERSON, P_STEP_CAT = 0.03, 0.04
P_ROOF_CAT = 0.07
BALCONY_PEOPLE = ("sitting_blue", "sitting_orange", "walker_teal_coat", "walker_mustard", "elder_with_cane")
STAND_PEOPLE = ("walker_red_coat", "walker_teal_coat", "walker_mustard", "walker_grey_parka", "elder_with_cane",
                "kid_yellow", "kid_blue")
RAIL_CATS = ("tabby_sitting", "black_sitting", "white_sitting")
RAIL_TOP = 0.95 + 0.05  # iron_rail: posts 0.95 high + a 0.1 thick top bar


def add_life(b, parts, x, y, z, angle):
    """Merge life `parts` (feet on z = 0, front +Y) into the builder `b`, rotated by `angle` deg about Z."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    for part in parts:
        raw = b._r(part.color)
        o = len(raw.v)
        raw.v += [V(x + p[0] * c - p[1] * s, y + p[0] * s + p[1] * c, z + p[2]) for p in part.shape.v]
        raw.t += [(o + i, o + j, o + k) for i, j, k in part.shape.t]


def add_person(b, variant, x, y, z, angle):
    add_life(b, build_person(variant), x, y, z, angle)
    if PEOPLE[variant][0] == "sitting":  # a little wooden stool under the seat
        m = Model()
        m.box((0.55, 0.38, 0.22), -0.2, 0.2, -0.22, 0.12, 0.0, 0.43)
        add_life(b, m.parts(), x, y, z, angle)


class ResidentialBuilding(BuildingBase):
    name = "building_residential"
    layer = "residential"
    height_range = (7.0, 11.5)
    palette = palette.BRICK + palette.CREAM[:2]
    guide_color = "#d98a6a"
    sample_scale = 1.0
    variant_count = len(VARIANTS)
    variant_names = [v["name"] for v in VARIANTS]

    def style(self, poly, variant, rng):
        c = hex_color
        cfg = VARIANTS[variant % len(VARIANTS)]
        pool = getattr(palette, cfg["wall"], palette.PASTEL)
        base = int(poly.area * 10) % len(pool)
        wall = c(pool[(base + rng.randint(0, 2)) % len(pool)])
        siding = cfg["wall"] == "PASTEL"
        if siding:
            trim = (1.0, 0.98, 0.93)
            cornice = trim
        else:
            trim = c(palette.TRIM_LIGHT) if cfg["wall"] != "BRICK_YELLOW" else c(palette.TRIM_STONE)
            cornice = trim if cfg["wall"] in ("BRICK", "CREAM") else shade(trim, 0.95)
        wall = shade(wall, rng.uniform(0.96, 1.04))
        iron = (0.97, 0.97, 0.95) if cfg["iron"] == "WHITE" else c(getattr(palette, cfg["iron"]))
        roofs = palette.ROOFS_TAR
        return Style(wall=wall, trim=trim, cornice=cornice, frame=trim, parapet=shade(wall, 0.92),
                     plinth=c("#8f8579"), roof=c(roofs[(base * 3 + variant * 4 + rng.randint(0, 2)) % len(roofs)]),
                     glass=c(palette.GLASS[variant % 3]), glass_alt=c(palette.GLASS_WARM),
                     door=c(palette.DOORS[rng.randint(0, 4)]), stair=iron, conc=c("#c4bcae"),
                     siding=siding, cfg=cfg)

    def floor_count(self, h):
        return max(1, min(4, round(h / 3.3)))

    def pick_floors(self, h):
        return max(1, min(4, self.levels)) if self.levels else self.floor_count(h)

    # ------------------------------------------------------------------ facade
    def facade(self, ctx, parts, b):
        st, front, hf, rng = ctx.st, ctx.front, ctx.hf, ctx.rng
        fn = front.n
        ctx.perches = []
        plan = self.front_plan(ctx)
        ctx.plan = plan
        for e in ctx.edges:
            if e.L < 4:
                continue
            is_side = ctx.side is not None and e.idx == ctx.side.idx
            self.edge_windows(ctx, b, e, full=e.idx == front.idx, plan=plan, side=is_side)
            if e.L > 3:  # brick variation on every wall
                brick_patches(b, e, st, rng, int(e.L * (0.9 if e.idx == front.idx or e is ctx.side else 0.4)), 0.9,
                              ctx.h - 1.0, st.wall)
        if st.siding:
            self.siding_lines(ctx, b, front)
        o = edge_point(front, front.L / 2)
        for fl in range(1, ctx.floors):  # string courses
            b.box(o, front.t, fn, -front.L / 2, front.L / 2, -0.05, 0.12, fl * hf - 0.15, fl * hf + 0.15, st.cornice)
        # bracketed cornice on the front (and the back)
        for e in ctx.edges:
            if e.idx == front.idx or (e.L > 4.5 and e.n[0] * fn[0] + e.n[1] * fn[1] < -0.9):
                brackets(b, e, st, ctx.h - 0.0, color=st.cornice)
        side = ctx.side
        if side is not None:  # corner lot: string courses + bracketed cornice on the secondary street side
            so = edge_point(side, side.L / 2)
            for fl in range(1, ctx.floors):
                b.box(so, side.t, side.n, -side.L / 2, side.L / 2, -0.05, 0.12, fl * hf - 0.15, fl * hf + 0.15, st.cornice)
            brackets(b, side, st, ctx.h, color=st.cornice)
        if front.L < 4.5:
            return
        for kind, sd in zip(plan["stairs"], plan["stair_sides"]):
            self.stair(ctx, b, kind, sd)
        self.ground_door(ctx, b, plan)
        self.balconies(ctx, b, plan)
        if st.cfg.get("porch"):
            self.porch(ctx, b, plan)
        self.life(ctx, b)

    def front_plan(self, ctx):
        """Where the doors / stairs go along the front edge."""
        e, cfg = ctx.front, ctx.st.cfg
        L = e.L
        stairs = list(cfg["stairs"])
        if ctx.floors < 2:
            stairs = []
        if L < 9 and "straight" in stairs:
            stairs = ["perp" if s == "straight" else s for s in stairs]
        if L < 5.5 and len(stairs) > 1:
            stairs = stairs[:1]
        if L < 6.5 and "spiral" in stairs and len(stairs) > 1:
            stairs = stairs[:1]
        flip = int(ctx.poly.area * 7) % 2 == 1
        sides = ["R" if flip else "L"]
        if len(stairs) == 2:
            sides = ["L", "R"]
        sides = sides[:len(stairs)]
        # second-floor door positions
        doors2 = []
        for kind, sd in zip(stairs, sides):
            if kind == "spiral":
                off = 1.35
            elif kind == "straight":
                off = 0.85
            else:
                off = 1.0
            off = min(off, L / 2 - 0.9)
            doors2.append(off if sd == "L" else L - off)
        # ground door: opposite end of the first stair (or centre for a double stair)
        if len(stairs) == 2:
            s_g = L / 2
        elif stairs:
            s_g = L - 1.3 if sides[0] == "L" else 1.3
        else:
            s_g = L - 1.4 if not flip else 1.4
            doors2 = [1.4 if s_g > L / 2 else L - 1.4]
        return dict(stairs=stairs, stair_sides=sides, doors2=doors2, s_g=s_g)

    def edge_windows(self, ctx, b, e, full, plan, side=False):
        st, hf, rng = ctx.st, ctx.hf, ctx.rng
        wh = min(2.3, hf * 0.64)
        w = 1.6  # fewer, bigger windows (about 2 per floor on a plex front)
        dress = full or side  # frames with sills / lintels / mullions (front and corner side)
        centers = bay_centers(e.L, 3.3 if dress else 5.2, w + 0.5, margin=1.0, max_n=3 if e.L < 30 else 10)
        if not centers:
            return
        door_s = [plan["s_g"]] if full else []
        door2 = plan["doors2"] if full else []
        for fl in range(ctx.floors):
            z0 = fl * hf + (0.9 if fl == 0 else (hf - wh) / 2 + 0.1)
            for s in centers:
                if full and any(abs(s - d) < 1.6 for d in door_s) and fl == 0:
                    continue
                if full and any(abs(s - d) < 1.5 for d in door2) and fl >= 1:
                    continue
                window(b, e, s, z0 if fl else 1.0, w, wh if fl else min(wh, hf * 0.58), st, border=0.27,
                       sill=dress, mullion=dress, rng=rng, lintel=dress)

    def siding_lines(self, ctx, b, e):
        st = ctx.st
        o = edge_point(e, 0)
        line = shade(st.wall, 0.86)
        z = 0.95
        while z < ctx.h - 0.9:
            b.quad(o, e.t, e.n, 0.0, e.L, 0.015, z, z + 0.045, line)
            z += 0.32

    # ------------------------------------------------------------------ doors, stairs, balconies
    def ground_door(self, ctx, b, plan):
        st, e = ctx.st, ctx.front
        s = plan["s_g"]
        door(b, e, s, 1.2, 2.3, st, z0=0.7)
        o = edge_point(e, s)
        for i in range(3):  # stoop: three chunky steps
            b.box(o, e.t, e.n, -1.0, 1.0, 0.0, 0.34 * (3 - i) + 0.35, 0.0, 0.23 * (i + 1), st.conc)
        ctx.perches.append(("step", s, 0.55, 0.46))  # second step: top z 0.46, 0.7 m deep
        z = 3.0
        b.box(o, e.t, e.n, -1.0, 1.0, -0.05, 0.9, 2.95, 3.05, st.cornice)  # little hood
        for sgn in (-1, 1):
            b.bar((o[0] + e.t[0] * sgn * 0.95 + e.n[0] * 0.8, o[1] + e.t[1] * sgn * 0.95 + e.n[1] * 0.8, 0.0),
                  (o[0] + e.t[0] * sgn * 0.95 + e.n[0] * 0.8, o[1] + e.t[1] * sgn * 0.95 + e.n[1] * 0.8, 2.95), 0.07,
                  st.stair)
        del z

    def stair(self, ctx, b, kind, side):
        st, e, hf = ctx.st, ctx.front, ctx.hf
        hs = hf
        plan = ctx.plan
        i = plan["stair_sides"].index(side)
        s_d = plan["doors2"][i]
        sgn = 1 if side == "L" else -1  # +1: door near s=0, the flight climbs toward the corner (-t)
        o0 = edge_point(e, 0)
        t, n = e.t, e.n
        iron = st.stair
        door(b, e, s_d, 1.1, 2.2, st, z0=hs, color=st.door)
        steps = max(8, round(hs / 0.235))
        rise = hs / steps
        if kind == "spiral":
            R = 1.15
            w_c = R + 0.05
            self.landing(ctx, b, s_d - R, s_d + R, 0.0, w_c, hs, iron)
            ctx.perches.append(("landing", s_d, 0.5, hs))
            a0, a1 = (0, 180) if side == "L" else (180, 0)
            iron_spiral(b, (s_d, w_c), o0, t, n, R, steps, rise, 0.0, a0, a1, iron)
        elif kind == "straight":
            Ls = 3.95
            s_end = s_d + sgn * 0.75
            s_start = s_end + sgn * Ls
            of = (o0[0] + t[0] * s_start + n[0] * 0.2, o0[1] + t[1] * s_start + n[1] * 0.2)
            u = (-t[0] * sgn, -t[1] * sgn)
            iron_flight(b, of, u, n, steps, Ls / steps, rise, 0.0, 1.0, iron, rail_sides=(1.0, 0.0))
            self.landing(ctx, b, s_d - 0.75, s_d + 0.75, 0.0, 1.45, hs, iron)
            ctx.perches.append(("landing", s_d - sgn * 0.3, 0.55, hs))  # the flight arrives on the sgn side
        else:  # perpendicular straight flight, ascending toward the wall
            w, Ld, run = 1.1, 1.35, 0.27
            self.landing(ctx, b, s_d - 0.8, s_d + 0.8, 0.0, Ld, hs, iron)
            ctx.perches.append(("landing", s_d, 0.5, hs))
            of = (o0[0] + t[0] * (s_d - w / 2) + n[0] * (Ld + steps * run),
                  o0[1] + t[1] * (s_d - w / 2) + n[1] * (Ld + steps * run))
            iron_flight(b, of, (-n[0], -n[1]), t, steps, run, rise, 0.0, w, iron, rail_sides=(0.0, 1.0))

    def landing(self, ctx, b, s0, s1, r0, r1, z, iron):
        st, e = ctx.st, ctx.front
        o = edge_point(e, 0)
        b.box(o, e.t, e.n, s0, s1, r0, r1, z - 0.16, z, shade(iron, 1.2))
        # beam under the landing + posts at the corners
        b.box(o, e.t, e.n, s0, s1, r1 - 0.08, r1, z - 0.32, z - 0.16, iron)
        for s in (s0 + 0.05, s1 - 0.05):
            P = (o[0] + e.t[0] * s + e.n[0] * (r1 - 0.06), o[1] + e.t[1] * s + e.n[1] * (r1 - 0.06))
            b.box(P, e.t, e.n, -0.04, 0.04, -0.04, 0.04, 0.0, z - 0.16, iron)
        iron_rail(b, o, e.t, e.n, s0, s1, r0, r1, z, iron, sides=("front", "left", "right"))

    def balconies(self, ctx, b, plan):
        st, e, hf = ctx.st, ctx.front, ctx.hf
        cfg = st.cfg
        o = edge_point(e, 0)
        t, n = e.t, e.n
        s_d = plan["doors2"][0]
        for fl in range(2, ctx.floors):
            self.balcony(ctx, b, s_d, fl * hf, 1.9 if cfg["balc"] != "wide" else 2.8)
        if cfg["balc"] == "wide" and ctx.floors >= 2:
            # the second floor gets a full balcony as well (stairs land on it)
            self.balcony(ctx, b, s_d, hf, 2.8, door_on=False)
        del o, t, n

    def balcony(self, ctx, b, s, z, w, door_on=True):
        st, e = ctx.st, ctx.front
        w = min(w, e.L - 1.2)
        s = min(max(s, w / 2 + 0.3), e.L - w / 2 - 0.3)
        o = edge_point(e, 0)
        b.box(o, e.t, e.n, s - w / 2, s + w / 2, 0.0, 1.5, z - 0.3, z, st.trim)
        iron_rail(b, o, e.t, e.n, s - w / 2, s + w / 2, 0.0, 1.5, z, st.stair)
        ctx.perches.append(("balcony", s, w, z))
        if door_on:
            door(b, e, s, 1.1, 2.2, st, z0=z, color=st.door)
        else:
            b.box(o, e.t, e.n, s - w / 2, s + w / 2, 0.0, 1.5, z - 0.3, z - 0.1, shade(st.trim, 0.8))

    def porch(self, ctx, b, plan):
        st, e = ctx.st, ctx.front
        s = plan["s_g"]
        o = edge_point(e, s)
        t, n = e.t, e.n
        b.box(o, t, n, -1.5, 1.5, 0.0, 1.9, 2.95, 3.2, st.stair)  # porch roof
        for sgn in (-1, 1):
            b.box(o, t, n, sgn * 1.4 - 0.1, sgn * 1.4 + 0.1, 1.7, 1.9, 0.0, 2.95, st.trim)
        iron_rail(b, edge_point(e, 0), t, n, s - 1.4, s + 1.4, 0.0, 1.9, 0.7, st.stair, h=0.85, sides=("front",))

    # ------------------------------------------------------------------ life
    def life(self, ctx, b):
        """Put people / cats on the perches recorded by the facade (see the module-level notes)."""
        e = ctx.front
        rng = make_rng("life", round(ctx.poly.area, 2), ctx.floors)
        o = edge_point(e, 0)
        nang = heading(*e.n)
        log = self.life_log = getattr(self, "life_log", [])

        def at(s, r):
            return o[0] + e.t[0] * s + e.n[0] * r, o[1] + e.t[1] * s + e.n[1] * r

        for kind, s, a, z in ctx.perches:
            if kind == "balcony":
                if rng.random() < P_BALCONY_PERSON:
                    v = rng.choice(BALCONY_PEOPLE)
                    x, y = at(s + rng.uniform(-0.3, 0.3) * a / 2, 0.55 if PEOPLE[v][0] == "sitting" else 0.8)
                    add_person(b, v, x, y, z, nang + rng.uniform(-25, 25))
                    log.append(("person", kind))
                elif rng.random() < P_BALCONY_CAT / (1 - P_BALCONY_PERSON):
                    x, y = at(s + rng.uniform(-0.5, 0.5) * (a - 0.6), 1.5)  # on the front rail
                    add_life(b, build_cat(rng.choice(RAIL_CATS)), x, y, z + RAIL_TOP, nang + rng.uniform(-50, 50))
                    log.append(("cat", kind))
            elif kind == "landing":
                if rng.random() < P_LANDING_PERSON:
                    x, y = at(s, a)
                    add_person(b, rng.choice(STAND_PEOPLE), x, y, z, nang + rng.uniform(-30, 30))
                    log.append(("person", kind))
                elif rng.random() < P_LANDING_CAT / (1 - P_LANDING_PERSON):
                    x, y = at(s, a)
                    add_life(b, build_cat(rng.choice(list(CATS))), x, y, z, nang + rng.uniform(-60, 60))
                    log.append(("cat", kind))
            elif kind == "step":
                if rng.random() < P_STEP_PERSON:
                    x, y = at(s + rng.choice((-0.45, 0.45)), a)
                    add_person(b, rng.choice(STAND_PEOPLE), x, y, z, nang + rng.uniform(-30, 30))
                    log.append(("person", kind))
                elif rng.random() < P_STEP_CAT / (1 - P_STEP_PERSON):
                    x, y = at(s + rng.choice((-0.55, 0.55)), a)
                    add_life(b, build_cat(rng.choice(list(CATS))), x, y, z, nang + rng.uniform(-60, 60))
                    log.append(("cat", kind))

    def roof_cat(self, ctx, b):
        """A cat on the flat roof, a little inside the parapet, looking over it."""
        from shapely.geometry import Point
        poly, h = ctx.poly, ctx.h
        rng = make_rng("life-roof", round(poly.area, 2), ctx.floors)
        if poly.area < 30 or rng.random() > P_ROOF_CAT:
            return
        ring = poly.buffer(-0.95, join_style=2)
        if ring.is_empty or ring.geom_type != "Polygon":
            return
        keep = [poly.representative_point(), poly.centroid]
        e = ctx.front
        pedim = Point(*edge_point(e, e.L / 2))
        ext = ring.exterior
        for _ in range(12):
            q = ext.interpolate(rng.random() * ext.length)
            if any(q.distance(k) < 3.0 for k in keep) or q.distance(pedim) < e.L * 0.25 + 1.2:
                continue
            nearest = poly.exterior.interpolate(poly.exterior.project(q))
            dx, dy = nearest.x - q.x, nearest.y - q.y  # toward the parapet
            add_life(b, build_cat(rng.choice(list(CATS))), q.x, q.y, h + 0.12, heading(dx, dy) + rng.uniform(-50, 50))
            self.life_log = getattr(self, "life_log", [])
            self.life_log.append(("cat", "roof"))
            return

    # ------------------------------------------------------------------ roof
    def roof(self, ctx, parts, b):
        self.flat_roof(ctx, parts)
        self.roof_cat(ctx, b)
        st, h, rng = ctx.st, ctx.h, ctx.rng
        inner = ctx.poly.buffer(-1.8)
        if inner.is_empty:
            return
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
        # raised central parapet (pediment) on the front
        e = ctx.front
        if e.L > 5 and ctx.variant % 2 == 0:
            o = edge_point(e, e.L / 2)
            b.box(o, e.t, e.n, -e.L * 0.2, e.L * 0.2, -0.2, 0.5, h, h + 1.4, st.cornice)
            b.box(o, e.t, e.n, -e.L * 0.2 - 0.15, e.L * 0.2 + 0.15, -0.25, 0.55, h + 1.4, h + 1.65, st.trim)


if __name__ == "__main__":
    from .base import script_main
    script_main(ResidentialBuilding())
