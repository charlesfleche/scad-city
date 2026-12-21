"""Hand-modeled Montreal landmarks, placed by hand in `scenes/placements.usda` (see placements.py).

Each landmark is an *instanced* asset type with `unique = True`: the planner writes one `render` prim under the placement
prim (not a PointInstancer), so an artist can load, move or hide one by name. Z is up, the base is at z = 0 (the planner
puts it on the terrain) and the *front* looks to +Y; `city:angle` turns it, `city:scale` scales it.
Parts of a model that glow at night go in `m.lit` (any color: the lit mesh is emissive with its own vertex color).

  landmark_five_roses     FARINE FIVE ROSES sign on the Ogilvie grain elevator (red letters, steel lattice, lit)
  landmark_cross          Mont-Royal cross, 31.4 m steel lattice; variants day / lit_white / lit_purple
  landmark_cartier        George-Etienne Cartier monument (Parc Jeanne-Mance): column, winged Fame, groups, lions
  landmark_archambault    The vertical Archambault Musique blade sign (lyre on top), mounted high on a facade
  landmark_rainbow_balls  One 20 m span of the suspended balls of the Village (variants: one per color band)
  landmark_rainbow_masts  The six rainbow pillars of the Beaudry metro entrance
  landmark_beaver_lake    Pavillon du Lac-aux-Castors (Mont-Royal): white concrete and glass under a folded, multi-gabled roof,
                          replaces the OSM footprint (way 4320371) through an over
  landmark_peck           The Peck building (Ubisoft Montreal, 5505 boulevard Saint-Laurent): a footprint building
                          that *replaces* the OSM one through an over in the placement layer
  garden_gnome            The giant garden gnome: a CC0 .obj referenced directly from USD (third-party/)
"""

from __future__ import annotations

import math
from pathlib import Path

from ..mesh import LIT_COLOR, Model
from ..palette import hex_color, shade
from .base import AssetType, Param, Part
from ..mesh import extrude_geom
from ..trim import extrude_geom_nb
from .building import BuildingBase, Style, bay_centers, edge_point, mrr_info, window

PLACEMENT = [
    Param("angle", float, 0.0, "Heading around Z (deg): the front looks to +Y", from_osm=True, placement=True, range=(0, 0)),
    Param("scale", float, 1.0, "Uniform scale (hero scale)", from_osm=True, placement=True, range=(1.0, 1.0)),
]


def c(h: str):
    return hex_color(h)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


class Landmark(AssetType):
    """Base of the hand-placed landmarks: one instanced prim per placement, not matched from OSM."""

    layer = "landmarks"
    kind = "instanced"
    geometry = "point"
    unique = True
    guide_color = "#ff3b8d"
    guide_radius = 3.0
    tolerance = 0.15
    angular = 0.9
    params = list(PLACEMENT)

    def match(self, tags):
        return False


# ---- modeling helpers --------------------------------------------------------------------
def stroke(m, color, p0, p1, n, t, depth):
    """A chunky bar from p0 to p1 (3D) in the plane whose normal is `n`: thickness `t` in the plane, `depth` along n.
    The ends are extended by t/2 so strokes of a letter overlap at the joints."""
    d = _unit(_sub(p1, p0))
    q = _unit(_cross(n, d))  # in-plane, perpendicular to the stroke
    a, b = _sub(p0, _mul(d, t / 2)), _add(p1, _mul(d, t / 2))
    pts = []
    for p in (a, b):
        for sq, sn in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pts.append(_add(_add(p, _mul(q, sq * t / 2)), _mul(n, sn * depth / 2)))
    faces = [[0, 1, 2, 3], [4, 5, 6, 7]] + [[i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)]
    m.solid(color, pts, faces)


# 4 x 6 stroke font (x right, y up); advance 4 (+ the gap), `I` is a single stem
GLYPHS = {
    "A": [[(0, 0), (2, 6), (4, 0)], [(0.9, 2.4), (3.1, 2.4)]],
    "B": [[(0, 0), (0, 6), (3, 6), (4, 5), (4, 4), (3, 3), (0, 3)], [(3, 3), (4, 2), (4, 1), (3, 0), (0, 0)]],
    "C": [[(4, 6), (0, 6), (0, 0), (4, 0)]],
    "E": [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "F": [[(0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(0, 0), (0, 6)]],
    "L": [[(0, 6), (0, 0), (4, 0)]],
    "M": [[(0, 0), (0, 6), (2, 3), (4, 6), (4, 0)]],
    "N": [[(0, 0), (0, 6), (4, 0), (4, 6)]],
    "O": [[(0, 0), (0, 6), (4, 6), (4, 0), (0, 0)]],
    "R": [[(0, 0), (0, 6), (3, 6), (4, 5), (4, 4), (3, 3), (0, 3)], [(2, 3), (4, 0)]],
    "S": [[(4, 5.5), (3.5, 6), (0.5, 6), (0, 5.5), (0, 3.5), (0.5, 3), (3.5, 3), (4, 2.5), (4, 0.5), (3.5, 0), (0.5, 0), (0, 0.5)]],
    "T": [[(0, 6), (4, 6)], [(2, 6), (2, 0)]],
    "U": [[(0, 6), (0, 0), (4, 0), (4, 6)]],
    "V": [[(0, 6), (2, 0), (4, 6)]],
}
ADV = {"I": 0.0}
GAP = 1.5


def text_width(text: str, H: float) -> float:
    u = H / 6.0
    w = 0.0
    for ch in text:
        w += (2.4 if ch == " " else (ADV.get(ch, 4.0)) + GAP)
    return (w - GAP) * u


def text(m, color, s, origin, ex, ez, n, H, depth, thick=None, lit_color=None, lit_grow=0.06, center=True):
    """Stroke-font text in the plane spanned by `ex` (reading direction) and `ez` (up), normal `n`, starting at `origin`
    (its middle when `center`). `lit_color`: the same letters again in `m.lit` (night glow), a little bigger."""
    u = H / 6.0
    t = thick or H * 0.17
    x = -text_width(s, H) / 2 if center else 0.0
    for ch in s:
        if ch == " ":
            x += 2.4 * u
            continue
        for line in GLYPHS[ch]:
            pts = [_add(_add(origin, _mul(ex, x + gx * u)), _mul(ez, gy * u)) for gx, gy in line]
            for a, b in zip(pts, pts[1:]):
                stroke(m, color, a, b, n, t, depth)
                if lit_color is not None:
                    stroke(m.lit, lit_color, a, b, _mul(n, 1.0), t + lit_grow, depth + lit_grow)
        x += (ADV.get(ch, 4.0) + GAP) * u


def lattice(m, color, p0, p1, w0, w1, bays, bar=0.12, ring=True, diag=True, lit=None, lit_grow=0.05):
    """A square lattice tube (4 posts, rings, diagonals) from p0 to p1, section w0 -> w1; `lit` = (color) adds a glowing
    sleeve along the posts."""
    d = _unit(_sub(p1, p0))
    ref = (0.0, 0.0, 1.0) if abs(d[2]) < 0.95 else (1.0, 0.0, 0.0)
    u = _unit(_cross(d, ref))
    v = _cross(d, u)

    def corner(t, k):
        w = (w0 + (w1 - w0) * t) / 2
        su, sv = ((-1, -1), (1, -1), (1, 1), (-1, 1))[k]
        p = _add(p0, _mul(_sub(p1, p0), t))
        return _add(_add(p, _mul(u, su * w)), _mul(v, sv * w))

    ts = [i / bays for i in range(bays + 1)]
    for k in range(4):
        m.bar(color, corner(0, k), corner(1, k), bar * 1.5)
        if lit is not None:
            m.lit.bar(lit, corner(0.01, k), corner(0.99, k), bar * 1.5 + lit_grow)
    for i, t0 in enumerate(ts):
        if ring:
            for k in range(4):
                m.bar(color, corner(t0, k), corner(t0, (k + 1) % 4), bar)
        if diag and i < bays:
            t1 = ts[i + 1]
            for k in range(4):
                a, b = (k, (k + 1) % 4)
                if (i + k) % 2 == 0:
                    m.bar(color, corner(t0, a), corner(t1, b), bar * 0.8)
                else:
                    m.bar(color, corner(t0, b), corner(t1, a), bar * 0.8)


# ---- 1. Farine Five Roses ---------------------------------------------------------------
class FiveRoses(Landmark):
    """The red FARINE / FIVE ROSES sign (1948) on the roof of the Ogilvie grain elevator, Pointe-du-Moulin."""

    view = (190, 10, 40, 45)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "landmark_five_roses"
    variant_count = 2
    variant_names = ["red", "red_green_flour"]  # red_green_flour: the 1960s-70s tint of the sign (green FARINE, red FIVE ROSES)
    sample_scale = 1.0

    def build(self, params, variant, rng):
        m = Model()
        concrete, concrete_d = c("#e4e0d6"), c("#c4beb0")
        steel, dark = c("#59606e"), c("#2c3038")
        red, glow_red = c("#ff2a2a"), c("#ff3a30")
        letters_top = c("#2f9b52") if variant == 1 else red
        glow_top = c("#4dff7f") if variant == 1 else glow_red
        # the grain elevator: a wide low workhouse, a bank of 5 x 2 tall silos, a big headhouse on top
        m.box(concrete_d, -24, 24, -13, 13, 0, 9)
        for k in range(10):  # tall vertical bays of the workhouse
            m.box(concrete, -23.5 + k * 5.2, -21.6 + k * 5.2, -13.2, -12.9, 0.5, 8.4)
        for i in range(5):
            for j in range(2):
                cx, cy = -16.0 + i * 8.0, -4.2 + j * 8.4
                m.cyl(concrete, cx, cy, 4.1, 4.1, 8.5, 44, n=16)
                m.cyl(concrete_d, cx, cy, 4.2, 4.2, 41.0, 44.0, n=16)  # top band
                m.cyl(concrete_d, cx, cy, 4.2, 4.2, 20.0, 20.6, n=16)  # mid band
        m.box(concrete, -21, 21, -10.5, 10.5, 44, 56)  # headhouse
        m.box(concrete_d, -21.6, 21.6, -11.1, 11.1, 56, 57)  # roof slab
        for k in range(9):  # window slits of the headhouse (dark)
            x = -18 + k * 4.5
            for sy in (-10.55, 10.55):
                m.box(dark, x - 0.7, x + 0.7, sy - 0.05 if sy < 0 else sy - 0.02, sy + 0.02 if sy < 0 else sy + 0.05, 47.0, 53.5)
        # sign: an OPEN steel lattice (sky shows through), red letters on it
        z0, W, Hs = 57.0, 46.0, 17.0
        for x in (-W / 2, -W / 4, 0, W / 4, W / 2):  # legs
            m.bar(steel, (x, 0, z0), (x, 0, z0 + 2.5), 0.7)
        zb = z0 + 2.5
        m.bar(steel, (-W / 2, 0, zb), (W / 2, 0, zb), 0.6, 1.1)
        m.bar(steel, (-W / 2, 0, zb + Hs), (W / 2, 0, zb + Hs), 0.5, 0.6)
        n = 8
        for i in range(n + 1):
            x = -W / 2 + W * i / n
            m.bar(steel, (x, 0, zb), (x, 0, zb + Hs), 0.45, 0.45)
            if i < n:
                m.bar(steel, (x, 0, zb), (x + W / n, 0, zb + Hs), 0.3, 0.3)
                m.bar(steel, (x + W / n, 0, zb), (x, 0, zb + Hs), 0.3, 0.3)
        # letters in front of the lattice: FARINE above FIVE ROSES (they read from +Y; the back sees the lattice)
        Ht = 6.4
        yy = 0.9
        ex = (-1.0, 0.0, 0.0)  # seen from +Y the text reads toward -X
        text(m, letters_top, "FARINE", (0.0, yy, zb + Hs - 1.3 - Ht), ex, (0, 0, 1), (0, 1, 0), Ht, 0.9,
             thick=0.2 * Ht, lit_color=glow_top, lit_grow=0.15)
        text(m, red, "FIVE ROSES", (0.0, yy, zb + 1.3), ex, (0, 0, 1), (0, 1, 0), Ht, 0.9, thick=0.2 * Ht, lit_color=glow_red, lit_grow=0.15)
        return m.parts()


# ---- 2. Mont-Royal cross ----------------------------------------------------------------
class MontRoyalCross(Landmark):
    """The 31.4 m steel lattice cross (1924) on the summit. Lit by 158 LEDs: white, purple for a papal conclave."""

    view = (80, 5, 22, 35)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "landmark_cross"
    variant_count = 3
    variant_names = ["day", "lit_white", "lit_purple"]

    def build(self, params, variant, rng):
        m = Model()
        steel = c("#d9dfe9")
        glow = (None, c("#ffffff"), c("#b45cff"))[variant]
        m.box(c("#a39d90"), -2.2, 2.2, -2.2, 2.2, 0, 0.9)  # concrete footing
        m.box(c("#b8b2a4"), -1.7, 1.7, -1.7, 1.7, 0.9, 1.3)
        H = 31.4
        lattice(m, steel, (0, 0, 1.2), (0, 0, H), 2.8, 1.5, 16, bar=0.45, lit=glow)  # shaft
        zc = 22.6  # the crossbar is at about 3/4 of the height
        lattice(m, steel, (-5.5, 0, zc), (5.5, 0, zc), 1.4, 1.4, 6, bar=0.4, lit=glow)
        m.box(steel, -0.9, 0.9, -0.9, 0.9, zc - 0.9, zc + 0.9)  # the junction
        m.cyl(steel, 0, 0, 0.25, 0.0, H, H + 1.0, n=6)
        return m.parts()


# ---- 3. Cartier monument -----------------------------------------------------------------
class CartierMonument(Landmark):
    """Sir George-Etienne Cartier monument (G. W. Hill, 1919), 30.8 m: a stepped granite base, a column crowned by the
    winged Goddess of Fame, Cartier below it, four allegorical groups and lions."""

    view = (75, 8, 16, 35)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "landmark_cartier"
    variant_count = 2
    variant_names = ["verdigris", "bronze"]

    def build(self, params, variant, rng):
        m = Model()
        granite, granite_d, granite_l = c("#c4bdb0"), c("#a8a196"), c("#d6d0c4")
        bronze = c("#4fa08a") if variant == 0 else c("#8a6a3c")
        bronze_d = shade(bronze, 0.7)
        # three steps
        m.box(granite_d, -14, 14, -9.5, 9.5, 0, 0.5, bottom=False)
        m.box(granite, -11.8, 11.8, -7.6, 7.6, 0.5, 1.0)
        m.box(granite_l, -9.4, 9.4, -5.6, 5.6, 1.0, 1.5)
        # podium with a cornice and relief panels
        m.box(granite, -6.8, 6.8, -3.4, 3.4, 1.5, 6.2)
        m.box(granite_l, -7.2, 7.2, -3.8, 3.8, 6.2, 6.8)
        m.box(granite_d, -7.0, 7.0, -3.6, 3.6, 1.5, 2.0)
        for sx in (-3.4, 3.4):
            m.box(bronze_d, sx - 2.4, sx + 2.4, 3.4, 3.55, 2.8, 5.6)  # reliefs: bronze panels
            m.box(bronze, sx - 2.0, sx + 2.0, 3.55, 3.62, 3.1, 5.3)
        m.box(bronze_d, -3.4, 3.4, -3.55, -3.4, 2.8, 5.6)
        # the column: a square plinth, a round shaft, a capital
        m.box(granite_l, -2.0, 2.0, -2.8, 1.2, 6.8, 8.0)
        m.cyl(granite_l, -0.8, 0.0, 1.55, 1.15, 8.0, 25.5, n=14)
        for k in range(5):
            m.cyl(granite, -0.8, 0.0, 1.6, 1.6, 8.5 + k * 3.4, 8.7 + k * 3.4, n=14)  # drum rings
        m.cyl(granite_l, -0.8, 0.0, 1.55, 1.9, 25.5, 26.8, n=14)
        m.cyl(granite, -0.8, 0.0, 2.0, 2.0, 26.8, 27.2, n=14)
        m.cyl(bronze, -0.8, 0.0, 0.75, 0.2, 27.2, 28.3, n=8)  # pedestal of the Fame
        # Fame: a winged figure blowing a trumpet
        fx, fz = -0.8, 28.3
        m.blob(bronze, (fx, 0, fz + 1.0), 0.5, 0.45, 1.0, n=7, rings=3)
        m.blob(bronze, (fx, 0, fz + 2.15), 0.3, 0.3, 0.3, n=6, rings=3)
        for sgn in (-1, 1):  # wings
            m.prism(bronze_d, [(fx + sgn * 0.3, fz + 0.5), (fx + sgn * 2.6, fz + 1.8), (fx + sgn * 2.9, fz + 3.0),
                               (fx + sgn * 1.5, fz + 2.5), (fx + sgn * 0.3, fz + 1.8)], -0.1, 0.1)
        m.tube(bronze, (fx + 0.3, 0, fz + 1.6), (fx + 1.0, 0, fz + 2.9), 0.12, n=5)  # raised arm
        m.tube(bronze, (fx + 1.0, 0, fz + 2.9), (fx + 1.9, 0.3, fz + 3.3), 0.1, 0.28, n=6)  # trumpet
        # Cartier, standing in front of the column
        m.box(granite_l, -1.5, 1.5, 1.4, 3.2, 6.8, 7.6)
        m.cyl(bronze, 0, 2.3, 0.5, 0.42, 7.6, 9.2, n=8)  # legs / coat
        m.blob(bronze, (0, 2.3, 10.2), 0.7, 0.55, 1.1, n=8, rings=3)  # torso
        m.blob(bronze, (0, 2.3, 11.55), 0.36, 0.34, 0.38, n=7, rings=3)  # head
        m.tube(bronze, (0.55, 2.3, 10.6), (1.2, 2.5, 11.5), 0.15, n=5)  # raised arm
        # four allegorical groups at the corners of the first steps, and lions
        for gx, gy in ((-8.2, -4.4), (8.2, -4.4), (-8.2, 4.4), (8.2, 4.4)):
            m.box(granite_l, gx - 1.3, gx + 1.3, gy - 1.3, gy + 1.3, 1.5, 2.3)
            m.blob(bronze, (gx - 0.4, gy, 3.5), 0.55, 0.5, 1.0, n=7, rings=3)
            m.blob(bronze, (gx - 0.4, gy, 4.7), 0.3, 0.3, 0.3, n=6, rings=3)
            m.blob(bronze, (gx + 0.5, gy + 0.2, 3.0), 0.4, 0.4, 0.7, n=6, rings=3)
            m.blob(bronze, (gx + 0.5, gy + 0.2, 3.9), 0.22, 0.22, 0.22, n=6, rings=3)
        for lx in (-5.0, 5.0):
            ly = 7.4
            m.box(bronze, lx - 0.6, lx + 0.6, ly - 1.4, ly + 1.0, 1.5, 2.3)
            m.blob(bronze, (lx, ly + 1.2, 2.45), 0.5, 0.45, 0.5, n=7, rings=3)
            m.blob(shade(bronze, 1.15), (lx, ly + 1.15, 2.55), 0.62, 0.5, 0.62, n=7, rings=3)  # mane
            m.box(granite_l, lx - 1.1, lx + 1.1, ly - 1.8, ly + 1.8, 1.0, 1.5)  # lion plinth
        return m.parts()


# ---- 4. Archambault sign ------------------------------------------------------------------
class ArchambaultSign(Landmark):
    """The 12 m vertical Art Deco neon sign of Archambault Musique (1930), lyre on top, at Berri / Sainte-Catherine.
    A blade sign: it sticks out of the facade (the facade is the plane y = 0, the front +Y is the street)."""

    view = (30, 14, 17, 40)
    view_az = 25.0  # seen from the side of the blade (-X), not edge-on  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "landmark_archambault"
    variant_count = 2
    variant_names = ["red_white", "cream_red"]
    params = [*PLACEMENT, Param("mount", float, 14.0, "Height of the bottom of the sign above the street (m)", range=(14.0, 14.0))]

    def build(self, params, variant, rng):
        m = Model()
        z0 = float(params.get("mount", 14.0))
        panel, letter = (c("#cf1f2b"), c("#fff3d4")) if variant == 0 else (c("#f4ecd8"), c("#d3202c"))
        glow = LIT_COLOR if variant == 0 else (1.0, 0.18, 0.15)
        steel = c("#34373f")
        yc, w = 1.2, 1.7  # the panel is in the plane x = 0, from the facade (y = 0.35) to y = 2.05
        H = 12.0
        m.box(panel, -0.18, 0.18, yc - w / 2, yc + w / 2, z0, z0 + 9.6)  # the vertical panel
        m.box(steel, -0.22, 0.22, yc - w / 2 - 0.1, yc - w / 2, z0 - 0.1, z0 + 9.7)
        m.box(steel, -0.22, 0.22, yc + w / 2, yc + w / 2 + 0.1, z0 - 0.1, z0 + 9.7)
        m.box(steel, -0.22, 0.22, yc - w / 2 - 0.1, yc + w / 2 + 0.1, z0 - 0.1, z0)
        m.box(steel, -0.22, 0.22, yc - w / 2 - 0.1, yc + w / 2 + 0.1, z0 + 9.6, z0 + 9.7)
        for zz in (z0 + 1.5, z0 + 4.8, z0 + 8.0):  # brackets to the facade
            m.bar(steel, (0, 0.0, zz), (0, yc - w / 2, zz), 0.2, 0.3)
        # the letters, stacked: ARCHAMBAULT reads from top to bottom, on both faces
        word = "ARCHAMBAULT"
        Hl, pitch = 0.68, 0.8
        for sx in (1, -1):
            for i, ch in enumerate(word):
                zc = z0 + 9.3 - (i + 0.5) * pitch - 0.05
                ux = (0.0, float(sx), 0.0)  # reading direction across the panel, seen from the face's side
                text(m, letter, ch, (sx * 0.2, yc, zc - Hl / 2), ux, (0, 0, 1), (sx, 0, 0), Hl, 0.06,
                     thick=0.13, lit_color=glow, lit_grow=0.03)
        # lyre on top: two arms curving out, a crossbar and three strings
        zl = z0 + 9.8
        arms = []
        for sgn in (-1, 1):
            pts = []
            for k in range(9):
                t = k / 8
                pts.append((0.0, yc + sgn * (0.28 + 0.5 * math.sin(math.pi * t * 0.9) - 0.1 * t), zl + 0.25 + 1.9 * t))
            arms.append(pts)
            for a, b in zip(pts, pts[1:]):
                m.tube(letter, a, b, 0.09, n=4)
                m.lit.tube(glow, a, b, 0.12, n=4)
        m.tube(letter, (0, yc - 0.3, zl + 0.2), (0, yc + 0.3, zl + 0.2), 0.12, n=4)
        for k in (-1, 0, 1):
            m.tube(letter, (0, yc + k * 0.15, zl + 0.3), (0, yc + k * 0.15, zl + 1.9), 0.04, n=3)
            m.lit.tube(glow, (0, yc + k * 0.15, zl + 0.3), (0, yc + k * 0.15, zl + 1.9), 0.06, n=3)
        return m.parts()


# ---- 5. Rainbow balls over Sainte-Catherine Est ----------------------------------------------
RAINBOW = {"pink": ("#ff4fa3",), "red": ("#e8312f",), "orange": ("#ff8a1f",), "yellow": ("#ffd21f",),
           "green": ("#2fbf4a",), "blue": ("#2f7de8",), "violet": ("#8a45d8",)}
ORDER = ["red", "orange", "yellow", "green", "blue", "violet", "pink"]


class RainbowBalls(Landmark):
    """One 20 m span of the "18 nuances de gai" installation (Claude Cormier, 2011-2019): strands of balls hung above the
    pedestrian Sainte-Catherine Est between Berri and Papineau (about 1 km). Rows run along +Y; variants rotate the order of the color bands."""

    view_one = True  # one close-up camera for the whole string of spans
    view = (44, 30, 4, 35)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "landmark_rainbow_balls"
    variant_names = [*RAINBOW, "stripes"]
    variant_count = 8
    L = 20.0

    def build(self, params, variant, rng):
        m = Model()
        pole, wire = c("#3a3d46"), c("#25272d")
        rows = [-4.8, -3.2, -1.6, 0.0, 1.6, 3.2, 4.8]
        L = self.L
        for sx in (-6.2, 6.2):  # lamp-like poles at both ends of the span + the catenary cable along the street
            for sy in (-L / 2, L / 2):
                m.cyl(pole, sx, sy, 0.16, 0.12, 0, 7.6, n=6)
            m.tube(wire, (sx, -L / 2, 7.55), (sx, L / 2, 7.55), 0.03, n=3)
        for sy in (-L / 2, L / 2):
            m.tube(wire, (-6.2, sy, 7.55), (6.2, sy, 7.55), 0.03, n=3)
        names = list(RAINBOW)
        for ri, x in enumerate(rows):
            # every span shows the whole rainbow, one hue per row across the street; the variant rotates the band order
            off = ORDER.index(names[variant]) if variant < len(names) else 0
            base = c(RAINBOW[ORDER[(ri + off) % 7]][0])
            ny = int(L / 0.6)
            for k in range(ny + 1):
                y = -L / 2 + k * L / ny
                zc = 5.7 - 0.55 * math.sin(math.pi * (k / ny) * 2 + ri * 0.9) - 0.5 * ((k % 3) == 0)
                zw = 7.3 - 0.25 * math.sin(math.pi * k / ny)  # the sagging row cable
                m.tube(wire, (x, y, zw), (x, y, zc + 0.2), 0.012, n=3, caps=False)
                m.blob(base, (x, y, zc), 0.42, 0.42, 0.42, n=6, rings=3)
            m.tube(wire, (x, -L / 2, 7.4), (x, L / 2, 7.4), 0.02, n=3, caps=False)
        return m.parts()


# ---- 5b. Rainbow masts at Beaudry -------------------------------------------------------------
class RainbowMasts(Landmark):
    """The six rainbow-colored pillars of the Beaudry metro entrance (1255 Sainte-Catherine Est): a small glassed pavilion
    with six slim square masts, red to violet, rising from its roof over the doors."""

    view = (40, 35, 4, 35)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    view_az = 180.0  # from the south side of the street
    name = "landmark_rainbow_masts"
    variant_count = 1
    variant_names = ["six_masts"]
    params = [*PLACEMENT, Param("mount", float, 0.0, "Height of the pavilion base above the street (m)", range=(0.0, 0.0))]

    def build(self, params, variant, rng):
        m = Model()
        z0 = float(params.get("mount", 0.0))
        steel, glass = c("#d9dde3"), c("#7fa8c4")
        m.box(c("#bdb8ae"), -4.6, 4.6, -2.6, 2.6, z0, z0 + 0.3)  # paving apron
        m.box(glass, -4.0, 4.0, -2.0, 2.0, z0 + 0.3, z0 + 3.6)  # the glassed entrance
        for x in (-4.0, -2.0, 0.0, 2.0, 4.0):
            m.box(steel, x - 0.1, x + 0.1, -2.1, -1.9, z0 + 0.3, z0 + 3.6)
        m.box(steel, -4.3, 4.3, -2.3, 2.3, z0 + 3.6, z0 + 3.9)  # roof slab
        cols = ["#e8312f", "#ff8a1f", "#ffd21f", "#2fbf4a", "#2f7de8", "#8a45d8"]
        for i, h in enumerate(cols):
            x = -3.0 + i * 1.2
            col = c(h)
            m.box(col, x - 0.28, x + 0.28, -0.28, 0.28, z0 + 3.9, z0 + 9.5)
            m.cyl(col, x, 0, 0.34, 0.04, z0 + 9.5, z0 + 10.1, n=4, rot=math.pi / 4)  # pyramid tip
            m.lit.box(col, x - 0.3, x + 0.3, -0.3, 0.3, z0 + 8.4, z0 + 9.5)  # glowing top (any lit color)
        return m.parts()


# ---- 6. The Peck building (Ubisoft Montreal) ---------------------------------------------------
class PeckBuilding(BuildingBase):
    """Hero version of the OSM building 5505 boulevard Saint-Laurent: the 1904 John W. Peck clothing factory, five storeys
    of red brick with wide loft windows, a cornice, a roof parapet and the white UBISOFT sign. It is not matched from
    OSM: `scenes/placements.usda` swaps `city:asset` of the OSM prim to this type (an over, nothing is deleted)."""

    view_az = -75.0  # looks at the Saint-Laurent front (east, the sign side)
    view = (210, 20, 8, 35)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "landmark_peck"
    layer = "commercial"
    height_range = (20.0, 20.0)
    palette = ["#a8432d"]
    guide_color = "#ff3b8d"
    variant_count = 1
    variant_names = ["red_brick_loft"]
    sample_scale = 2.5

    def match(self, tags):
        return False

    def style(self, poly, variant, rng):
        return Style(wall=c("#b04a32"), trim=c("#efe2c0"), cornice=c("#e6d5ae"), frame=c("#efe2c0"), parapet=c("#a4402a"),
                     plinth=c("#8c8578"), roof=c("#5d5a58"), glass=c("#2f4a68"), glass_alt=c("#e8c878"), door=c("#2a2d35"))

    def floor_count(self, h):
        return 5

    def facade(self, ctx, parts, b):
        st, rng = ctx.st, ctx.rng
        fl_h = (ctx.h - 1.2) / 5.0
        for e in ctx.edges:
            if e.L < 4:
                continue
            for s in bay_centers(e.L, 3.3, 2.3, margin=1.3, max_n=70):
                for fl in range(5):
                    window(b, e, s, 1.2 + fl * fl_h + 0.5, 1.9, fl_h * 0.62, st, border=0.22, sill=True, mullion=True, rng=rng, lintel=(fl == 4))
            # string course between floors 1/2 and under the cornice
            o = edge_point(e, 0)
            b.box(o, e.t, e.n, 0, e.L, -0.02, 0.18, 1.2 + fl_h * 1.0 - 0.15, 1.2 + fl_h * 1.0 + 0.1, st.trim)
        e = ctx.front
        # main entrance and the white UBISOFT sign on the front facade, between the 4th and 5th floors' windows
        o = edge_point(e, e.L / 2)
        b.box(o, e.t, e.n, -1.6, 1.6, -0.1, 0.9, 0.0, 3.6, st.trim, skip=("back",))
        b.box(o, e.t, e.n, -1.0, 1.0, 0.85, 0.95, 0.0, 2.9, st.door)
        m = Model()
        # white rooftop signs standing on the parapet above the front facade and the longest one (as on the real roof line)
        longest = max(ctx.edges, key=lambda x: x.L)
        for ed in ([e] if longest.idx == e.idx else [e, longest]):
            oo = edge_point(ed, ed.L / 2)
            t3, n3 = (ed.t[0], ed.t[1], 0.0), (ed.n[0], ed.n[1], 0.0)
            Hl = 3.8
            w = text_width("UBISOFT", Hl)
            base = (oo[0] - ed.n[0] * 1.6, oo[1] - ed.n[1] * 1.6, ctx.h + 1.0)
            for sx in (-w / 2 + 1.0, 0.0, w / 2 - 1.0):
                px, py = base[0] + t3[0] * sx, base[1] + t3[1] * sx
                m.bar((0.55, 0.57, 0.6), (px, py, ctx.h + 0.4), (px, py, ctx.h + 1.4), 0.3)
            text(m, (1, 1, 1), "UBISOFT", base, t3, (0, 0, 1), n3, Hl, 0.35, lit_color=(0.85, 0.93, 1.0), lit_grow=0.05)
        for r in m.parts():
            parts.append(r)


class BeaverLakePavilion(BuildingBase):
    """Pavillon du Lac-aux-Castors (Hazen Sise and Guy Desbarats, 1958; restored 2004-06): a "lantern" of white concrete and
    glass, glazed on three sides, under a folded roof of side-by-side gables with thin copper-edged eaves that overhang
    the glass wall. It takes the OSM footprint (way 4320371): `scenes/placements.usda` swaps `city:asset` of that prim."""

    view_az = 20.0  # from the lake, north-east of the pavilion
    view = (95, 18, 4, 35)
    name = "landmark_beaver_lake"
    layer = "commercial"
    height_range = (4.2, 4.2)
    palette = ["#f2f1ec"]
    guide_color = "#ff3b8d"
    variant_count = 1
    variant_names = ["white_folded_roof"]
    sample_scale = 1.6
    flat_roofed = True

    def match(self, tags):
        return False

    def style(self, poly, variant, rng):
        return Style(wall=c("#f2f1ec"), trim=c("#f7f6f2"), cornice=c("#f2f1ec"), frame=c("#e9e8e3"), parapet=c("#f2f1ec"),
                     plinth=c("#d9d8d2"), roof=c("#f4f3ee"), glass=c("#4f6f7e"), glass_alt=c("#a9c3cf"), door=c("#3c4a52"))

    def body(self, ctx, parts, b):
        st, poly, h = ctx.st, ctx.poly, ctx.h
        for sh in extrude_geom(poly.buffer(1.4, join_style=2), 0, 0.5):  # the wide white terrace slab
            parts.append(Part(sh, st.plinth))
        for sh in extrude_geom_nb(poly.buffer(-0.12, join_style=2), 0.5, h):  # the glazed lantern
            parts.append(Part(sh, st.glass))
        # slender white piers along every facade, between the glass panes
        for e in ctx.edges:
            if e.L < 2:
                continue
            o = edge_point(e, 0)
            for sx in bay_centers(e.L, 3.2, 0.3, margin=0.2, max_n=24):
                b.box(o, e.t, e.n, sx - 0.17, sx + 0.17, -0.12, 0.2, 0.5, h, st.wall)
            b.box(o, e.t, e.n, 0, e.L, -0.12, 0.2, 0.5, 0.75, st.wall)  # sill band

    def roof(self, ctx, parts, b):
        st, h = ctx.st, ctx.h
        info = mrr_info(ctx.poly)
        if info is None:
            return self.flat_roof(ctx, parts)
        (cx, cy), ul, us, L, S, _ = info
        ov = 1.3  # eaves overhang the glass
        n = max(2, round(L / 5.5))  # gables side by side along the long facade, ridges across the pavilion
        w = (L + 2 * ov) / n
        H, t = 2.6, 0.28  # rise of a gable and thickness of the folded plate
        o = (cx, cy)
        W0, W1 = -S / 2 - ov, S / 2 + ov
        for i in range(n):
            a0 = -L / 2 - ov + i * w
            a1, am = a0 + w, a0 + w / 2
            for lo, hi, up in ((a0, am, True), (am, a1, False)):
                z_lo, z_hi = (h, h + H) if up else (h + H, h)
                b.prism(o, ul, us, [(lo, z_lo), (hi, z_hi), (hi, z_hi + t), (lo, z_lo + t)], W0, W1, st.roof)
            # glazed triangular gable fronts under the folds, on both long sides
            for w0, w1 in ((W1 - 0.06, W1 - 0.02), (W0 + 0.02, W0 + 0.06)):
                b.prism(o, ul, us, [(a0 + 0.12, h + t), (a1 - 0.12, h + t), (am, h + H - 0.05)], w0, w1, st.glass_alt)
            b.prism(o, ul, us, [(a0, h - 0.05), (a1, h - 0.05), (a1, h + t - 0.02), (a0, h + t - 0.02)], W0, W1, shade(st.roof, 0.96))
        # thin copper-colored eave band along the two long sides
        for sgn in (-1, 1):
            a = sgn * (S / 2 + ov)
            b.box((cx + us[0] * a, cy + us[1] * a), ul, us, -L / 2 - ov, L / 2 + ov, -0.06, 0.06, h - 0.05, h + 0.05, c("#b0795a"))


# ---- 7. The giant garden gnome ---------------------------------------------------------------
GNOME_OBJ = "third-party/garden_gnome_4k.obj"


class GardenGnome(Landmark):
    """The CC0 garden gnome of Poly Haven (Bhargav Kubal), referenced *directly* as an .obj from USD (usdObj plugin): its
    library layer holds the reference and an over with per-vertex colors, nothing is converted or tessellated here.
    `build` is only a stand-in (a cone) for contact sheets and tests."""

    view = (55, 10, 9, 40)  # close-up camera: (distance m, elevation deg, target height m, focal mm)
    name = "garden_gnome"
    variant_count = 1
    variant_names = ["classic"]
    sample_scale = 1.0

    def build(self, params, variant, rng):
        m = Model()
        m.cyl(c("#2f6fd0"), 0, 0, 3, 2, 0, 18, n=8)
        m.cyl(c("#d8262b"), 0, 0, 3, 0, 18, 30, n=8)
        return m.parts()

    def write_library(self, out, spec, command):
        from .. import gnome

        gnome.write_library(Path(out), spec, command)
