"""Farmland: crop rows, orchard and vine rows, hay bales and greenhouses.

The ground (`ground.py`) paints `landuse=farmland|orchard|vineyard|greenhouse_horticulture|farmyard` in earthy tones; this module
puts the plants on it, all as instanced props (so a field costs a few thousand tiny instances, not geometry):

* `CropRow`: a *bed* of six parallel rows, 13 m wide and 24 m long, in 9 named crops (green vegetables, wheat, corn, soy,
  potato, lavender, plowed furrows, stubble, vine). `generate()` lays beds in a lattice rotated to the long side of each field,
  one crop per field (from `crop=*` when OSM says, else hashed from the field), leaving a headland and keeping off roads and buildings.
* `OrchardTree`: apple, pear, cherry (blossom) and plum trees on a regular grid.
* `HayBale`: round bales (golden, white-wrapped) and square stacks on a few fields.
* `Greenhouse`: `building=greenhouse` footprints as footprint assets (glass gable roof with ribs), and tunnel rows inside
  `landuse=greenhouse_horticulture` (`GreenhouseRow`).
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Polygon

from ..mesh import Model, extrude_geom
from ..palette import hex_color, shade
from ..trim import extrude_geom_nb
from . import scatter
from .base import AssetType, Param, Part, Shape
from .building import Builder, footprint_polygon
from .forest import lobe
from .ground import CLEARINGS

C = hex_color
BED_W, BED_L, ROWS = 13.2, 24.0, 6

# name, ridge color, top color, height (m), ridge half-width (m), kind
CROPS = [
    ("green_vegetables", "#3f9a48", "#7bd060", 0.55, 0.62, "ridge"),
    ("wheat", "#c79a35", "#f0cf62", 0.75, 0.95, "block"),
    ("corn", "#2f8a3a", "#58b84e", 1.9, 0.5, "block"),
    ("soy", "#5fae4a", "#98dc66", 0.65, 0.85, "block"),
    ("potato", "#2f7f3c", "#e8e0f0", 0.5, 0.7, "ridge"),
    ("lavender", "#6a4f9a", "#a98bdc", 0.6, 0.6, "ridge"),
    ("plowed", "#6a4528", "#8a5f38", 0.38, 0.8, "ridge"),
    ("stubble", "#e0c878", "#f4e4a4", 0.3, 1.05, "block"),
    ("vine", "#3f7f2e", "#7ec04a", 1.6, 0.5, "vine"),
]
CROP_NAMES = [c[0] for c in CROPS]
CROP_TAGS = {"wheat": "wheat", "barley": "wheat", "oat": "wheat", "rye": "wheat", "corn": "corn", "maize": "corn",
             "soybeans": "soy", "soy": "soy", "potatoes": "potato", "potato": "potato", "lavender": "lavender",
             "vegetables": "green_vegetables", "strawberry": "green_vegetables", "hay": "stubble", "grass": "stubble"}
CROP_WEIGHTS = [("green_vegetables", 14), ("wheat", 22), ("corn", 22), ("soy", 20), ("potato", 8), ("lavender", 2),
                ("plowed", 8), ("stubble", 8)]


def _rot(pts, ang):
    c, s = math.cos(ang), math.sin(ang)
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


class CropRow(AssetType):
    name = "crop_row"
    layer = "farmland"
    kind = "instanced"
    geometry = "point"
    guide_color = "#b9a04a"
    guide_radius = 3.0
    tolerance = 0.3
    angular = 1.4
    variant_names = CROP_NAMES
    variant_count = len(CROPS)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg): the rows run along +Y", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return []  # invented by generate() over landuse=farmland / vineyard polygons

    def build(self, params, variant, rng):
        _, c_side, c_top, h, hw, kind = CROPS[variant % len(CROPS)]
        m = Model()
        side, top = C(c_side), C(c_top)
        pitch = BED_W / ROWS
        for i in range(ROWS):
            x = (i - (ROWS - 1) / 2) * pitch
            L = BED_L / 2 * rng.uniform(0.9, 1.0)
            tone = rng.uniform(0.95, 1.05)
            if kind == "vine":  # a hedge-like wall of leaves on a trellis, posts every 8 m
                m.box(shade(side, tone), x - 0.42, x + 0.42, -L, L, 0.35, h)
                m.box(shade(top, tone), x - 0.3, x + 0.3, -L, L, h, h + 0.08)
                for y in (-L, 0.0, L):
                    m.box(C("#6a5238"), x - 0.06, x + 0.06, y - 0.06, y + 0.06, 0.0, h + 0.2)
                continue
            if kind == "block":  # a flat-topped lump of crop
                m.solid(shade(side, tone), [(x - hw, -L, 0), (x + hw, -L, 0), (x + hw * 0.7, -L, h), (x - hw * 0.7, -L, h),
                                            (x - hw, L, 0), (x + hw, L, 0), (x + hw * 0.7, L, h), (x - hw * 0.7, L, h)],
                        [[0, 1, 2, 3], [4, 5, 6, 7], [0, 3, 7, 4], [1, 2, 6, 5], [3, 2, 6, 7]])
                m.box(shade(top, tone), x - hw * 0.7, x + hw * 0.7, -L, L, h, h + 0.02)
            else:  # a triangular ridge
                m.prism(shade(side, tone), [(x - hw, 0.0), (x + hw, 0.0), (x + hw * 0.25, h), (x - hw * 0.25, h)], -L, L)
                m.box(shade(top, tone), x - hw * 0.25, x + hw * 0.25, -L, L, h, h + 0.02)
        if CROP_NAMES[variant] == "potato":  # white flowers: a dotted line on every ridge
            for i in range(ROWS):
                x = (i - (ROWS - 1) / 2) * pitch
                for y in (-8, -2, 4, 10):
                    m.box(C("#f4f0fa"), x - 0.2, x + 0.2, y, y + 0.5, 0.5, 0.6)
        return m.parts()

    # ---- placement -------------------------------------------------------------------------
    def generate(self, shapes_by_asset, seed):
        fields = scatter.ground_polys(shapes_by_asset, {"farmland", "vineyard"})
        if not fields:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=3.5, path_pad=3.0, building_pad=6.0, water=True, water_pad=4.0,
                                       clearings=CLEARINGS - {"farmland", "vineyard", "meadow", "grass", "scrub"})
        out = []
        for g, poly in fields:
            if poly.area < 1500:
                continue
            crop = self.crop_for(g, seed)
            ang = scatter.long_axis_angle(poly)
            for (x, y), tag in rotated_grid(poly, ang, BED_W, BED_L, inset=4.0, avoid=avoid, offset=0.0):
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]],
                                 {"variant": crop, "angle": round((ang - 90) % 360, 1)}, f"scatter/crop/{g.id}/{tag}", self.name))
        return out

    @staticmethod
    def crop_for(g, seed) -> str:
        if g.params.get("landuse") == "vineyard":
            return "vine"
        for k in ("crop", "produce"):
            v = (g.tags.get(k) or "").split(";")[0].strip().lower()
            if v in CROP_TAGS:
                return CROP_TAGS[v]
        h = int.from_bytes(__import__("hashlib").sha1(f"{seed}:{g.id}".encode()).digest()[:4], "big")
        tot = sum(w for _, w in CROP_WEIGHTS)
        t = h % tot
        for name, w in CROP_WEIGHTS:
            if t < w:
                return name
            t -= w
        return "wheat"


def rotated_grid(poly, ang_deg, du, dv, inset=3.0, avoid=None, offset=0.0, jitter=0.0, seed_key=0):
    """Cell centers of a lattice (spacing `du` across, `dv` along `ang_deg`, anchored at the polygon's own minimum rotated
    rectangle, so tiles agree) inside `poly` shrunk by `inset` and off `avoid`, restricted to the scatter clip.
    Yields ((x, y), "i_j")."""
    inner = poly.buffer(-inset) if inset else poly
    if inner.is_empty:
        return
    a = math.radians(ang_deg)
    ca, sa = math.cos(a), math.sin(a)
    # frame: u across the rows (angle+90 deg), v along them (angle): rows run along `ang_deg`
    ctr = poly.centroid
    pts = np.asarray(inner.convex_hull.exterior.coords)
    px, py = pts[:, 0] - ctr.x, pts[:, 1] - ctr.y
    along, across = px * ca + py * sa, -px * sa + py * ca
    i0, i1 = math.floor(across.min() / du) - 1, math.ceil(across.max() / du) + 1
    j0, j1 = math.floor(along.min() / dv) - 1, math.ceil(along.max() / dv) + 1
    if (i1 - i0) * (j1 - j0) > 250000:
        return
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
    ii, jj = ii.ravel(), jj.ravel()
    u, v = (ii + 0.5) * du + offset, (jj + 0.5) * dv
    xs, ys = ctr.x + v * ca - u * sa, ctr.y + v * sa + u * ca
    clip = scatter.current_clip()
    if clip is not None:
        k = (xs >= clip[0]) & (xs < clip[2]) & (ys >= clip[1]) & (ys < clip[3])
        xs, ys, ii, jj = xs[k], ys[k], ii[k], jj[k]
    k = shapely.contains_xy(inner, xs, ys)
    if avoid is not None and k.any():
        k &= ~shapely.contains_xy(avoid, xs, ys)
    for x, y, i, j in zip(xs[k], ys[k], ii[k], jj[k]):
        yield (float(x), float(y)), f"{int(i)}_{int(j)}"


# ---- orchards --------------------------------------------------------------------------------
ORCHARD = [("apple_green", "#2f7a3a", "#4fae4e", "#8ddb5e"), ("apple_blossom", "#c0698a", "#f0a4c0", "#fbd0e0"),
           ("pear", "#3a8a44", "#68c455", "#a4e464"), ("plum_purple", "#4f3f7a", "#7e62b8", "#a98bdc")]


class OrchardTree(AssetType):
    name = "orchard_tree"
    layer = "farmland"
    kind = "instanced"
    geometry = "point"
    guide_color = "#7bc460"
    guide_radius = 1.5
    tolerance = 0.4
    angular = 1.3
    variant_names = [o[0] for o in ORCHARD]
    variant_count = len(ORCHARD)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(0.9, 1.15), from_osm=True, placement=True),
    ]

    def build(self, params, variant, rng):
        _, under, side, top = ORCHARD[variant % len(ORCHARD)]
        m = Model()
        m.cyl(C("#7a4b2c"), 0, 0, 0.3, 0.2, 0, 1.5, n=5, top=False)
        lobe(m, (0, 0, 2.5), 1.9, 1.5, C(under), C(side), C(top), n=7)
        lobe(m, (0.9, 0.4, 2.2), 1.1, 0.9, C(under), C(side), C(top), n=6, rot=0.4)
        lobe(m, (-0.8, -0.5, 2.3), 1.0, 0.8, C(under), C(side), C(top), n=6, rot=0.9)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        fields = scatter.ground_polys(shapes_by_asset, {"orchard"})
        if not fields:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=2.5, path_pad=2.0, building_pad=4.0, water=True, water_pad=2.0)
        out = []
        for g, poly in fields:
            ang = scatter.long_axis_angle(poly)
            var = ORCHARD[sum(map(ord, g.id)) % len(ORCHARD)][0]
            if "plum" in (g.tags.get("trees") or "") or g.tags.get("produce") == "plums":
                var = "plum_purple"
            elif g.tags.get("produce") in ("pears", "pear"):
                var = "pear"
            for (x, y), tag in rotated_grid(poly, ang, 5.5, 5.0, inset=2.0, avoid=avoid):
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"variant": var, "angle": float(int(abs(x * 7 + y * 3)) % 360)},
                                 f"scatter/orchard/{g.id}/{tag}", self.name))
        return out


# ---- hay bales -------------------------------------------------------------------------------
BALES = ["round_bale_gold", "round_bale_wrapped_white", "round_bale_wrapped_green", "square_stack"]


class HayBale(AssetType):
    name = "hay_bale"
    layer = "farmland"
    kind = "instanced"
    geometry = "point"
    guide_color = "#e0c060"
    guide_radius = 1.2
    tolerance = 0.3
    angular = 1.2
    variant_names = BALES
    variant_count = len(BALES)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def build(self, params, variant, rng):
        m = Model()
        if variant == 3:  # three square bales stacked 2 + 1
            col = C("#e2c260")
            for x in (-0.75, 0.75):
                m.box(col, x - 0.7, x + 0.7, -0.6, 0.6, 0.0, 0.7)
            m.box(shade(col, 1.05), -0.7, 0.7, -0.6, 0.6, 0.7, 1.4)
            m.box(C("#9a7a3a"), -1.46, 1.46, -0.04, 0.04, 0.25, 0.3)
            return m.parts()
        col = [C("#e2c260"), C("#f4f1e6"), C("#6fb04a")][variant]
        r = 0.95
        m.cyl(col, 0, 0, r, r, r * 0.0, r * 0.0 + 1.2, n=10)  # standing on its flat side: a squat drum
        m.cyl(shade(col, 0.92), 0, 0, r * 0.35, r * 0.35, 1.2, 1.24, n=6)
        for z in (0.35, 0.8):
            m.cyl(shade(col, 0.88), 0, 0, r * 1.01, r * 1.01, z, z + 0.04, n=10)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        fields = scatter.ground_polys(shapes_by_asset, {"farmland"})
        if not fields:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=3.0, path_pad=3.0, building_pad=5.0, water=True, water_pad=3.0)
        out = []
        for g, poly in fields:
            if CropRow.crop_for(g, seed) not in ("stubble",) or poly.area < 4000:
                continue
            ang = scatter.long_axis_angle(poly)
            for (x, y), tag in rotated_grid(poly, ang, 9.0, 24.0, inset=5.0, avoid=avoid):
                h = scatter.hash01(int(x * 10), int(y * 10), 77)
                if h > 0.55:
                    continue
                var = "round_bale_gold" if h < 0.25 else ("round_bale_wrapped_white" if h < 0.38 else ("round_bale_wrapped_green" if h < 0.46 else "square_stack"))
                out.append(Shape("point", [[(round(x + (h - 0.3) * 6, 2), round(y, 2))]], {"variant": var, "angle": round(float(h) * 720, 1)},
                                 f"scatter/bale/{g.id}/{tag}", self.name))
        return out


# ---- greenhouses -----------------------------------------------------------------------------
class Greenhouse(AssetType):
    """`building=greenhouse` (and `building=farm_auxiliary`-sized glass sheds): a glass box under a ribbed gable roof."""

    name = "greenhouse"
    layer = "farmland"
    kind = "footprint"
    geometry = "polygon"
    guide_color = "#bfe4e4"
    variant_names = ["glass_gable", "poly_tunnel", "glass_gable_blue"]
    variant_count = 3
    sample_scale = 1.5
    params = [Param("height", float, 4.0, "Eave height (m)", range=(3.0, 5.0), from_osm=True)]

    def overpass(self):
        return ['way["building"="greenhouse"]', 'way["landuse"="greenhouse_horticulture"]']

    def match(self, tags):
        return tags.get("building") == "greenhouse"

    def osm_params(self, tags):
        return {}

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        return [s for s in out if Polygon(s.rings[0]).area > 12]

    def build(self, params, variant, rng):
        poly = footprint_polygon(params)
        r = poly.minimum_rotated_rectangle
        if r.geom_type != "Polygon":
            r = poly.envelope
        c = list(r.exterior.coords)[:4]
        e0, e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1]), (c[2][0] - c[1][0], c[2][1] - c[1][1])
        long_e, short_e = (e0, e1) if math.hypot(*e0) >= math.hypot(*e1) else (e1, e0)
        L, W = math.hypot(*long_e), math.hypot(*short_e)
        t = (long_e[0] / L, long_e[1] / L)
        n = (-t[1], t[0])
        cx, cy = r.centroid.x, r.centroid.y
        h = float(params.get("height") or 4.0)
        h = min(h, max(2.2, W * 0.4))
        b = Builder()
        o = (cx, cy)
        glass = C(["#bfe6ea", "#e8f1f2", "#b4dcf0"][variant])
        frame = C(["#eef2f2", "#9aa3a8", "#2f6fb8"][variant])
        # low plinth, glass walls, then a gable roof running along the long side
        b.box(o, t, n, -L / 2, L / 2, -W / 2, W / 2, 0.0, 0.5, shade(C("#b4b0a4"), 1.0), skip=("top",))
        b.box(o, t, n, -L / 2 + 0.05, L / 2 - 0.05, -W / 2 + 0.05, W / 2 - 0.05, 0.5, h, glass, skip=("top",))
        if variant == 1:  # poly tunnel: a half-round hoop roof
            k = 7
            prof = [(math.cos(math.pi * i / k) * W / 2, h + math.sin(math.pi * i / k) * W * 0.28) for i in range(k + 1)]
            for i in range(k):
                self.strip(b, o, t, n, L, prof[i], prof[i + 1], glass)
            for q in range(max(2, int(L / 5.0)) + 1):  # hoops
                s = -L / 2 + q * L / max(2, int(L / 5.0))
                for i in range(k):
                    self.strip(b, o, t, n, 0.12, prof[i], prof[i + 1], frame, at=s)
            ridge = h + W * 0.28
        else:
            ridge = h + W * 0.28
            self.strip(b, o, t, n, L, (-W / 2, h), (0.0, ridge), glass)
            self.strip(b, o, t, n, L, (0.0, ridge), (W / 2, h), glass)
            for q in range(max(2, int(L / 4.0)) + 1):  # ribs
                s = -L / 2 + q * L / max(2, int(L / 4.0))
                self.strip(b, o, t, n, 0.12, (-W / 2, h), (0.0, ridge), frame, at=s)
                self.strip(b, o, t, n, 0.12, (0.0, ridge), (W / 2, h), frame, at=s)
            b.box(o, t, n, -L / 2, L / 2, -0.06, 0.06, ridge - 0.05, ridge + 0.1, frame)
        for s in (-L / 2, L / 2):  # end gables
            self.gable(b, o, t, n, s, W, h, W * 0.28 if variant != 1 else W * 0.28, glass if variant != 1 else glass)
        return b.parts()

    @staticmethod
    def strip(b, o, t, n, L, p0, p1, color, at=0.0):
        """A roof panel from profile point p0 = (r, z) to p1 along the long axis (length L, centered on `at`); two-sided."""
        def P(s, r, z):
            return (o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z)
        quad = [P(at - L / 2, p0[0], p0[1]), P(at + L / 2, p0[0], p0[1]), P(at + L / 2, p1[0], p1[1]), P(at - L / 2, p1[0], p1[1])]
        r = b._r(color)
        r.poly(quad)
        r.poly(quad[::-1])

    @staticmethod
    def gable(b, o, t, n, s, W, h, rise, color):
        def P(r, z):
            return (o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z)
        r = b._r(color)
        poly = [P(-W / 2, 0.5), P(W / 2, 0.5), P(W / 2, h), P(0.0, h + rise), P(-W / 2, h)]
        r.poly(poly)
        r.poly(poly[::-1])


if __name__ == "__main__":
    from .base import script_main
    script_main(CropRow())
