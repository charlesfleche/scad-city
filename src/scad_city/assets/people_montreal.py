"""Montrealers: street musicians, Hasidic families, Plateau French, hippies and punks, tourists.

Same chunky chibi style and scale as `creatures.Person` (1.7 m, big head, front = +Y, feet on z = 0): every figure is
assembled from the same few body pieces (`figure`) plus a hat / hairstyle / accessory. One asset type per
community, each with named variants (instanced libraries share their params). They are not in OpenStreetMap:
`generate` places them by neighbourhood (polygons in data/montreal_zones.json, see assets/zones.py), on sidewalks,
paths and open ground, never inside buildings, carriageways or water.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from ..mesh import Model
from ..palette import hex_color, shade
from ..trim import blob_up
from ..util import make_rng
from .base import AssetType, Shape
from .creatures import EYE, SKINS, _dog, _eye
from .life_util import Scaled, context, heading, pick_weighted, placement_params
from .street_util import along
from .zones import Free, anchor, scatter, zone

C = hex_color
SHOE = "#2a2420"


# ====================================================================================================
# Shared body pieces
# ====================================================================================================
def head(m, skin, hair, style, z, lean=0.0, r=0.22):
    """Head with eyes; `style`: short | long | bun | mohawk:<color> | bald | none (a hat or scarf covers it)."""
    blob_up(m, C(skin), (0, lean, z), r, r, r * 1.05, n=8, rings=4)
    hc = C(hair)
    if style in ("short", "long", "bun"):
        blob_up(m, hc, (0, lean - 0.03, z + 0.05), r * 1.08, r * 1.08, r * 0.95, n=8, rings=3, color_top=hc)
    if style == "long":
        blob_up(m, hc, (0, lean - 0.13, z - 0.17), r * 0.95, 0.1, 0.34, n=6, rings=3)
    if style == "bun":
        m.blob(hc, (0, lean - 0.17, z + 0.2), 0.1, 0.1, 0.09, n=6, rings=3)
    if style.startswith("mohawk"):
        col = C(style.split(":")[1])
        for i, (y, h) in enumerate(((-0.16, 0.1), (-0.06, 0.17), (0.04, 0.2), (0.13, 0.15))):
            m.box(col, -0.035, 0.035, lean + y - 0.045, lean + y + 0.045, z + 0.17, z + 0.17 + h)
    k = r / 0.22
    eye(m, -0.1 * k, -0.05 * k, lean + r + 0.02, z, z + 0.06 * k)
    eye(m, 0.05 * k, 0.1 * k, lean + r + 0.02, z, z + 0.06 * k)


def eye(m, x0, x1, y, z0, z1):
    """Front-facing eye quad (a thin box when the model is a scaling wrapper, whose raw quads would not scale)."""
    if hasattr(m, "k") or hasattr(m, "s"):
        m.box(EYE, x0, x1, y - 0.02, y + 0.03, z0, z1)
    else:
        _eye(m, x0, x1, y, z0, z1)


def hat(m, kind, col, z, lean=0.0, col2=None):
    """Hats on a head centred at (0, lean, z)."""
    c = C(col)
    if kind == "brim":  # wide-brimmed black hat
        m.cyl(c, 0, lean, 0.4, 0.4, z + 0.13, z + 0.18, n=8, bottom=True)
        m.cyl(c, 0, lean, 0.26, 0.24, z + 0.18, z + 0.37, n=8)
        m.cyl(C(col2 or "#4a4a50"), 0, lean, 0.265, 0.265, z + 0.18, z + 0.23, n=8, top=False)
    elif kind == "beret":
        m.blob(c, (0.05, lean - 0.02, z + 0.22), 0.33, 0.31, 0.1, n=8, rings=3)
        m.box(c, 0.0, 0.06, lean - 0.03, lean + 0.03, z + 0.3, z + 0.37)
    elif kind == "sunhat":
        m.cyl(c, 0, lean, 0.48, 0.46, z + 0.13, z + 0.17, n=8, bottom=True)
        m.cyl(c, 0, lean, 0.25, 0.23, z + 0.17, z + 0.33, n=8)
        m.cyl(C(col2 or "#d3202e"), 0, lean, 0.255, 0.255, z + 0.17, z + 0.22, n=8, top=False)
    elif kind == "cap":
        m.blob(c, (0, lean - 0.02, z + 0.12), 0.25, 0.25, 0.17, n=8, rings=3)
        m.box(c, -0.18, 0.18, lean + 0.17, lean + 0.4, z + 0.12, z + 0.16)
    elif kind == "visor":
        m.cyl(c, 0, lean, 0.25, 0.25, z + 0.13, z + 0.19, n=8, top=False)
        m.box(c, -0.2, 0.2, lean + 0.2, lean + 0.42, z + 0.13, z + 0.17)
    elif kind == "kippah":
        m.blob(c, (0, lean - 0.02, z + 0.2), 0.13, 0.13, 0.06, n=6, rings=2)
    elif kind == "headband":
        m.cyl(c, 0, lean - 0.02, 0.255, 0.255, z + 0.06, z + 0.13, n=8, top=False)
    elif kind == "scarf":  # tichel / snood: covers the hair, the face stays free
        m.blob(c, (0, lean - 0.07, z + 0.02), 0.255, 0.25, 0.27, n=8, rings=4)
    elif kind == "helmet":
        m.blob(c, (0, lean - 0.02, z + 0.07), 0.25, 0.25, 0.2, n=8, rings=3)
    elif kind == "flowers":
        for i, a in enumerate((-60, -20, 20, 60)):
            m.blob(C(("#ff6fa5", "#ffd23f", "#fff2f2", "#ff8a3d")[i]), (0.2 * math.sin(math.radians(a)) * 1.2, lean + 0.2, z + 0.15),
                   0.05, 0.05, 0.05, n=5, rings=2)


def stripes(m, c1, c2, z0, z1, r0, r1, k, y=0.0, n=6):
    """k horizontal bands on a torso frustum (marinière, tie-dye...)."""
    dz = (z1 - z0) / k
    for i in range(k):
        a, b = z0 + i * dz, z0 + (i + 1) * dz
        ra = r0 + (r1 - r0) * i / k + 0.03
        rb = r0 + (r1 - r0) * (i + 1) / k + 0.03
        m.cyl(c1 if i % 2 == 0 else c2, 0, y, ra, rb, a, b, n=n, top=False)


def figure(m, *, top, bottom, skin=0, hair="#3a2a1e", style="short", hatkind=None, hatcol="#222", shoe=SHOE, stride=0.13,
           hip=0.8, topz=1.3, lean=0.0, tr=(0.22, 0.19), sleeve=None, hands=None, coat=None, coat_to=0.45, skirt=None, skirt_to=0.4,
           bare_from=None, arms="swing", hat2=None):
    """A standing / walking person. Returns (topz, lean, head z)."""
    tc, bc, sc = C(top), C(bottom), C(SKINS[skin] if isinstance(skin, int) else skin)
    skin_hex = SKINS[skin] if isinstance(skin, int) else skin
    for sx in (-1, 1):
        f = stride * sx
        if bare_from:
            kz = bare_from
            kf = f * (hip - kz) / (hip - 0.08)
            m.tube(bc, (sx * 0.1, 0, hip), (sx * 0.1, kf, kz), 0.09, 0.085, n=5, caps=False)
            m.tube(sc, (sx * 0.1, kf, kz), (sx * 0.1, f, 0.1), 0.075, 0.065, n=5, caps=False)
        else:
            m.tube(bc, (sx * 0.1, 0, hip), (sx * 0.1, f, 0.08), 0.085, 0.07, n=5, caps=False)
        m.box(C(shoe), sx * 0.1 - 0.075, sx * 0.1 + 0.075, f - 0.1, f + 0.17, 0.0, 0.1)
    m.tube(tc, (0, 0, hip - 0.02), (0, lean, topz), tr[0], tr[1], n=6)
    if coat:
        cc = C(coat)
        m.cyl(cc, 0, 0, 0.3, 0.235, coat_to, topz - 0.04, n=8, top=False)
        m.cyl(cc, 0, lean, 0.23, 0.2, topz - 0.04, topz, n=8)
    if skirt:
        m.cyl(C(skirt), 0, 0, 0.3, 0.22, skirt_to, hip + 0.1, n=8, top=False)
    slv = C(sleeve or coat or top)
    for sx in (-1, 1):
        sw = -stride * sx
        if arms == "swing":
            m.tube(slv, (sx * 0.26, lean, topz - 0.08), (sx * 0.28, lean + sw, topz - 0.55), 0.06, n=4, caps=False)
            m.blob(C(hands or skin_hex), (sx * 0.28, lean + sw, topz - 0.58), 0.055, n=5, rings=2)
        elif arms == "up":
            m.tube(slv, (sx * 0.26, lean, topz - 0.08), (sx * 0.42, lean + 0.05, topz + 0.45), 0.06, n=4, caps=False)
            m.blob(C(hands or skin_hex), (sx * 0.42, lean + 0.05, topz + 0.5), 0.06, n=5, rings=2)
    hz = topz + 0.2
    return topz, lean, hz


def person(m, *, hatkind=None, hatcol="#222", hat2=None, style="short", hair="#3a2a1e", skin=0, **kw):
    """figure() + head + hat in one call. Returns (topz, lean, hz)."""
    topz, lean, hz = figure(m, skin=skin, **kw)
    sk = SKINS[skin] if isinstance(skin, int) else skin
    head(m, sk, hair, style, hz, lean)
    if hatkind:
        hat(m, hatkind, hatcol, hz, lean, hat2)
    return topz, lean, hz


def stroller(m, col, y=0.85, x=0.0):
    m.box(C(col), x - 0.25, x + 0.25, y - 0.3, y + 0.3, 0.38, 0.62)  # seat bed
    m.blob(shade(C(col), 0.8), (x, y - 0.18, 0.7), 0.28, 0.3, 0.2, n=6, rings=3)  # canopy
    m.tube(C("#2a2b30"), (x - 0.2, y - 0.3, 0.9), (x + 0.2, y - 0.3, 0.9), 0.025, n=4)  # handle
    m.tube(C("#2a2b30"), (x - 0.2, y - 0.3, 0.9), (x - 0.2, y - 0.2, 0.4), 0.02, n=4)
    m.tube(C("#2a2b30"), (x + 0.2, y - 0.3, 0.9), (x + 0.2, y - 0.2, 0.4), 0.02, n=4)
    for sx in (-1, 1):
        for yy in (y - 0.25, y + 0.28):
            m.tube(C("#2a2b30"), (x + sx * 0.26, yy, 0.15), (x + sx * 0.3, yy, 0.15), 0.15, n=6)
    m.blob(C("#f3d9b6"), (x, y + 0.08, 0.7), 0.1, 0.1, 0.1, n=5, rings=2)  # a baby's head


# ====================================================================================================
# Street musicians (Tam-Tams drum circle, Mont-Royal park, belvédère)
# ====================================================================================================
def sitting(m, top, bottom, skin, hair, style="short", hatkind=None, hatcol="#333", sleeve=None, hip=0.26, drum=None, lean=0.0):
    """Sitting on the ground, knees up and apart, torso upright. Returns the head center z."""
    tc, bc = C(top), C(bottom)
    sk = SKINS[skin]
    m.box(bc, -0.2, 0.2, -0.22, 0.1, hip - 0.1, hip + 0.1)
    for sx in (-1, 1):
        m.tube(bc, (sx * 0.12, 0.0, hip + 0.02), (sx * 0.34, 0.38, hip + 0.16), 0.09, 0.085, n=5)
        m.tube(bc, (sx * 0.34, 0.38, hip + 0.16), (sx * 0.3, 0.6, 0.08), 0.075, 0.065, n=5)
        m.box(C(SHOE), sx * 0.3 - 0.07, sx * 0.3 + 0.07, 0.52, 0.74, 0.0, 0.09)
    topz = hip + 0.6
    m.tube(tc, (0, 0, hip), (0, lean, topz), 0.22, 0.19, n=6)
    hz = topz + 0.2
    head(m, sk, hair, style, hz, lean)
    if hatkind:
        hat(m, hatkind, hatcol, hz, lean)
    return topz, hz


def build_busker(variant: str) -> list:
    m = Model()
    wood, skinhead = C("#8a5a2b"), C("#e8dcc0")
    if variant.startswith("djembe"):
        a = variant == "djembe_sitting"
        topz, hz = sitting(m, "#d9822b" if a else "#2f7f8f", "#3d4a63" if a else "#6b4b8a", 3 if a else 1, "#1f1a17" if a else "#4a3426",
                           "long" if not a else "short", "headband" if not a else "cap", "#d3202e" if not a else "#2f7f8f")
        m.cyl(wood, 0, 0.42, 0.1, 0.17, 0.04, 0.46, n=7)  # goblet drum between the knees
        m.cyl(C("#d9c9a2"), 0, 0.42, 0.18, 0.18, 0.46, 0.5, n=7)
        for sx in (-1, 1):
            m.tube(C("#d9822b" if a else "#2f7f8f"), (sx * 0.25, 0, topz - 0.08), (sx * 0.1, 0.4, 0.58), 0.06, n=4, caps=False)
            m.blob(C(SKINS[3 if a else 1]), (sx * 0.1, 0.42, 0.56), 0.06, n=5, rings=2)
    elif variant == "conga_standing":
        topz, lean, hz = person(m, top="#3f9d5a", bottom="#2b2d33", skin=2, hair="#1f1a17", style="short", hatkind="brim",
                                hatcol="#e8d9a8", hat2="#d3202e", stride=0.04, arms="none")
        m.cyl(C("#c96a2b"), 0, 0.42, 0.1, 0.17, 0.0, 0.8, n=8)  # tall conga
        m.cyl(skinhead, 0, 0.42, 0.17, 0.17, 0.8, 0.84, n=8)
        m.cyl(C("#d3202e"), 0, 0.42, 0.14, 0.16, 0.5, 0.55, n=8, top=False)
        for sx in (-1, 1):
            m.tube(C("#3f9d5a"), (sx * 0.26, 0, topz - 0.08), (sx * 0.12, 0.4, 0.95), 0.06, n=4, caps=False)
            m.blob(C(SKINS[2]), (sx * 0.12, 0.42, 0.9), 0.06, n=5, rings=2)
    elif variant == "tam_tam_dancer":
        topz, lean, hz = person(m, top="#ff5c9a", bottom="#f4c430", skin=1, hair="#2a1d17", style="long", hatkind="flowers",
                                hatcol="#ffffff", stride=0.2, skirt="#7a4ad8", skirt_to=0.42, arms="up")
        m.cyl(C("#3fc1c9"), 0, 0, 0.3, 0.24, 0.42, 0.55, n=8, top=False)  # sash
    elif variant == "guitarist":
        topz, lean, hz = person(m, top="#c8433b", bottom="#33384a", skin=0, hair="#6b4426", style="short", hatkind="cap",
                                hatcol="#2b2d33", stride=0.05, arms="none")
        m.blob(C("#c98a45"), (0.12, 0.27, 0.95), 0.2, 0.07, 0.19, n=7, rings=3)  # guitar body
        m.blob(C("#c98a45"), (0.1, 0.27, 1.2), 0.14, 0.06, 0.14, n=6, rings=3)
        m.box(C("#2a2420"), 0.07, 0.17, 0.31, 0.33, 0.92, 1.0)  # sound hole
        m.tube(C("#5a3a22"), (0.05, 0.27, 1.25), (-0.45, 0.27, 1.7), 0.035, n=4)  # neck
        m.box(C("#2a2420"), -0.53, -0.4, 0.25, 0.3, 1.68, 1.82)
        m.tube(C("#c8433b"), (0.26, 0, topz - 0.08), (0.2, 0.25, 1.0), 0.06, n=4, caps=False)
        m.tube(C("#c8433b"), (-0.26, 0, topz - 0.08), (-0.3, 0.25, 1.5), 0.06, n=4, caps=False)
        m.blob(C(SKINS[0]), (0.2, 0.27, 1.0), 0.055, n=5, rings=2)
        m.blob(C(SKINS[0]), (-0.3, 0.27, 1.5), 0.055, n=5, rings=2)
    elif variant == "violinist":
        topz, lean, hz = person(m, top="#2b2d33", bottom="#2b2d33", skin=3, hair="#1f1a17", style="short", hatkind="beret",
                                hatcol="#7a2a35", stride=0.04, arms="none", sleeve="#2b2d33", coat="#2b2d33", coat_to=0.55)
        m.blob(C("#a8561f"), (-0.12, 0.25, 1.44), 0.075, 0.17, 0.04, n=6, rings=3)  # violin under the chin
        m.tube(C("#2a2420"), (-0.12, 0.38, 1.44), (-0.12, 0.62, 1.52), 0.02, n=4)
        m.tube(C("#e8e0c8"), (0.35, 0.25, 1.15), (-0.18, 0.5, 1.5), 0.015, n=3)  # bow
        m.tube(C("#2b2d33"), (-0.26, 0, topz - 0.08), (-0.15, 0.4, 1.46), 0.06, n=4, caps=False)
        m.tube(C("#2b2d33"), (0.26, 0, topz - 0.08), (0.3, 0.3, 1.18), 0.06, n=4, caps=False)
        m.blob(C(SKINS[3]), (-0.15, 0.42, 1.46), 0.055, n=5, rings=2)
        m.blob(C(SKINS[3]), (0.3, 0.3, 1.18), 0.055, n=5, rings=2)
    elif variant == "bongo_sitting":
        topz, hz = sitting(m, "#7fb04a", "#a78a52", 0, "#c2a05a", "long", "kippah", "#d3202e")
        m.cyl(C("#c4553a"), -0.09, 0.4, 0.09, 0.1, 0.12, 0.42, n=6)
        m.cyl(C("#c4553a"), 0.1, 0.4, 0.1, 0.11, 0.12, 0.46, n=6)
        for sx in (-1, 1):
            m.tube(C("#7fb04a"), (sx * 0.25, 0, topz - 0.08), (sx * 0.1, 0.4, 0.55), 0.06, n=4, caps=False)
            m.blob(C(SKINS[0]), (sx * 0.1, 0.42, 0.54), 0.06, n=5, rings=2)
    return m.parts()


BUSKERS = ["djembe_sitting", "djembe_sitting_teal", "conga_standing", "tam_tam_dancer", "guitarist", "violinist", "bongo_sitting"]
BUSKERS_TAM_TAMS = [("djembe_sitting", 4), ("djembe_sitting_teal", 4), ("conga_standing", 3), ("tam_tam_dancer", 4), ("bongo_sitting", 3),
                    ("guitarist", 1)]


# ====================================================================================================
# Hasidic families (Outremont)
# ====================================================================================================
def build_hasidic(variant: str) -> list:
    m = Model()
    if variant in ("man_black_coat", "man_grey_coat", "man_navy_coat"):
        coat = {"man_black_coat": "#1e1f24", "man_grey_coat": "#3a3d46", "man_navy_coat": "#232a3d"}[variant]
        person(m, top="#f2f2ee", bottom="#1e1f24", skin=0 if variant != "man_navy_coat" else 1, hair="#2a1d17", coat=coat, coat_to=0.42,
               hatkind="brim", hatcol="#17181c", hat2="#2a2b30", stride=0.12, hands="#e8c3a0")
        m.box(C("#f2f2ee"), -0.07, 0.07, 0.2, 0.245, 1.08, 1.28)  # white shirt under the coat
    elif variant in ("woman_navy", "woman_burgundy", "woman_grey"):
        coat = {"woman_navy": "#2c3a5c", "woman_burgundy": "#6b2a3a", "woman_grey": "#6e727b"}[variant]
        skirt = {"woman_navy": "#232a3d", "woman_burgundy": "#3a2530", "woman_grey": "#2b2d33"}[variant]
        person(m, top=coat, bottom="#e8e0d6", skin=0, hair="#6b4426", style="none", hatkind="scarf", hatcol=coat, coat=coat, coat_to=0.45,
               skirt=skirt, skirt_to=0.3, stride=0.1, shoe="#2b2d33")
    elif variant == "woman_with_stroller":
        topz, lean, hz = person(m, top="#6e727b", bottom="#e8e0d6", skin=0, hair="#6b4426", style="none", hatkind="scarf", hatcol="#3a4560",
                                coat="#6e727b", coat_to=0.45, skirt="#2b2d33", skirt_to=0.3, stride=0.04, arms="none")
        stroller(m, "#3a4560", y=0.85)
        for sx in (-1, 1):
            m.tube(C("#6e727b"), (sx * 0.26, 0, topz - 0.08), (sx * 0.2, 0.55, 0.92), 0.06, n=4, caps=False)
    elif variant == "boy_kippah":
        s = Scaled(m, 0.62)
        _kid_person(s, top="#f2f2ee", bottom="#1e1f24", hat="kippah", hair="#4a3426", vest="#1e1f24")
    elif variant == "girl_long_skirt":
        s = Scaled(m, 0.62)
        figure(s, top="#a8486a", bottom="#e8e0d6", skin=0, skirt="#2c3a5c", skirt_to=0.3, stride=0.1, topz=1.28, tr=(0.26, 0.22))
        head(s, SKINS[0], "#6b4426", "long", 1.62, 0.0, r=0.3)
        s.blob(C("#d3202e"), (0.0, -0.2, 1.9), 0.1, 0.1, 0.08, n=5, rings=2)  # hair bow
    elif variant == "father_and_son":
        person(m, top="#f2f2ee", bottom="#1e1f24", skin=0, hair="#2a1d17", coat="#1e1f24", coat_to=0.42, hatkind="brim", hatcol="#17181c",
               hat2="#2a2b30", stride=0.12)
        m.box(C("#f2f2ee"), -0.07, 0.07, 0.2, 0.245, 1.08, 1.28)
        s = Scaled(m, 0.62)
        s2 = _Shift(s, 0.72, 0.0)
        _kid_person(s2, top="#f2f2ee", bottom="#1e1f24", hat="kippah", hair="#4a3426", vest="#1e1f24")
        m.tube(C("#1e1f24"), (0.26, 0.12, 1.0), (0.5, 0.3, 0.62), 0.055, n=4, caps=False)  # holding hands
    return m.parts()


class _Shift:
    """Wrapper translating everything drawn through a Scaled model by (dx, dy) meters in final space."""

    def __init__(self, s, dx, dy):
        self.s, self.dx, self.dy = s, dx / s.k, dy / s.k

    def __getattr__(self, name):
        raise AttributeError(name)

    @property
    def m(self):
        return self.s.m

    def box(self, c, x0, x1, y0, y1, z0, z1):
        self.s.box(c, x0 + self.dx, x1 + self.dx, y0 + self.dy, y1 + self.dy, z0, z1)

    def cyl(self, c, cx, cy, r0, r1, z0, z1, n=8, **kw):
        self.s.cyl(c, cx + self.dx, cy + self.dy, r0, r1, z0, z1, n=n, **kw)

    def tube(self, c, p0, p1, r0, r1=None, n=6, caps=True):
        self.s.tube(c, (p0[0] + self.dx, p0[1] + self.dy, p0[2]), (p1[0] + self.dx, p1[1] + self.dy, p1[2]), r0, r1, n=n, caps=caps)

    def blob(self, c, ctr, rx, ry=None, rz=None, n=8, rings=4, color_top=None):
        self.s.blob(c, (ctr[0] + self.dx, ctr[1] + self.dy, ctr[2]), rx, ry, rz, n=n, rings=rings, color_top=color_top)


def _kid_person(s, *, top, bottom, hat, hair, vest=None, skin=0):
    topz, lean, hz = figure(s, top=top, bottom=bottom, skin=skin, stride=0.1, hip=0.8, topz=1.28, tr=(0.26, 0.22), sleeve=top)
    if vest:
        s.cyl(C(vest), 0, 0, 0.27, 0.23, 0.95, 1.27, n=6, top=False)
    hz = 1.62
    head(s, SKINS[skin], hair, "short", hz, 0.0, r=0.3)
    hat_kid(s, hat, hz)


def hat_kid(s, kind, hz):
    if kind == "kippah":
        s.blob(C("#17181c"), (0, -0.02, hz + 0.27), 0.17, 0.17, 0.08, n=6, rings=2)


HASIDIC = ["man_black_coat", "man_grey_coat", "man_navy_coat", "woman_navy", "woman_burgundy", "woman_grey", "woman_with_stroller",
           "boy_kippah", "girl_long_skirt", "father_and_son"]


# ====================================================================================================
# Plateau French nod: marinière, beret, baguette
# ====================================================================================================
def baguette(m, side=1):
    m.tube(C("#d9a65a"), (side * 0.3, -0.28, 0.98), (side * 0.38, 0.42, 1.18), 0.05, 0.045, n=5)
    for t in (0.3, 0.55, 0.8):  # scoring
        x = side * (0.3 + 0.08 * t)
        y = -0.28 + 0.7 * t
        z = 0.98 + 0.2 * t
        m.box(C("#a8742f"), x - 0.015, x + 0.015, y - 0.03, y + 0.03, z + 0.035, z + 0.06)


def build_french(variant: str) -> list:
    m = Model()
    navy, white = C("#24365f"), C("#f4f1e6")
    if variant == "marin_man_baguette":
        topz, lean, hz = person(m, top="#24365f", bottom="#4a4f5e", skin=0, hair="#3a2a1e", hatkind="beret", hatcol="#17181c",
                                stride=0.1, sleeve="#24365f")
        stripes(m, navy, white, 0.78, topz, 0.22, 0.19, 6)
        m.cyl(C("#d3202e"), 0, lean, 0.205, 0.2, topz - 0.04, topz + 0.04, n=6, top=False)  # neckerchief
        baguette(m, 1)
    elif variant == "marin_woman_baguette":
        topz, lean, hz = person(m, top="#24365f", bottom="#2b2d33", skin=1, hair="#2a1d17", style="long", hatkind="beret", hatcol="#c8242c",
                                stride=0.1, sleeve="#24365f", skirt="#b8452f", skirt_to=0.55)
        stripes(m, navy, white, 0.78, topz, 0.22, 0.19, 6)
        baguette(m, -1)
    elif variant == "trench_man_baguette":
        topz, lean, hz = person(m, top="#c8b48a", bottom="#3a3d46", skin=0, hair="#6b4426", hatkind="beret", hatcol="#2c3a5c",
                                stride=0.12, coat="#c8b48a", coat_to=0.5)
        m.cyl(C("#d3202e"), 0, lean, 0.235, 0.21, topz - 0.1, topz + 0.04, n=6, top=False)  # scarf
        baguette(m, -1)
    elif variant == "woman_red_beret_baguette":
        topz, lean, hz = person(m, top="#e8e0d0", bottom="#33384a", skin=0, hair="#d9b86a", style="bun", hatkind="beret", hatcol="#c8242c",
                                stride=0.12, sleeve="#e8e0d0", coat="#2c3a5c", coat_to=0.62)
        baguette(m, 1)
    return m.parts()


FRENCH = ["marin_man_baguette", "marin_woman_baguette", "trench_man_baguette", "woman_red_beret_baguette"]


# ====================================================================================================
# Hippies and punks (Bâtiment 7)
# ====================================================================================================
def build_bohemian(variant: str) -> list:
    m = Model()
    if variant == "hippie_flower_dress":
        person(m, top="#ffb347", bottom="#e8d9a8", skin=1, hair="#6b3a20", style="long", hatkind="headband", hatcol="#d3202e",
               skirt="#3fc1c9", skirt_to=0.32, stride=0.1, shoe="#d9a65a")
        for (x, z) in ((0.15, 0.55), (-0.2, 0.5), (0.05, 0.4), (-0.1, 0.65), (0.22, 0.7)):
            m.blob(C("#ff6fa5" if z > 0.52 else "#fff2f2"), (x, 0.27, z), 0.05, 0.03, 0.05, n=5, rings=2)
    elif variant == "hippie_tie_dye":
        topz, lean, hz = person(m, top="#8a4ad8", bottom="#3f6fb0", skin=0, hair="#b8863a", style="long", hatkind="headband", hatcol="#3fc1c9",
                                stride=0.12, sleeve="#8a4ad8")
        stripes(m, C("#8a4ad8"), C("#ff8a3d"), 0.78, topz, 0.22, 0.19, 5)
        for sx in (-1, 1):  # bell bottoms
            m.cyl(C("#3f6fb0"), sx * 0.1, 0.13 * sx, 0.14, 0.08, 0.0, 0.3, n=6, top=False)
        m.blob(C("#2a2420"), (0, 0.24, hz + 0.0), 0.2, 0.01, 0.045, n=6, rings=2)  # round shades band
    elif variant == "hippie_vest_beads":
        topz, lean, hz = person(m, top="#e8d9a8", bottom="#a78a52", skin=2, hair="#3a2a1e", style="long", hatkind="flowers", hatcol="#ffffff",
                                stride=0.1, sleeve="#e8d9a8")
        m.cyl(C("#7a4a2a"), 0, 0, 0.235, 0.2, 0.95, 1.28, n=6, top=False)  # fringed vest
        for i in range(5):
            m.blob(C(("#ff6fa5", "#ffd23f", "#3fc1c9", "#8a4ad8", "#ff8a3d")[i]), (-0.12 + 0.06 * i, 0.22, 1.12), 0.035, 0.035, 0.035, n=4, rings=2)
        m.tube(C("#7a4a2a"), (0.28, 0.02, 0.95), (0.3, 0.12, 0.2), 0.02, n=3)
    elif variant == "punk_red_mohawk":
        topz, lean, hz = person(m, top="#17181c", bottom="#7a1f2a", skin=0, hair="#17181c", style="mohawk:#d3202e", stride=0.12,
                                sleeve="#17181c", shoe="#17181c")
        for i in range(4):
            m.box(C("#c9ccd2"), -0.2 + i * 0.1, -0.15 + i * 0.1, 0.22, 0.25, 1.2, 1.25)  # studs
        m.box(C("#c9ccd2"), -0.3, -0.24, 0.0, 0.08, 1.25, 1.3)
    elif variant == "punk_green_plaid":
        topz, lean, hz = person(m, top="#2a8a4a", bottom="#17181c", skin=1, hair="#17181c", style="mohawk:#7fe03f", stride=0.14,
                                sleeve="#2a8a4a", shoe="#d9d9d4")
        stripes(m, C("#2a8a4a"), C("#17181c"), 0.78, topz, 0.22, 0.19, 5)
        m.tube(C("#c8242c"), (0.28, 0.02, 1.05), (0.28, 0.3, 0.7), 0.045, n=4, caps=False)
        for sx in (-1, 1):
            m.cyl(C("#17181c"), sx * 0.1, 0.14 * sx - 0.01, 0.1, 0.085, 0.0, 0.3, n=6, top=False)  # tall boots
    elif variant == "punk_with_dog":
        topz, lean, hz = person(m, top="#17181c", bottom="#c8242c", skin=0, hair="#17181c", style="mohawk:#ff3fa5", stride=0.1,
                                sleeve="#17181c", shoe="#17181c")
        for i in range(3):
            m.box(C("#c9ccd2"), -0.12 + i * 0.12, -0.08 + i * 0.12, 0.22, 0.25, 1.2, 1.25)
        _dog(m, 0.85, 0.7, C("#2a2420"))
        m.tube(C("#d3202e"), (-0.28, 0.12, 0.85), (0.8, 0.45, 0.5), 0.012, n=3)
    return m.parts()


BOHEMIANS = ["hippie_flower_dress", "hippie_tie_dye", "hippie_vest_beads", "punk_red_mohawk", "punk_green_plaid", "punk_with_dog"]


# ====================================================================================================
# Tourists (Old Port, Old Montreal)
# ====================================================================================================
def build_tourist(variant: str) -> list:
    m = Model()
    if variant == "tourist_camera":
        topz, lean, hz = person(m, top="#ff6fa5", bottom="#d9c9a2", skin=0, hair="#6b4426", hatkind="sunhat", hatcol="#e8d9a8",
                                hat2="#3fc1c9", stride=0.1, bare_from=0.42, shoe="#f4f1e6")
        for (x, z) in ((-0.1, 1.1), (0.12, 0.95), (0.0, 1.2), (0.15, 1.15)):  # Hawaiian shirt dots
            m.blob(C("#fff2f2"), (x, 0.2, z), 0.04, 0.02, 0.04, n=4, rings=2)
        m.box(C("#2b2d33"), -0.12, 0.12, 0.2, 0.3, 1.02, 1.18)  # camera on the chest
        m.box(C("#2b2d33"), -0.05, 0.05, 0.3, 0.36, 1.06, 1.14)
    elif variant == "tourist_backpack_map":
        topz, lean, hz = person(m, top="#3f7fd8", bottom="#7a6a52", skin=2, hair="#1f1a17", hatkind="cap", hatcol="#d3202e",
                                stride=0.1, bare_from=0.4, shoe="#f4f1e6", arms="none", sleeve="#3f7fd8")
        m.box(C("#e07a2e"), -0.22, 0.22, -0.4, -0.2, 0.85, 1.4)  # big backpack
        m.box(C("#b85a1c"), -0.15, 0.15, -0.46, -0.4, 0.95, 1.2)
        m.box(C("#f4f1e6"), -0.22, 0.22, 0.32, 0.36, 0.88, 1.2)  # map held open
        m.box(C("#e8c15a"), -0.1, 0.0, 0.325, 0.365, 0.9, 1.1)
        m.box(C("#5a9ad8"), 0.02, 0.18, 0.325, 0.365, 1.0, 1.15)
        for sx in (-1, 1):
            m.tube(C("#3f7fd8"), (sx * 0.26, 0, topz - 0.08), (sx * 0.22, 0.3, 1.02), 0.06, n=4, caps=False)
            m.blob(C(SKINS[2]), (sx * 0.22, 0.32, 1.02), 0.055, n=5, rings=2)
    elif variant == "tourist_selfie":
        topz, lean, hz = person(m, top="#f4c430", bottom="#2f5a9a", skin=1, hair="#2a1d17", style="long", hatkind="visor", hatcol="#ff6fa5",
                                stride=0.08, sleeve="#f4c430", arms="none")
        m.tube(C("#f4c430"), (-0.26, 0, topz - 0.08), (-0.28, 0.08, 0.85), 0.06, n=4, caps=False)
        m.tube(C("#f4c430"), (0.26, 0, topz - 0.08), (0.4, 0.35, topz + 0.35), 0.06, n=4, caps=False)
        m.blob(C(SKINS[1]), (0.4, 0.36, topz + 0.38), 0.055, n=5, rings=2)
        m.tube(C("#2a2420"), (0.4, 0.36, topz + 0.4), (0.38, 0.65, topz + 0.5), 0.015, n=3)  # selfie stick
        m.box(C("#2b2d33"), 0.28, 0.5, 0.64, 0.68, topz + 0.45, topz + 0.68)  # phone
    elif variant == "tourist_fanny_pack":
        topz, lean, hz = person(m, top="#e8e0d0", bottom="#8a9a6a", skin=0, hair="#d9d9d6", hatkind="visor", hatcol="#3f9d5a",
                                stride=0.1, bare_from=0.45, shoe="#f4f1e6", sleeve="#e8e0d0")
        m.box(C("#2f5a9a"), -0.16, 0.16, 0.19, 0.33, 0.8, 0.98)  # fanny pack
        m.cyl(C("#2f5a9a"), 0, 0, 0.225, 0.225, 0.84, 0.92, n=6, top=False)
        m.box(C("#2b2d33"), 0.12, 0.3, 0.3, 0.38, 1.0, 1.1)  # camera in hand
    elif variant == "tourist_family_kid":
        topz, lean, hz = person(m, top="#d3202e", bottom="#2f4f7a", skin=0, hair="#4a3426", hatkind="sunhat", hatcol="#f4f1e6", stride=0.1)
        s = _Shift(Scaled(m, 0.62), 0.7, 0.05)
        _kid_person(s, top="#3fc1c9", bottom="#2f5a9a", hat="none", hair="#6b4426")
        m.tube(C("#d3202e"), (0.26, 0.05, 1.05), (0.55, 0.2, 0.62), 0.055, n=4, caps=False)
    elif variant == "tour_guide_flag":
        topz, lean, hz = person(m, top="#2f9aa0", bottom="#33384a", skin=1, hair="#2a1d17", style="bun", hatkind="cap", hatcol="#fff2f2",
                                stride=0.1, sleeve="#2f9aa0", arms="none")
        m.tube(C("#2a2420"), (0.35, 0.05, 0.05), (0.35, 0.05, 2.5), 0.02, n=4)  # flag pole
        m.box(C("#e84a5f"), 0.35, 0.37, 0.05, 0.75, 2.05, 2.45)
        m.box(C("#f4f1e6"), 0.35, 0.37, 0.3, 0.5, 2.15, 2.35)
        m.tube(C("#2f9aa0"), (0.26, 0, topz - 0.08), (0.34, 0.1, 1.2), 0.06, n=4, caps=False)
        m.tube(C("#2f9aa0"), (-0.26, 0, topz - 0.08), (-0.4, 0.2, topz + 0.2), 0.06, n=4, caps=False)  # waving
        m.blob(C(SKINS[1]), (0.34, 0.1, 1.2), 0.055, n=5, rings=2)
        m.blob(C(SKINS[1]), (-0.4, 0.2, topz + 0.24), 0.055, n=5, rings=2)
    return m.parts()


TOURISTS = ["tourist_camera", "tourist_backpack_map", "tourist_selfie", "tourist_fanny_pack", "tourist_family_kid", "tour_guide_flag"]


# ====================================================================================================
# Asset types
# ====================================================================================================
class _Crowd(AssetType):
    layer = "people"
    kind = "instanced"
    geometry = "point"
    guide_radius = 0.6
    tolerance = 0.2
    angular = 1.2
    params = placement_params()
    builder = None

    def build(self, params, variant, rng):
        return self.builder(self.variant_names[variant % len(self.variant_names)])

    def put(self, out, x, y, ang, variant, sid):
        out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"angle": round(ang % 360, 1), "variant": variant}, sid, self.name))


class Busker(_Crowd):
    name = "busker"
    guide_color = "#d9822b"
    variant_names = ["djembe_sitting", "djembe_sitting_teal", "conga_standing", "tam_tam_dancer", "guitarist", "violinist", "bongo_sitting"]
    variant_count = len(variant_names)
    builder = staticmethod(build_busker)

    def generate(self, shapes_by_asset, seed):
        return place_buskers(self, shapes_by_asset, seed)


class Hasidic(_Crowd):
    name = "hasidic"
    guide_color = "#2b2d33"
    variant_names = HASIDIC
    variant_count = len(HASIDIC)
    builder = staticmethod(build_hasidic)

    def generate(self, shapes_by_asset, seed):
        w = [("man_black_coat", 5), ("man_grey_coat", 3), ("man_navy_coat", 2), ("woman_navy", 2), ("woman_burgundy", 2), ("woman_grey", 2),
             ("woman_with_stroller", 2), ("boy_kippah", 2), ("girl_long_skirt", 2), ("father_and_son", 2)]
        return sidewalk_people(self, shapes_by_asset, seed, "outremont_hasidic", w, DENSITY_HASIDIC)


class FrenchPlateau(_Crowd):
    name = "french_plateau"
    guide_color = "#24365f"
    variant_names = FRENCH
    variant_count = len(FRENCH)
    builder = staticmethod(build_french)

    def generate(self, shapes_by_asset, seed):
        w = [("marin_man_baguette", 4), ("marin_woman_baguette", 4), ("trench_man_baguette", 3), ("woman_red_beret_baguette", 3)]
        return sidewalk_people(self, shapes_by_asset, seed, "plateau", w, DENSITY_PLATEAU)


class Bohemian(_Crowd):
    name = "bohemian"
    guide_color = "#7fe03f"
    variant_names = BOHEMIANS
    variant_count = len(BOHEMIANS)
    builder = staticmethod(build_bohemian)

    def generate(self, shapes_by_asset, seed):
        return place_bohemians(self, shapes_by_asset, seed)


class Tourist(_Crowd):
    name = "tourist"
    guide_color = "#ff6fa5"
    variant_names = TOURISTS
    variant_count = len(TOURISTS)
    builder = staticmethod(build_tourist)

    def generate(self, shapes_by_asset, seed):
        return place_tourists(self, shapes_by_asset, seed)


# ====================================================================================================
# Placement
# ====================================================================================================
DENSITY_HASIDIC = {"primary": 3.5, "secondary": 3.5, "tertiary": 3.0, "residential": 2.4, "living_street": 2.0, "unclassified": 2.0}
DENSITY_PLATEAU = {"primary": 3.0, "secondary": 3.2, "tertiary": 3.0, "residential": 2.0, "living_street": 2.0, "unclassified": 1.5}
DENSITY_TOURIST = {"primary": 3.5, "secondary": 5.0, "tertiary": 6.0, "residential": 5.0, "living_street": 6.0, "unclassified": 4.0}

_FREE: tuple | None = None


def free_for(ctx, by_asset):
    global _FREE
    if _FREE is None or _FREE[0] is not by_asset:
        _FREE = (by_asset, Free(ctx, by_asset))
    return _FREE[1]


def _pieces(line, zone_poly):
    g = line.intersection(zone_poly)
    for part in getattr(g, "geoms", [g]):
        if part.geom_type == "LineString" and part.length > 4:
            yield part


class Spot:
    """Collision bookkeeping of one generate() run: never two people within `gap` m, never in a building."""

    def __init__(self, ctx, typ, out, gap=1.2):
        self.ctx, self.typ, self.out, self.gap, self.taken = ctx, typ, out, gap, []

    def __call__(self, x, y, ang, variant, sid):
        if self.ctx.in_building(x, y) or self.ctx.near((x, y), self.taken, self.gap):
            return False
        self.taken.append((x, y))
        self.typ.put(self.out, x, y, ang, variant, sid)
        return True


def sidewalk_people(typ, by_asset, seed, zone_name, weights, density, mix=None):
    """Walkers on both sidewalks of the streets inside the zone, in both directions."""
    ctx = context(by_asset, seed)
    free = free_for(ctx, by_asset)  # a walker never stands on the carriageway of a cross street, nor in water
    zpoly = zone(zone_name)
    out: list[Shape] = []
    put = Spot(ctx, typ, out)
    from shapely.prepared import prep
    pz = prep(zpoly)
    for shape, line, hw, w in ctx.roads:
        if not pz.intersects(line):
            continue
        for k, piece in enumerate(_pieces(line, zpoly)):
            rng = make_rng(seed, typ.name, shape.id, k)
            n = int(piece.length / 100 * density.get(hw, 1.0) + rng.random())
            for i in range(n):
                d = rng.uniform(2, max(3, piece.length - 2))
                side = rng.choice((1, -1))
                x, y, tx, ty = along(piece, d, side * (w / 2 + 0.9 + rng.uniform(0, 1.0)))
                sgn = rng.choice((1, -1))
                if not free(x, y):
                    continue
                put(x, y, heading(tx * sgn, ty * sgn) + rng.uniform(-6, 6), pick_weighted(rng, weights), f"gen/{typ.name}/{shape.id}/{k}/{i}")
    return out


def _has_data(ctx, x: float, y: float, radius: float = 80.0) -> bool:
    """A fixed anchor (Tam-Tams, Bâtiment 7...) only gets its crowd when the imported data reaches it (a road nearby):
    an area or tile that merely lies around the anchor must not invent people where it has no streets."""
    p = Point(x, y)
    if any(line.distance(p) <= radius for _, line, _, _ in ctx.roads):
        return True
    # the belvédères sit on the mountain's footpaths, which are not carriageways (ctx.roads): count them too
    return any(r.kind == "polyline" and LineString(r.rings[0]).distance(p) <= radius for r in ctx.by_asset.get("road", []))


def place_buskers(typ, by_asset, seed):
    ctx = context(by_asset, seed)
    free = free_for(ctx, by_asset)
    out: list[Shape] = []
    put = Spot(ctx, typ, out, gap=0.9)
    # Tam-Tams: a drum circle, then dancers inside it
    cx, cy = anchor("tam_tams")
    rng = make_rng(seed, "tamtams")
    if _has_data(ctx, cx, cy):
        for i in range(18):
            a = 2 * math.pi * i / 18 + rng.uniform(-0.12, 0.12)
            r = rng.uniform(5.5, 9.5)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            if not free(x, y):
                continue
            v = pick_weighted(rng, BUSKERS_TAM_TAMS[:3] + [BUSKERS_TAM_TAMS[4]])
            put(x, y, heading(cx - x, cy - y) + rng.uniform(-15, 15), v, f"gen/busker/tamtam/{i}")
        for i in range(6):
            a, r = rng.uniform(0, 2 * math.pi), rng.uniform(0.5, 3.5)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            if free(x, y):
                put(x, y, rng.uniform(0, 360), "tam_tam_dancer", f"gen/busker/tamtam/d{i}")
    # belvédères: a violinist and a guitarist
    for name, vs in (("belvedere_kondiaronk", ("violinist", "guitarist", "bongo_sitting")), ("belvedere_camillien_houde", ("violinist", "guitarist"))):
        bx, by = anchor(name)
        if not _has_data(ctx, bx, by):
            continue
        rng = make_rng(seed, "belvedere", name)
        for i, v in enumerate(vs):
            for _ in range(20):  # the lookout is a terrace among trees and paths: retry until a spot is free
                x, y = bx + rng.uniform(-9, 9), by + rng.uniform(-9, 9)
                if free(x, y):
                    put(x, y, rng.uniform(0, 360), v, f"gen/busker/{name}/{i}")
                    break
    # park paths: the odd guitarist, violinist or bongo player
    park = zone("mont_royal_park")
    from shapely.prepared import prep
    pp = prep(park)
    for r in sorted(by_asset.get("road", []), key=lambda s: s.id):
        if r.kind != "polyline" or r.params.get("highway") not in ("footway", "path", "pedestrian", "cycleway"):
            continue
        line = LineString(r.rings[0])
        if line.length < 30 or not pp.intersects(line):
            continue
        rng = make_rng(seed, "busker-path", r.id)
        for k, piece in enumerate(_pieces(line, park)):
            for i in range(int(piece.length / 420 + rng.random() * 0.8)):
                d = rng.uniform(5, max(6, piece.length - 5))
                side = rng.choice((1, -1))
                x, y, tx, ty = along(piece, d, side * 1.6)
                put(x, y, heading(-ty * side, tx * side) + rng.uniform(-30, 30), rng.choice(("guitarist", "violinist", "bongo_sitting", "guitarist")),
                    f"gen/busker/{r.id}/{k}/{i}")
    return out


def place_bohemians(typ, by_asset, seed):
    ctx = context(by_asset, seed)
    free = free_for(ctx, by_asset)
    zpoly = zone("batiment_7")
    out: list[Shape] = []
    put = Spot(ctx, typ, out, gap=0.9)
    ax, ay = anchor("batiment_7")
    if not _has_data(ctx, ax, ay, 120):
        return out
    # open ground within a stone's throw of Bâtiment 7 (the building itself, or the anchor if the footprint is not in this tile)
    near = [p for _, s, p in ctx.buildings if not p.is_empty and p.centroid.distance(Point(ax, ay)) < 70 and p.area > 800]
    base = Point(ax, ay).buffer(25)
    if near:
        from shapely.ops import unary_union
        base = unary_union(near).buffer(22)
    area = base.intersection(zpoly)
    if area.is_empty:
        return out
    rng = make_rng(seed, "bohemian")
    for c in range(11):
        spots = scatter(area, free, rng, 1, tries=60, taken=put.taken)
        if not spots:
            continue
        x0, y0 = spots[0]
        n = rng.choice((2, 2, 3))
        for i in range(n):
            a = 2 * math.pi * i / n + rng.uniform(-0.4, 0.4)
            x, y = x0 + 1.4 * math.cos(a), y0 + 1.4 * math.sin(a)
            if free(x, y):
                put(x, y, heading(x0 - x, y0 - y) + rng.uniform(-20, 20), pick_weighted(rng, [(v, 1) for v in BOHEMIANS]), f"gen/bohemian/{c}/{i}")
    # sidewalk hangers
    for shape, line, hw, w in ctx.roads:
        if not zpoly.intersects(line):
            continue
        for k, piece in enumerate(_pieces(line, zpoly)):
            rg = make_rng(seed, "bohemian-street", shape.id, k)
            for i in range(int(piece.length / 100 * 1.6 + rg.random())):
                x, y, tx, ty = along(piece, rg.uniform(2, max(3, piece.length - 2)), rg.choice((1, -1)) * (w / 2 + 1.2))
                s = rg.choice((1, -1))
                put(x, y, heading(tx * s, ty * s), pick_weighted(rg, [(v, 1) for v in BOHEMIANS]), f"gen/bohemian/{shape.id}/{k}/{i}")
    return out


def place_tourists(typ, by_asset, seed):
    out = sidewalk_people(typ, by_asset, seed, "vieux_montreal", [(v, 1) for v in TOURISTS], DENSITY_TOURIST)
    ctx = context(by_asset, seed)
    free = free_for(ctx, by_asset)
    put = Spot(ctx, typ, out, gap=1.0)
    put.taken = [(s.rings[0][0][0], s.rings[0][0][1]) for s in out]
    for name, n, radius in (("place_jacques_cartier", 12, 20), ("place_d_armes", 6, 14), ("basilique_notre_dame", 8, 14), ("vieux_port_horloge", 10, 35)):
        ax, ay = anchor(name)
        if not _has_data(ctx, ax, ay):
            continue
        rng = make_rng(seed, "tourist-spot", name)
        for i in range(n):
            for _ in range(20):
                a, r = rng.uniform(0, 2 * math.pi), radius * math.sqrt(rng.random())
                x, y = ax + r * math.cos(a), ay + r * math.sin(a)
                if free(x, y) and put(x, y, heading(ax - x, ay - y) + rng.uniform(-90, 90), rng.choice(TOURISTS), f"gen/tourist/{name}/{i}"):
                    break
    return out
