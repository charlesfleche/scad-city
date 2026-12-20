"""Skyscrapers and tall buildings (OSM height >= 30 m or >= 10 storeys): office / residential / hotel towers.

A tower is a stack of volumes: the mapped `building:part` polygons when they cover the outline
(Place Victoria's podium + tower, BMO's stepped pyramid), else one volume of the outline. Each volume gets a
facade (glass curtain wall with spandrel bands and mullion piers, precast window strips, balcony bands, ribbon
windows), the top one a crown (flat + mechanical penthouse, setback, spire, pyramid, stepped art deco).
Windows are flat quads and the night-lit panes go in the separate lit mesh, so a 50-storey tower stays ~5-9k
triangles. The look (variant) is chosen from the `use` param (office / residential / hotel / institution).
"""

from __future__ import annotations

import json
import math
import re

from shapely.geometry import Polygon
from shapely.geometry import box as sbox
from shapely.geometry.polygon import orient

from .. import palette
from ..mesh import flat_parts
from ..palette import hex_color, shade
from ..trim import extrude_geom_nb
from .base import Param, Part
from .building import BuildingBase, Builder, edge_point, list_edges, mrr_info, parse_height

C = hex_color
VARIANTS = [
    dict(name="office_blue_curtain_wall", use="office", facade="curtain", crown="flat", glass=0),
    dict(name="office_teal_setback_crown", use="office", facade="curtain", crown="setback", glass=1),
    dict(name="office_bronze_spire", use="office", facade="curtain", crown="spire", glass=2),
    dict(name="office_pyramid_crown", use="office", facade="curtain", crown="pyramid", glass=1),
    dict(name="office_precast_grid", use="office", facade="precast", crown="flat", glass=0),
    dict(name="office_art_deco_stepped", use="office", facade="stone", crown="stepped", glass=0),
    dict(name="residential_balcony_bands", use="residential", facade="balcony", crown="flat", glass=0),
    dict(name="residential_midrise_slab", use="residential", facade="slab", crown="flat", glass=1),
    dict(name="hotel_ribbon_windows", use="hotel", facade="ribbon", crown="flat", glass=2),
]
GLASS_SETS = [("#4f7fa6", "#7fb0d4"), ("#3f8f93", "#78c0bd"), ("#8f7a58", "#cdb27c")]  # low, high (sky reflection)
PRECAST = ["#cfc9bc", "#c4bcae", "#d8d2c4", "#bdb6aa"]
BALCONY = ["#e8b04a", "#e0703a", "#5fb0c8", "#a8c85a", "#f0eadc"]
USES = ["hotel", "institution", "office", "residential"]
INSTITUTION = {"hospital", "university", "college", "school", "public", "civic", "government"}


def use_of(tags: dict) -> str:
    b = tags.get("building", "")
    if b in ("apartments", "residential", "dormitory", "house", "condominium"):
        return "residential"
    if b == "hotel" or tags.get("tourism") == "hotel":
        return "hotel"
    if b in INSTITUTION or tags.get("amenity") in INSTITUTION:
        return "institution"
    return "office"


def _hash01(x, y, z):
    h = (int(x * 7) * 73856093 ^ int(y * 7) * 19349663 ^ int(z * 10) * 83492791) & 0xFFFFFF
    return h / 0xFFFFFF


def lit_pane(b, e, s0, s1, z0, z1, r=0.09, frac=0.38):
    """Night-lit pane (deterministic per place) on edge e."""
    o = edge_point(e, 0)
    sm = (s0 + s1) / 2
    if _hash01(o[0] + e.t[0] * sm, o[1] + e.t[1] * sm, z0) >= frac:
        return
    t, n = e.t, e.n
    b.lit.poly([(o[0] + t[0] * s + n[0] * r, o[1] + t[1] * s + n[1] * r, z) for s, z in ((s0, z0), (s1, z0), (s1, z1), (s0, z1))])


def facade_volume(b, poly, z0, z1, floors, kind, st, ground=True):
    """Windows/spandrels/piers/balconies on every wall >= 2.5 m of a volume between z0 and z1."""
    edges = [e for e in list_edges(orient(poly, 1.0)) if e.L >= 2.5]
    if not edges or z1 - z0 < 3:
        return
    floors = max(1, floors)
    fh = (z1 - z0) / floors
    stride = max(1, math.ceil(len(edges) * floors / 900))  # budget: ~900 edge-floors drawn
    fh_d = fh * stride
    nd = max(1, floors // stride)
    pitch = st["pitch"] * max(1.0, math.sqrt(sum(e.L for e in edges) * floors / 3500.0))
    glass, spand, pier = st["glass"], st["spandrel"], st["pier"]
    zb = z0 + (3.0 if ground and z0 < 1 else 0.0)  # leave the lobby band to the ground floor
    for e in edges:
        o = edge_point(e, 0)
        L = e.L
        nb = max(1, int(L / pitch))
        w = L / nb
        if kind in ("curtain", "precast", "stone", "slab"):
            for i in range(1, nb):
                b.quad(o, e.t, e.n, i * w - 0.18, i * w + 0.18, 0.07, zb, z1 - 0.3, pier)
        for f in range(nd):
            za = max(z0 + f * fh_d, zb)
            hh = z0 + (f + 1) * fh_d - za
            if hh < 0.8:
                continue
            if kind == "curtain":
                b.quad(o, e.t, e.n, 0, L, 0.05, za, za + hh * 0.32, spand)
                wz0, wz1 = za + hh * 0.36, za + hh * 0.95
            elif kind in ("precast", "slab", "stone"):
                wz0, wz1 = za + hh * 0.28, za + hh * 0.82
                b.quad(o, e.t, e.n, 0.5, L - 0.5, 0.05, wz0, wz1, glass)
            elif kind == "ribbon":
                b.quad(o, e.t, e.n, 0, L, 0.05, za, za + hh * 0.42, spand)
                wz0, wz1 = za + hh * 0.42, za + hh * 0.9
                b.quad(o, e.t, e.n, 0, L, 0.05, wz0, wz1, glass)
            else:  # balcony
                wz0, wz1 = za + hh * 0.2, za + hh * 0.85
                b.quad(o, e.t, e.n, 0.5, L - 0.5, 0.05, wz0, wz1, glass)
                if L >= 7:
                    s0, s1 = L * 0.12, L * 0.88
                    col = st["balcony"][f % 2 if st["balcony_alt"] else 0]
                    b.box(o, e.t, e.n, s0, s1, 0.0, 1.5, za, za + 0.28, col, skip=("back",))
                    b.quad(o, e.t, e.n, s0, s1, 1.5, za + 0.28, za + 1.25, st["rail"])
            for i in range(nb):
                lit_pane(b, e, i * w + 0.3, (i + 1) * w - 0.3, wz0, wz1)


def pyramid_roof(b, poly, z, rise, color):
    """Fan of triangles from a roof apex over the (roughly convex) outline."""
    c = poly.centroid
    pts = list(orient(poly, 1.0).exterior.coords)[:-1]
    apex = (c.x, c.y, z + rise)
    r = b._r(color)
    for i in range(len(pts)):
        a, bb = pts[i], pts[(i + 1) % len(pts)]
        r.poly([(a[0], a[1], z), (bb[0], bb[1], z), apex])


def mech_box(b, poly, z, rng, mech, height):
    """Rooftop mechanical penthouse (oriented box inside the outline) + units."""
    info = mrr_info(poly)
    if info is None:
        return
    (_, ul, us, L, S, fill) = info
    k = 0.5 if fill > 0.7 else 0.3
    lx, sx = min(L * k, 28.0), min(S * k, 22.0)
    cx, cy = poly.centroid.x, poly.centroid.y
    inner = poly.buffer(-1.0)
    box_ = Polygon([(cx + ul[0] * a + us[0] * w, cy + ul[1] * a + us[1] * w)
                    for a, w in ((-lx / 2, -sx / 2), (lx / 2, -sx / 2), (lx / 2, sx / 2), (-lx / 2, sx / 2))])
    if inner.is_empty or not inner.contains(box_):
        return
    b.box((cx, cy), ul, us, -lx / 2, lx / 2, -sx / 2, sx / 2, z, z + height, mech)
    b.box((cx, cy), ul, us, -lx / 2 - 0.1, lx / 2 + 0.1, -sx / 2 - 0.1, sx / 2 + 0.1, z + height * 0.55, z + height * 0.7, shade(mech, 0.8))
    for i in range(3):  # fans on the penthouse roof
        a = (i - 1) * lx * 0.3
        rr = min(1.4, sx * 0.18)
        b.column((cx + ul[0] * a, cy + ul[1] * a), rr, rr, z + height, z + height + 0.5, C("#4a4f5a"), n=6)
    for _ in range(4):  # a few units on the main roof
        px, py = cx + rng.uniform(-1, 1) * L * 0.4, cy + rng.uniform(-1, 1) * S * 0.4
        u = sbox(px - 1.6, py - 1.2, px + 1.6, py + 1.2)
        if inner.contains(u) and not u.intersects(box_.buffer(1.0)):
            b.box((px, py), (1, 0), (0, 1), -1.5, 1.5, -1.1, 1.1, z, z + 1.1, C("#d2d5da"))


def antenna(b, c, z, h, w=0.35):
    b.column(c, w, w * 0.25, z, z + h, C("#e8e8ee"), n=5)
    for k in (0.45, 0.7):  # red aviation bands
        b.column(c, w * (1 - 0.75 * k), w * (1 - 0.75 * (k + 0.06)), z + h * k, z + h * (k + 0.06), C("#e04a3a"), n=5)


def _num(v):
    if not v:
        return None
    m = re.match(r"\s*([\d.]+)", str(v))
    return float(m.group(1)) if m else None


def _mapped_parts(osm, proj, shape):
    """`building:part` polygons inside the outline of `shape`: [[min_h, h, ring]] relative to the shape centroid."""
    from shapely.strtree import STRtree

    store = osm.__dict__.setdefault("_scad_ctx", {})
    if "bparts" not in store:
        items, polys = [], []
        for w in osm.ways.values():
            t = w.get("tags", {})
            if "building:part" not in t or t.get("building:part") == "no":
                continue
            pts = osm.way_points(w, proj)
            if len(pts) < 4 or pts[0] != pts[-1]:
                continue
            pg = Polygon(pts)
            if not pg.is_valid:
                pg = pg.buffer(0)
            if pg.geom_type != "Polygon" or pg.is_empty:
                continue
            items.append((pg, t))
            polys.append(pg)
        store["bparts"] = (items, STRtree(polys) if polys else None)
    items, tree = store["bparts"]
    if tree is None:
        return None
    poly = Polygon(shape.rings[0], shape.rings[1:])
    c = poly.centroid
    big = poly.buffer(1.0)
    out = []
    for i in tree.query(poly):
        pg, t = items[int(i)]
        if not big.contains(pg.representative_point()):
            continue
        h = _num(t.get("height"))
        lv = _num(t.get("building:levels"))
        if h is None and lv:
            h = lv * 3.4
        if not h or pg.area < 30:
            continue
        mh = _num(t.get("min_height")) or ((_num(t.get("building:min_level")) or 0) * 3.4)
        ring = [[round(x - c.x, 1), round(y - c.y, 1)] for x, y in pg.simplify(0.5).exterior.coords][:-1]
        out.append((pg.area, [round(mh, 1), round(h, 1), ring]))
    out.sort(key=lambda a: -a[0])
    return [o[1] for o in out[:10]] or None


def volumes_of(parts_json, poly, h, levels):
    """[(z0, z1, polygon, floors)] from the mapped parts when they describe the building, else the outline."""
    out, hi = [], 0.0
    try:
        mapped = json.loads(parts_json) if parts_json else []
    except Exception:
        mapped = []
    for p in mapped:
        try:
            z0, z1, ring = float(p[0]), float(p[1]), p[2]
            pg = Polygon(ring)
            if not pg.is_valid:
                pg = pg.buffer(0)
            if pg.geom_type != "Polygon" or pg.area < 30 or z1 - z0 < 4:
                continue
            z1 = min(z1, h * 1.02)
            out.append((z0, z1, orient(pg, 1.0), max(1, round((z1 - z0) / (h / levels)))))
            hi = max(hi, z1)
        except Exception:
            continue
    if out and hi >= h * 0.8 and sum(v[2].area for v in out) >= poly.area * 0.5:
        return out
    return [(0.0, h, poly, levels)]


class BuildingTower(BuildingBase):
    name = "building_tower"
    layer = "towers"
    height_range = (60.0, 190.0)
    palette = ["#9fb8c8", "#8fa8b8"]
    guide_color = "#5a7fb0"
    min_area = 40.0
    sample_scale = 3.0
    front_prefers = "long"
    variant_count = len(VARIANTS)
    variant_names = [v["name"] for v in VARIANTS]

    def __init__(self):
        super().__init__()
        for p in self.params:
            if p.name == "height":
                p.default = 100.0
        self.params += [
            Param("use", str, "office", "Occupancy: office, residential, hotel, institution", choices=USES, from_osm=True),
            Param("parts", str, "", "JSON list of mapped building:part volumes [min_h, h, ring] (relative to the centroid)",
                  from_osm=True),
        ]

    # ---- OSM ----------------------------------------------------------------
    def match(self, tags):
        b = tags.get("building")
        if not b or b in ("no", "silo", "church", "cathedral", "chapel", "mosque", "temple", "synagogue", "roof", "garage",
                          "garages", "parking", "carport", "shed", "hut", "stadium"):
            return False
        if tags.get("amenity") == "place_of_worship" or tags.get("man_made") == "silo":
            return False
        h = parse_height(tags)
        return bool(h and h >= 30.0)

    def osm_params(self, tags):
        out = super().osm_params(tags)
        out["use"] = use_of(tags)
        return out

    def default_variant(self, osm_params, rng):
        use = osm_params.get("use", "office")
        h = float(osm_params.get("height") or 80.0)
        if use == "residential":
            pool = [7] if h < 60 else [6, 7] if h < 80 else [6]
        elif use == "hotel":
            pool = [8]
        else:
            pool = [i for i, v in enumerate(VARIANTS) if v["use"] == "office"]
        return rng.choice(pool)

    def to_guide(self, el, osm, proj):
        shapes = super().to_guide(el, osm, proj)
        for s in shapes:
            try:
                parts = _mapped_parts(osm, proj, s)
            except Exception:
                parts = None
            if parts:
                s.params["parts"] = json.dumps(parts, separators=(",", ":"))
        return shapes

    # ---- geometry -------------------------------------------------------------
    def style(self, poly, variant, rng):
        return None

    def build_detailed(self, poly, h, variant, rng):
        cfg = VARIANTS[variant % len(VARIANTS)]
        params = getattr(self, "params_now", {})
        h = min(h, 330.0)
        use = params.get("use") or cfg["use"]
        base = int(poly.area * 10) % 4
        gl, gh = GLASS_SETS[cfg["glass"]]
        stone = cfg["facade"] in ("precast", "slab", "balcony", "stone")
        wall_c = C(PRECAST[base])
        if cfg["facade"] == "stone":
            wall_c = C(palette.LIMESTONE[base % 4])
        curtain = cfg["facade"] == "curtain"
        st = dict(glass=C("#35506e") if stone else shade(C(gl), 0.9),
                  spandrel=C("#dfe3e6") if curtain else shade(wall_c, 0.8),
                  pier=C("#e3e6e8") if curtain else shade(wall_c, 1.06),
                  pitch=4.5 if curtain else 3.4, mech=C("#b3b8bd"),
                  balcony=[C(BALCONY[(base + k) % 5]) for k in (0, 2)], balcony_alt=(base % 2 == 0),
                  rail=C("#9cc4de"), roof=C("#a2a4ab"), wall=wall_c)
        if cfg["facade"] == "ribbon":
            st["spandrel"] = C(["#e8d9b4", "#d5c7a8"][base % 2])
        levels = int(params.get("levels") or 0) or max(3, round(h / (3.0 if use == "residential" else 3.9)))
        parts: list[Part] = []
        b = Builder()
        vols = volumes_of(params.get("parts"), poly, h, levels)
        top_i = max(range(len(vols)), key=lambda i: (vols[i][1], vols[i][2].area))
        for i, (z0, z1, vp, lv) in enumerate(vols):
            self.volume(parts, b, vp, z0, z1, lv, cfg, st, gl, gh)
            if i == top_i:
                self.crown(parts, b, vp, z1, cfg, st, rng, gl)
            else:
                self.roof_slab(parts, b, vp, z1, st)
        self.base(parts, b, poly, st, vols)
        return parts + b.parts()

    def volume(self, parts, b, vp, z0, z1, lv, cfg, st, gl, gh):
        if cfg["facade"] == "curtain":  # glass gradient: sky reflection towards the top
            n = 3
            for k in range(n):
                col = tuple(a + (c - a) * (k / (n - 1)) * 0.8 for a, c in zip(C(gl), C(gh)))
                for s in extrude_geom_nb(vp, z0 + (z1 - z0) * k / n, z0 + (z1 - z0) * (k + 1) / n, top=False):
                    parts.append(Part(s, col))
        else:
            for s in extrude_geom_nb(vp, z0, z1, top=False):
                parts.append(Part(s, st["wall"]))
        facade_volume(b, vp, z0, z1, lv, cfg["facade"], st)

    def roof_slab(self, parts, b, vp, z, st):
        inner = vp.buffer(-0.4, join_style=2)
        if not inner.is_empty:
            parts += flat_parts(inner, z + 0.06, st["roof"])
        ring = vp.difference(inner) if not inner.is_empty else vp
        for s in extrude_geom_nb(ring, z, z + 0.7):
            parts.append(Part(s, shade(st["wall"], 0.82)))

    def crown(self, parts, b, vp, z, cfg, st, rng, gl):
        kind = cfg["crown"]
        info = mrr_info(vp)
        short = info[4] if info else 20.0
        H = z
        if kind in ("setback", "stepped") and short > 14:
            tiers = 1 if kind == "setback" else 3
            zc, cur = z, vp
            tier_h = H * (0.08 if kind == "setback" else 0.05)
            wallc = shade(C(gl), 1.15) if cfg["facade"] == "curtain" else st["wall"]
            for k in range(tiers):
                nxt = cur.buffer(-min(4.0 + 2.0 * k, short * 0.14), join_style=2)
                if nxt.is_empty or nxt.geom_type != "Polygon" or nxt.area < 60:
                    break
                self.roof_slab(parts, b, cur, zc, st)
                for s in extrude_geom_nb(nxt, zc, zc + tier_h, top=False):
                    parts.append(Part(s, wallc))
                facade_volume(b, nxt, zc, zc + tier_h, max(2, int(tier_h / 3.6)), cfg["facade"], st, ground=False)
                zc, cur = zc + tier_h, nxt
            self.roof_slab(parts, b, cur, zc, st)
            mech_box(b, cur, zc, rng, st["mech"], 5.0)
            c = cur.centroid
            antenna(b, (c.x, c.y), zc + 5.0, min(28.0, H * 0.14))
            return
        self.roof_slab(parts, b, vp, z, st)
        if kind == "pyramid" and vp.area / max(1.0, vp.convex_hull.area) > 0.85:
            pyramid_roof(b, vp.buffer(0.3, join_style=2), z + 0.6, min(26.0, max(8.0, H * 0.12)), C("#6fa79a"))
            return
        mech_box(b, vp, z, rng, st["mech"], 6.0 if H > 80 else 4.0)
        c = vp.centroid
        if kind == "spire" or H > 150:
            h_sp = min(60.0, H * 0.22)
            b.column((c.x, c.y), 2.2, 2.2, z + 6.0, z + 8.0, C("#8a8d93"), n=6)
            b.column((c.x, c.y), 1.6, 0.2, z + 8.0, z + 8.0 + h_sp, C("#cfd3d8"), n=6)
        else:
            antenna(b, (c.x + 1.5, c.y), z + 6.0 if H > 80 else z + 3.0, min(22.0, H * 0.12))

    def base(self, parts, b, poly, st, vols):
        for s in extrude_geom_nb(poly.buffer(0.35, join_style=2), 0, 1.0):
            parts.append(Part(s, C("#8d8b86")))
        low = [v for v in vols if v[0] < 1.0]
        for z0, z1, vp, lv in low:  # dark lobby glazing on the walls of the lowest volumes
            if z1 < 6:
                continue
            for e in list_edges(orient(vp, 1.0)):
                if e.L >= 6:
                    b.quad(edge_point(e, 0), e.t, e.n, 0.6, e.L - 0.6, 0.08, 0.8, min(4.4, z1 - 1.0), C("#2b3a4c"))
        if low:
            vp = max(low, key=lambda v: v[2].area)[2]
            edges = [e for e in list_edges(orient(vp, 1.0)) if e.L >= 8]
            if edges:
                e = max(edges, key=lambda e: e.L)
                b.box(edge_point(e, e.L / 2), e.t, e.n, -4.0, 4.0, 0.0, 3.2, 4.5, 4.8, C("#46464f"))  # entrance canopy


if __name__ == "__main__":
    from .base import script_main
    script_main(BuildingTower())
