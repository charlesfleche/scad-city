"""Large single buildings: big boxes, malls, warehouses, sawtooth factories, hangars, hospitals, universities.

Selected from the OSM class of a building (`shop=mall`, `building=retail|warehouse|hangar|hospital|university`...)
when its footprint is big (>= 8 000 m2; 2 500 m2 for hospitals / universities / colleges). Smaller ones are
handed back to the ordinary building types (`to_guide` delegates). Geometry is a flat-roofed extrusion + a few
quads per wall (docks, window strips, sign bands) + a bounded grid of rooftop units, so a 120 000 m2 mall
costs a few thousand triangles, not one per window.
"""

from __future__ import annotations

import math

from shapely.geometry import Polygon
from shapely.geometry import box as sbox
from shapely.geometry.polygon import orient

from .. import palette
from ..mesh import flat_parts
from ..palette import hex_color, shade
from ..trim import extrude_geom_nb
from .base import Param, Part
from .building import BuildingBase, Builder, classify, edge_point, list_edges, mrr_info, parse_height
from .building_tower import facade_volume

C = hex_color
VARIANTS = [
    dict(name="big_box_retail", kind="retail"),
    dict(name="shopping_mall_skylights", kind="mall"),
    dict(name="distribution_warehouse_docks", kind="warehouse"),
    dict(name="factory_sawtooth_roof", kind="industrial"),
    dict(name="hangar_barrel_roof", kind="hangar"),
    dict(name="hospital_brick_wings", kind="hospital"),
    dict(name="university_stone_hall", kind="university"),
]
KINDS = ["hangar", "hospital", "industrial", "mall", "retail", "university", "warehouse"]
DEFAULT_H = {"retail": 9.0, "mall": 10.0, "warehouse": 11.0, "industrial": 12.0, "hangar": 14.0, "hospital": 22.0, "university": 17.0}
EXCLUDED = {"church", "cathedral", "chapel", "mosque", "temple", "synagogue", "silo", "roof", "garage", "garages", "parking",
            "carport", "shed", "hut", "stadium", "house", "detached", "semidetached_house", "terrace", "apartments",
            "residential", "dormitory", "greenhouse", "farm_auxiliary", "barn", "stable", "service", "construction",
            "static_caravan", "ruins", "hotel"}
INSTITUTIONAL = {"hospital", "university", "college"}


def kind_of(tags: dict) -> str | None:
    b = tags.get("building", "")
    if not b or b in EXCLUDED or tags.get("amenity") == "place_of_worship":
        return None
    am = tags.get("amenity", "")
    if b == "hangar" or tags.get("aeroway") == "hangar":
        return "hangar"
    if b in ("hospital",) or am == "hospital":
        return "hospital"
    if b in ("university", "college") or am in ("university", "college"):
        return "university"
    if tags.get("shop") == "mall" or b == "mall":
        return "mall"
    if b in ("retail", "supermarket", "commercial") or tags.get("shop"):
        return "retail"
    if b in ("warehouse", "storage", "logistics"):
        return "warehouse"
    if b in ("industrial", "manufacture", "factory") or tags.get("man_made") == "works":
        return "industrial"
    if b == "yes":
        return "industrial"  # huge unlabeled footprints are mostly plants / distribution centres
    return None


def _min_area(kind: str, tags: dict) -> float:
    if kind in ("hospital", "university"):
        return 2500.0
    return 12000.0 if tags.get("building") == "yes" else 8000.0


def roof_boxes(b, poly, z, rng, area_per_unit=600.0, max_n=140):
    """Bounded grid of rooftop units (boxes with a fan disc) on a big flat roof."""
    inner = poly.buffer(-3.0)
    if inner.is_empty or poly.area < 400:
        return
    n_want = min(max_n, max(3, int(poly.area / area_per_unit)))
    pitch = math.sqrt(poly.area / n_want)
    x0, y0, x1, y1 = poly.bounds
    n, x = 0, x0 + pitch / 2
    while x < x1 and n < n_want:
        y = y0 + pitch / 2
        while y < y1 and n < n_want:
            px, py = x + rng.uniform(-0.2, 0.2) * pitch, y + rng.uniform(-0.2, 0.2) * pitch
            sx, sy, hh = rng.uniform(2.0, 3.6), rng.uniform(1.8, 3.0), rng.uniform(1.0, 1.8)
            if inner.contains(sbox(px - sx / 2, py - sy / 2, px + sx / 2, py + sy / 2)):
                b.box((px, py), (1, 0), (0, 1), -sx / 2, sx / 2, -sy / 2, sy / 2, z, z + hh, C("#d2d5da"), skip=("back",))
                b.column((px, py), sy * 0.3, sy * 0.3, z + hh, z + hh + 0.15, C("#4a4f5a"), n=6)
                n += 1
            y += pitch
        x += pitch


class BuildingLarge(BuildingBase):
    name = "building_large"
    layer = "large"
    height_range = (8.0, 24.0)
    palette = ["#b8b2a4", "#a9b0b4"]
    guide_color = "#9aa0a8"
    min_area = 400.0
    sample_scale = 6.0
    front_prefers = "long"
    variant_count = len(VARIANTS)
    variant_names = [v["name"] for v in VARIANTS]

    def __init__(self):
        super().__init__()
        for p in self.params:
            if p.name == "height":
                p.default = 11.0
        self.params.append(Param("kind", str, "retail", "Use: retail, mall, warehouse, industrial, hangar, hospital, university",
                                 choices=KINDS, from_osm=True))

    # ---- OSM ----------------------------------------------------------------
    def match(self, tags):
        return kind_of(tags) is not None

    def osm_params(self, tags):
        out = super().osm_params(tags)
        k = kind_of(tags)
        if k:
            out["kind"] = k
        return out

    def default_variant(self, osm_params, rng):
        k = osm_params.get("kind", "retail")
        return next((i for i, v in enumerate(VARIANTS) if v["kind"] == k), 0)

    def to_guide(self, el, osm, proj):
        from .. import registry

        tags = el.get("tags", {})
        kind = kind_of(tags)
        geom = osm.geometry(el, "polygon", proj)
        if kind is None or geom is None or geom.is_empty or geom.area < _min_area(kind, tags):
            alt = classify(tags)
            return registry.get(alt).to_guide(el, osm, proj) if alt else []
        return super().to_guide(el, osm, proj)

    # ---- geometry -------------------------------------------------------------
    def style(self, poly, variant, rng):
        return None

    def build_detailed(self, poly, h, variant, rng):
        cfg = VARIANTS[variant % len(VARIANTS)]
        kind = cfg["kind"]
        params = getattr(self, "params_now", {})
        if not params.get("height") or float(params["height"]) < 3 or kind in ("hospital", "university") and h < 6:
            h = DEFAULT_H[kind]
        base = int(poly.area * 10) % 4
        pal = {
            "retail": (["#d9cdb8", "#cfd3d6", "#e0d2c0", "#c9d2c4"][base], "#d84a3a"),
            "mall": (["#e3d6c2", "#d6c9b6", "#e8dcc8", "#d9d2c6"][base], "#3f78c8"),
            "warehouse": (["#b9c0c6", "#c9c6bc", "#a9b4be", "#c4c8c2"][base], "#3f78c8"),
            "industrial": (palette.BRICK_FACTORY[base], "#46464f"),
            "hangar": (["#c9ccd0", "#b9c0c8", "#d4d2c8", "#c0c6cc"][base], "#d84a3a"),
            "hospital": (palette.BRICK_YELLOW[base % 3] if base % 2 else palette.BRICK[base], "#d84a3a"),
            "university": (palette.LIMESTONE_WARM[base % 2], "#6fa79a"),
        }[kind]
        wall, accent = C(pal[0]), C(pal[1])
        st = dict(glass=C("#35506e"), spandrel=shade(wall, 0.85), pier=shade(wall, 1.08), pitch=3.6, mech=C("#b3b8bd"),
                  balcony=[wall, wall], balcony_alt=False, rail=C("#9cc4de"), roof=C("#a4a6a6" if base % 2 else "#8d8f95"), wall=wall)
        parts: list[Part] = []
        b = Builder()
        for s in extrude_geom_nb(poly.buffer(0.3, join_style=2), 0, 0.9):
            parts.append(Part(s, shade(wall, 0.72)))
        for s in extrude_geom_nb(poly, 0.9, h, top=False):
            parts.append(Part(s, wall))
        edges = [e for e in list_edges(orient(poly, 1.0)) if e.L >= 4]
        floors = max(1, int(params.get("levels") or 0)) if params.get("levels") else max(1, round(h / (3.8 if kind in ("hospital", "university") else 5.0)))
        if kind in ("hospital", "university"):
            facade_volume(b, poly, 0.0, h, floors, "stone" if kind == "university" else "precast", st)
        flat = not (kind == "hangar" or kind == "industrial")
        roof_done = False
        info = mrr_info(poly)
        if kind == "hangar" and info and info[5] > 0.8:
            roof_done = self.barrel(parts, b, poly, h, info, wall, accent)
        elif kind == "industrial" and info and info[5] > 0.8 and poly.area > 1500:
            roof_done = self.sawtooth(parts, b, poly, h, info, rng, st)
        if not roof_done:
            self.flat_top(parts, poly, h, st)
        self.wall_details(b, parts, poly, edges, h, kind, wall, accent, rng)
        if kind in ("retail", "mall", "warehouse", "industrial", "hangar") and not roof_done:
            roof_boxes(b, poly, h, rng, 700.0 if kind != "mall" else 900.0)
        elif kind == "hospital":
            self.hospital_roof(b, poly, h, rng)
        elif kind == "university":
            self.university_roof(b, poly, h, rng, edges, accent)
        if kind == "mall":
            self.skylights(b, poly, h, info)
        return parts + b.parts()

    # roofs ---------------------------------------------------------------------
    def flat_top(self, parts, poly, h, st):
        inner = poly.buffer(-0.5, join_style=2)
        if not inner.is_empty:
            parts += flat_parts(inner, h + 0.08, st["roof"])
            if poly.area > 1500:  # lighter edge band: breaks up huge roofs
                band = inner.difference(inner.buffer(-1.6, join_style=2))
                parts += flat_parts(band, h + 0.14, shade(st["roof"], 1.12))
        ring = poly.difference(inner) if not inner.is_empty else poly
        for s in extrude_geom_nb(ring, h, h + 0.9):
            parts.append(Part(s, shade(st["wall"], 0.85)))

    def barrel(self, parts, b, poly, h, info, wall, accent):
        (ctr, ul, us, L, S, fill) = info
        rise = min(S * 0.28, 9.0)
        prof = [(-S / 2 + S * i / 8, h + rise * math.sin(math.pi * i / 8)) for i in range(9)]
        prof = [(a, z) for a, z in prof]
        roofc = shade(wall, 0.92)
        o = (ctr[0] - ul[0] * L / 2, ctr[1] - ul[1] * L / 2)
        b.prism(o, us, ul, prof, 0.0, L, roofc, back=False)  # the base edge sits on the walls
        stripe = shade(wall, 0.78)
        for k in range(1, int(L / 12)):  # ribs
            b.prism((o[0] + ul[0] * (k * 12), o[1] + ul[1] * (k * 12)), us, ul, [(a, z + 0.1) for a, z in prof], -0.25, 0.25, stripe, back=False)
        for end in (-1, 1):  # big door on both short ends
            p = (ctr[0] + ul[0] * end * L / 2, ctr[1] + ul[1] * end * L / 2)
            nrm = (ul[0] * end, ul[1] * end)
            tt = (-nrm[1], nrm[0])
            b.quad(p, tt, nrm, -S * 0.3, S * 0.3, 0.06, 0.9, min(h, 8.0), C("#46464f"))
            b.box(p, tt, nrm, -S * 0.3, S * 0.3, 0.0, 0.5, min(h, 8.0), min(h, 8.0) + 0.5, accent)
        return True

    def sawtooth(self, parts, b, poly, h, info, rng, st):
        (ctr, ul, us, L, S, fill) = info
        self.flat_top(parts, poly, h, st)
        pitch = max(9.0, S / 12.0)
        n = int((S - 2) / pitch)
        rise = 3.2
        inner = poly.buffer(-1.0)
        roofc = C("#8a8f96")
        for i in range(n):
            u0 = -S / 2 + 1 + i * pitch
            p = (ctr[0] + us[0] * u0, ctr[1] + us[1] * u0)
            strip = Polygon([(p[0] + ul[0] * w + us[0] * a, p[1] + ul[1] * w + us[1] * a)
                             for w, a in ((-L / 2 + 1, 0), (L / 2 - 1, 0), (L / 2 - 1, pitch), (-L / 2 + 1, pitch))])
            if not inner.buffer(0.5).contains(strip):
                continue
            o = (p[0] - ul[0] * (L / 2 - 1), p[1] - ul[1] * (L / 2 - 1))
            b.prism(o, us, ul, [(0, h), (pitch, h), (pitch, h + rise)], 0, L - 2, roofc, back=True)
            # glass face (vertical) lit at night
            for q0 in range(0, int(L - 2), 6):
                pts = [(o[0] + ul[0] * q + us[0] * (pitch + 0.03), o[1] + ul[1] * q + us[1] * (pitch + 0.03), z)
                       for q, z in ((q0, h + 0.2), (min(q0 + 5, L - 2), h + 0.2), (min(q0 + 5, L - 2), h + rise - 0.2), (q0, h + rise - 0.2))]
                b._r(C("#9cc4de")).poly(pts)
        return True

    def skylights(self, b, poly, h, info):
        if not info:
            return
        (ctr, ul, us, L, S, fill) = info
        inner = poly.buffer(-4.0)
        glass = C("#9cc4de")
        k = 0
        for i in range(-3, 4):
            a = i * S / 9
            seg = Polygon([(ctr[0] + ul[0] * w + us[0] * (a + d), ctr[1] + ul[1] * w + us[1] * (a + d))
                           for w, d in ((-L * 0.4, -1.2), (L * 0.4, -1.2), (L * 0.4, 1.2), (-L * 0.4, 1.2))])
            if inner.contains(seg):
                b.box((ctr[0] + us[0] * a, ctr[1] + us[1] * a), ul, us, -L * 0.4, L * 0.4, -1.2, 1.2, h, h + 1.2, glass)
                k += 1

    def hospital_roof(self, b, poly, h, rng):
        info = mrr_info(poly)
        roof_boxes(b, poly, h, rng, 900.0, 40)
        if info:
            (ctr, ul, us, L, S, fill) = info
            c = poly.centroid
            if poly.buffer(-8).contains(Polygon([(c.x - 6, c.y - 6), (c.x + 6, c.y - 6), (c.x + 6, c.y + 6), (c.x - 6, c.y + 6)])):
                b.column((c.x, c.y), 6.0, 6.0, h + 0.05, h + 0.25, C("#d84a3a"), n=12)  # helipad
                b.box((c.x, c.y), (1, 0), (0, 1), -2.5, 2.5, -0.5, 0.5, h + 0.26, h + 0.3, C("#f4f0e6"))
                b.box((c.x, c.y), (1, 0), (0, 1), -2.5, -1.5, -2.5, 2.5, h + 0.26, h + 0.3, C("#f4f0e6"))
                b.box((c.x, c.y), (1, 0), (0, 1), 1.5, 2.5, -2.5, 2.5, h + 0.26, h + 0.3, C("#f4f0e6"))

    def university_roof(self, b, poly, h, rng, edges, accent):
        c = poly.centroid
        if poly.contains(Polygon([(c.x - 3, c.y - 3), (c.x + 3, c.y - 3), (c.x + 3, c.y + 3), (c.x - 3, c.y + 3)])):
            b.column((c.x, c.y), 3.0, 3.0, h, h + 3.0, C("#d9cdb2"), n=8)
            b.column((c.x, c.y), 3.2, 0.3, h + 3.0, h + 7.0, accent, n=8)  # copper cupola
        roof_boxes(b, poly, h, rng, 1500.0, 20)

    # wall details --------------------------------------------------------------
    def wall_details(self, b, parts, poly, edges, h, kind, wall, accent, rng):
        if not edges:
            return
        longest = sorted(edges, key=lambda e: -e.L)
        front = longest[0]
        if kind in ("retail", "mall"):
            for e in edges:  # coloured sign band along every wall
                b.quad(edge_point(e, 0), e.t, e.n, 0, e.L, 0.04, h - 2.4, h - 0.7, accent if e is front or kind == "mall" else shade(wall, 0.85))
            o = edge_point(front, front.L / 2)
            w = min(front.L * 0.4, 36.0)
            b.quad(o, front.t, front.n, -w / 2, w / 2, 0.06, 0.8, min(5.0, h - 2.6), C("#2b3a4c"))  # entrance glazing
            b.box(o, front.t, front.n, -w / 2 - 1.0, w / 2 + 1.0, 0.0, 4.0, 5.2, 5.6, accent)  # canopy
            b.box(o, front.t, front.n, w / 2 + 3.0, w / 2 + 4.2, 0.0, 1.2, 0.0, 14.0, accent)  # pylon sign
            for s in (0.25, 0.75):  # side entrances
                p = edge_point(front, front.L * s)
                if front.L > 40:
                    b.quad(p, front.t, front.n, -3, 3, 0.06, 0.8, 3.6, C("#2b3a4c"))
        elif kind in ("warehouse", "industrial", "hangar"):
            for e in longest[:2]:
                o = edge_point(e, 0)
                b.quad(o, e.t, e.n, 0, e.L, 0.04, h * 0.5, h * 0.5 + 0.9, shade(wall, 0.8))  # rib band
                n = min(26, int((e.L - 6) / 12))
                for i in range(n):
                    s = 6 + (e.L - 12) * (i + 0.5) / max(1, n)
                    p = edge_point(e, s)
                    b.quad(p, e.t, e.n, -1.6, 1.6, 0.06, 0.0, 3.6, C("#3b4658"))  # dock door
                    b.box(p, e.t, e.n, -1.8, 1.8, 0.0, 0.9, 3.9, 4.2, accent, skip=("back",))  # dock canopy
                    b.box(p, e.t, e.n, -1.2, 1.2, 0.0, 0.5, 0.0, 1.2, C("#46464f"), skip=("back",))  # bumper / leveller
                    lit = (int(p[0] * 3) ^ int(p[1] * 5)) % 5 == 0
                    if lit:
                        b.lit.poly([(p[0] + e.t[0] * s_ + e.n[0] * 0.1, p[1] + e.t[1] * s_ + e.n[1] * 0.1, z)
                                    for s_, z in ((-1.3, 0.2), (1.3, 0.2), (1.3, 3.4), (-1.3, 3.4))])
        if kind == "hospital":
            o = edge_point(front, front.L / 2)
            b.box(o, front.t, front.n, -4.0, 4.0, 0.0, 5.0, 4.6, 4.9, C("#e8e5dc"))  # ambulance canopy
            zc = min(h - 1.0, 11.0)
            b.box(o, front.t, front.n, -1.6, 1.6, 0.0, 0.4, zc, zc + 1.0, C("#d84a3a"))  # red cross
            b.box(o, front.t, front.n, -0.5, 0.5, 0.0, 0.4, zc - 1.0, zc + 2.0, C("#d84a3a"))
        if kind == "university":
            o = edge_point(front, front.L / 2)
            pw = min(10.0, front.L * 0.3)
            b.box(o, front.t, front.n, -pw / 2, pw / 2, 0.0, 3.5, 0.9, 1.4, C("#d9cdb2"))  # steps
            for i in range(4):  # portico columns
                s = -pw / 2 + 0.8 + (pw - 1.6) * i / 3
                b.box(o, front.t, front.n, s - 0.4, s + 0.4, 2.2, 3.0, 1.4, h - 1.0, C("#e8e0cc"))
            b.box(o, front.t, front.n, -pw / 2, pw / 2, 0.0, 3.5, h - 1.0, h - 0.2, C("#d9cdb2"))
            b.prism(o, front.t, front.n, [(-pw / 2, h - 0.2), (pw / 2, h - 0.2), (0, h + 2.2)], 0.0, 3.5, C("#cfc2a6"))


if __name__ == "__main__":
    from .base import script_main
    script_main(BuildingLarge())
