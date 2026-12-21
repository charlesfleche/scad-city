"""Gardens: backyards, front yards, green alleys (ruelles vertes), flower beds and allotments.

OSM does not map the grass between residential buildings, so `generate()` (called by `scad-city import`)
derives the *garden areas* = residential land not covered by buildings / roads / sidewalks / other land
uses, cuts long strips into lots with divider fences or hedges, and fills every lot deterministically:
lawn patch, flower beds, vegetable patch, patio with a table set, shed, clothesline, bushes along the
fence, small ornamental trees, grass tufts and flower patches. Alleys tagged `service=alley` get planting
beds on both sides and wooden arbors at their ends. Parks get shrub clumps, flower patches and tufts.

Everything generated becomes a prim of `osm.usda` (`gen_<asset>_<hash>`), so a block can be deactivated.
Types: garden_ground (aggregate: lawn, beds, patios, hedges, fences...), bush, grass_tuft, flower_patch,
yard_tree, garden_shed, clothesline, patio_set, garden_arbor (all instanced, tiny shared meshes).
"""

from __future__ import annotations

import math
import traceback

import shapely
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.geometry import box as sbox
from shapely.ops import unary_union

from ..mesh import Model, flat_parts
from ..trim import blob_up, extrude_geom_nb as extrude_geom
from ..palette import hex_color, shade
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .ground import (EDGE_BAND, GRASS_LIT, GRASS_MID, GRASS_SHADOW, PARKS, grass_color, lerp_color, mottled_cells,
                     rings_to_polygon, vnoise)
from .road import NO_SIDEWALK, PATHS

KINDS = ["lawn", "bed", "veg", "patio", "hedge", "fence", "alley_bed"]
Z0 = 0.04  # props stand on the garden surface (ground stack: lawn 0.05, beds 0.09)

# ------------------------------------------------------------------ plan (garden derivation)
_CACHE: dict = {"src": None, "out": {}}


def garden_plan(by_asset: dict, seed) -> dict[str, list[Shape]]:
    """{asset: [Shape]} of every garden-related shape; computed once per import (cached on the dict)."""
    if _CACHE["src"] is by_asset:
        return _CACHE["out"]
    out: dict[str, list[Shape]] = {n: [] for n in GARDEN_ASSETS}
    _CACHE["src"], _CACHE["out"] = by_asset, out
    try:
        _Planner(by_asset, seed, out).run()
    except Exception:  # never break an import because of decoration
        traceback.print_exc()
        print("warning: garden generation failed; continuing without gardens")
    return out


def _valid(p):
    return p if p.is_valid else p.buffer(0)


def _explode(g):
    return [x for x in getattr(g, "geoms", [g]) if x.geom_type == "Polygon" and not x.is_empty]


def _lines(g):
    return [x for x in getattr(g, "geoms", [g]) if x.geom_type == "LineString" and x.length > 0.3]


def _mrr(P):
    r = P.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return 1.0, 1.0, (1.0, 0.0)
    c = list(r.exterior.coords)
    e1, e2 = (c[1][0] - c[0][0], c[1][1] - c[0][1]), (c[2][0] - c[1][0], c[2][1] - c[1][1])
    l1, l2 = math.hypot(*e1), math.hypot(*e2)
    e, L, S = (e1, l1, l2) if l1 >= l2 else (e2, l2, l1)
    n = math.hypot(*e) or 1.0
    return L, S, (e[0] / n, e[1] / n)


class _Planner:
    def __init__(self, by, seed, out):
        self.by, self.seed, self.out = by, seed, out
        self._bufs: dict = {}
        bl = []
        for a, items in by.items():
            if a.startswith("building") or a == "silo":
                for s in items:
                    if s.kind == "polygon" and len(s.rings[0]) >= 3:
                        bl.append(_valid(rings_to_polygon(s.rings)))
        self.bld = unary_union(bl) if bl else Polygon()
        roads, alleys, paths = [], [], []
        for r in by.get("road", []):
            hw = r.params.get("highway", "residential")
            w = float(r.params.get("width", 4))
            if len(r.rings[0]) < 2:
                continue
            line = LineString(r.rings[0])
            if hw in PATHS:
                b = line.buffer(w / 2 + 0.35, cap_style=2)
                paths.append(b)
            else:
                if r.params.get("service") == "parking_aisle":
                    b = line.buffer(8.5, cap_style=2)
                else:
                    b = line.buffer(w / 2 + (0.4 if hw in NO_SIDEWALK else 2.5), cap_style=2)
                if hw == "service" and r.tags.get("service") == "alley":
                    alleys.append((r, line, w))
            roads.append(b)
        self.roads = unary_union(roads) if roads else Polygon()
        self.paths = unary_union(paths) if paths else Polygon()
        self.alleys = alleys
        self.alley_area = unary_union([l.buffer(w / 2 + 0.7, cap_style=2) for _, l, w in alleys]) if alleys else Polygon()
        others = []
        for g in by.get("ground", []):
            if g.params.get("landuse") != "residential":
                others.append(_valid(rings_to_polygon(g.rings)).buffer(0.2))
        for wt in by.get("water", []):
            others.append(_valid(rings_to_polygon(wt.rings)).buffer(1.5))
        for rw in by.get("railway", []):
            if rw.kind == "polyline" and len(rw.rings[0]) >= 2:
                others.append(LineString(rw.rings[0]).buffer(3.5))
        self.others = unary_union(others) if others else Polygon()
        self.blocked = unary_union([self.buf("bld", 0.5), self.roads, self.others])
        self.trees = [s.rings[0][0] for s in by.get("tree", []) if s.kind == "point"]

    def buf(self, name: str, d: float):
        """`self.<name>.buffer(d)` memoized: buffering the huge unions is the slowest thing in an import."""
        key = (name, d)
        if key not in self._bufs:
            self._bufs[key] = getattr(self, name).buffer(d)
        return self._bufs[key]

    # --- emit helpers
    def poly(self, asset, geom, sid, **params):
        for i, g in enumerate(_explode(geom)):
            g = g.simplify(0.04)
            if g.is_empty or g.area < 0.4 or g.geom_type != "Polygon":
                continue
            rings = [list(g.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in g.interiors]
            self.out[asset].append(Shape("polygon", rings, dict(params), f"{sid}#{i}", asset))

    def pt(self, asset, x, y, sid, **params):
        self.out[asset].append(Shape("point", [[(round(x, 3), round(y, 3))]], dict(params), sid, asset))

    # --- main
    def run(self):
        for g in self.by.get("ground", []):
            if g.params.get("landuse") == "residential":
                self.block(g)
        for s in self.by.get("garden_ground", []):  # OSM flowerbeds / allotments
            if s.kind == "polygon":
                self.osm_bed(s)
        self.alley_gardens()
        for g in self.by.get("ground", []):
            if g.params.get("landuse") in PARKS and g.params.get("landuse") != "pitch":
                self.park(g)

    def block(self, g):
        res = _valid(rings_to_polygon(g.rings))
        land = res.difference(self.blocked)
        pieces = sorted(_explode(land), key=lambda p: (round(p.centroid.x, 1), round(p.centroid.y, 1)))
        for k, P in enumerate(pieces):
            if P.area < 9:
                continue
            P = P.buffer(0.1).buffer(-0.1).simplify(0.1)
            if P.is_empty:
                continue
            for j, Q in enumerate(_explode(P)):
                if Q.area >= 9:
                    self.piece(Q, f"{g.id}/{k}.{j}")

    def piece(self, P, pid):
        rng = make_rng(self.seed, "garden", pid)
        L, S, u = _mrr(P)
        v = (-u[1], u[0])
        c = P.centroid
        if S < 3.4:  # narrow front strip along the street / between walls
            self.front_strip(P, pid, rng, L, S, u)
            return
        lots = [P]
        dividers = []
        if L > 13 and L / S > 1.8 and S >= 5:  # long yard strip: cut lots of 5-7 m perpendicular to the strip
            t = -L / 2 + rng.uniform(3.0, 5.5)
            while t < L / 2 - 3.0:
                cut = LineString([(c.x + u[0] * t - v[0] * 60, c.y + u[1] * t - v[1] * 60),
                                  (c.x + u[0] * t + v[0] * 60, c.y + u[1] * t + v[1] * 60)]).intersection(P.buffer(-0.12))
                dividers.extend(_lines(cut))
                t += rng.uniform(5.2, 7.2)
        if dividers:
            lots = [q for q in _explode(P.difference(unary_union(dividers).buffer(0.32))) if q.area > 5]
            style = rng.choices(["fence", "hedge"], [0.7, 0.3])[0]
            for i, d in enumerate(dividers):
                if rng.random() < 0.12:
                    continue  # open lot boundary
                self.line_strip(d, f"{pid}/div{i}", style if rng.random() < 0.85 else ("hedge" if style == "fence" else "fence"))
        self.edges(P, pid, rng)
        for i, lot in enumerate(lots):
            self.lot(lot, f"{pid}/lot{i}", make_rng(self.seed, "lot", pid, i))

    def line_strip(self, line, sid, kind):
        w = 0.1 if kind == "fence" else 0.4
        for j, ln in enumerate(_lines(line)):
            if ln.length > 0.8:
                self.poly("garden_ground", ln.buffer(w, cap_style=2, join_style=2), f"{sid}/{j}", kind=kind)

    def edges(self, P, pid, rng):
        """Back fences along alleys, low hedges along streets (never close to a building front)."""
        ring = P.buffer(-0.12).exterior if not P.buffer(-0.12).is_empty and P.buffer(-0.12).geom_type == "Polygon" else None
        if ring is None:
            return
        away = ring.difference(self.buf("bld", 2.0)) if not self.bld.is_empty else ring
        if not self.alley_area.is_empty:
            self.line_strip(away.intersection(self.buf("alley_area", 0.5)), f"{pid}/alleyfence",
                            "fence" if rng.random() < 0.6 else "hedge")
        if rng.random() < 0.6:
            street = away.intersection(self.buf("roads", 0.5))
            if not self.alley_area.is_empty:
                street = street.difference(self.buf("alley_area", 1.0))
            self.line_strip(street, f"{pid}/street", "hedge")

    def front_strip(self, P, pid, rng, L, S, u):
        if S < 1.0:
            return
        self.poly("garden_ground", P.buffer(-0.12), f"{pid}/lawn", kind="lawn")
        c = P.centroid
        t = -L / 2 + 1.0
        i = 0
        inner = P.buffer(-0.3)
        while t < L / 2 - 0.8:
            p = Point(c.x + u[0] * t, c.y + u[1] * t)
            if not inner.is_empty and inner.contains(p):
                r = rng.random()
                if r < 0.4:
                    self.pt("bush", p.x, p.y, f"{pid}/b{i}")
                elif r < 0.8:
                    self.pt("flower_patch", p.x, p.y, f"{pid}/f{i}")
                else:
                    self.pt("grass_tuft", p.x, p.y, f"{pid}/g{i}")
            t += rng.uniform(1.6, 3.2)
            i += 1
        if S > 2.2 and L > 4 and rng.random() < 0.5 and not inner.is_empty:
            self.poly("garden_ground", inner.buffer(-0.25), f"{pid}/bed", kind="bed")

    # ------------------------------------------------------------ one lot (yard)
    def lot(self, Lot, sid, rng):
        a = Lot.area
        if a < 6:
            return
        inner = Lot.buffer(-0.55)
        if inner.is_empty:
            inner = Lot.buffer(-0.2)
        if inner.is_empty:
            return
        if inner.geom_type != "Polygon":
            inner = max(_explode(inner), key=lambda p: p.area)
        self.poly("garden_ground", Lot.buffer(-0.18), f"{sid}/lawn", kind="lawn")
        placed: list = []

        room = Lot.buffer(-0.15)

        def fits(fp):
            return room.contains(fp) and not any(fp.intersects(q) for q in placed)

        def ring_point():
            ring = inner.exterior
            d = rng.random() * ring.length
            p, q = ring.interpolate(d), ring.interpolate((d + 0.5) % ring.length)
            return p, math.degrees(math.atan2(q.y - p.y, q.x - p.x))

        def rect(cx, cy, w, h, ang):
            r = math.radians(ang)
            ca, sa = math.cos(r), math.sin(r)
            pts = [(cx + ca * x - sa * y, cy + sa * x + ca * y) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
            return Polygon(pts)

        cen = Lot.centroid
        mood = rng.choices(["tidy", "wild", "veggie", "patio"], [0.35, 0.25, 0.15, 0.25])[0]
        # shed against the back fence
        if a > 55 and rng.random() < 0.38:
            for _ in range(14):
                p, ang = ring_point()
                nrm = (-math.sin(math.radians(ang)), math.cos(math.radians(ang)))
                inward = (cen.x - p.x, cen.y - p.y)
                sgn = 1 if nrm[0] * inward[0] + nrm[1] * inward[1] >= 0 else -1
                p = Point(p.x + nrm[0] * sgn * 0.95, p.y + nrm[1] * sgn * 0.95)  # door side faces the yard
                fp = rect(p.x, p.y, 2.6, 2.1, ang).buffer(0.1)
                if fits(fp):
                    ang2 = ang + (0 if sgn > 0 else 180)
                    self.pt("garden_shed", p.x, p.y, f"{sid}/shed", angle=round(ang2 % 360, 1))
                    placed.append(fp.buffer(0.5))
                    break
        # patio near the house wall
        if a > 32 and (mood == "patio" or rng.random() < 0.25) and not self.bld.is_empty:
            from shapely.ops import nearest_points
            p0 = nearest_points(inner, self.bld)[0]
            vx, vy = cen.x - p0.x, cen.y - p0.y
            ln = math.hypot(vx, vy) or 1.0
            sz = rng.choice([2.6, 3.0, 3.4])
            for dist in (sz / 2 + 0.3, sz / 2 + 1.0):
                cx, cy = p0.x + vx / ln * dist, p0.y + vy / ln * dist
                fp = rect(cx, cy, sz, sz, 0)
                if fits(fp):
                    self.poly("garden_ground", fp, f"{sid}/patio", kind="patio")
                    if rng.random() < 0.75:
                        self.pt("patio_set", cx, cy, f"{sid}/set", angle=round(rng.uniform(0, 360), 1))
                    placed.append(fp.buffer(0.2))
                    break
        # vegetable patch / flower beds
        if a > 40 and (mood == "veggie" or rng.random() < 0.18):
            for _ in range(12):
                p, ang = ring_point()
                fp = rect(cen.x * 0.4 + p.x * 0.6, cen.y * 0.4 + p.y * 0.6, 3.2, 1.9, ang)
                if fits(fp):
                    self.poly("garden_ground", fp, f"{sid}/veg", kind="veg")
                    placed.append(fp.buffer(0.3))
                    break
        n_beds = 0 if a < 25 else (1 if a < 60 else (2 if a < 140 else 3))
        if mood == "wild":
            n_beds += 1
        for b in range(n_beds):
            ring = inner.exterior
            d = rng.random() * ring.length
            seg = LineString([ring.interpolate(d + k * 0.5) for k in range(int(rng.uniform(3, 7)))] if ring.length > 8 else [])
            if seg.is_empty or len(seg.coords) < 2:
                continue
            bed = seg.buffer(rng.uniform(0.5, 0.8), cap_style=1).intersection(inner)
            if bed.is_empty or bed.geom_type != "Polygon" or bed.area < 1.5 or any(bed.intersects(q) for q in placed):
                continue
            self.poly("garden_ground", bed, f"{sid}/bed{b}", kind="bed")
            placed.append(bed.buffer(0.1))
            for k in range(max(2, int(bed.area / 1.4))):
                q = bed.representative_point() if k == 0 else _random_in(bed.buffer(-0.12), rng)
                if q is None:
                    continue
                if rng.random() < 0.6:
                    self.pt("flower_patch", q.x, q.y, f"{sid}/bed{b}/f{k}")
                else:
                    self.pt("bush", q.x, q.y, f"{sid}/bed{b}/b{k}")
        # clothesline
        if a > 38 and rng.random() < (0.5 if mood == "tidy" else 0.25):
            for _ in range(12):
                q = _random_in(inner, rng)
                if q is None:
                    break
                ang = math.degrees(math.atan2(*_mrr(Lot)[2][::-1]))
                fp = rect(q.x, q.y, 4.4, 1.2, ang)
                if fits(fp):
                    self.pt("clothesline", q.x, q.y, f"{sid}/line", angle=round(ang % 360, 1))
                    placed.append(fp)
                    break
        # small tree
        n_trees = (1 if a > 40 and rng.random() < 0.75 else 0) + (1 if a > 110 and rng.random() < 0.7 else 0)
        for k in range(n_trees):
            for _ in range(12):
                q = _random_in(inner.buffer(-0.8), rng)
                if q is None:
                    break
                fp = q.buffer(1.7)
                if fits(fp):
                    self.pt("yard_tree", q.x, q.y, f"{sid}/tree{k}")
                    placed.append(q.buffer(1.0))
                    break
        # bushes hugging the fence
        nb = min(10, int(a / 20 * rng.uniform(0.8, 1.5)) + (2 if mood == "wild" else 0) + 1)
        for k in range(nb):
            for _ in range(8):
                p, _a = ring_point()
                fp = p.buffer(0.7)
                if fits(fp):
                    self.pt("bush", p.x, p.y, f"{sid}/bush{k}")
                    placed.append(p.buffer(0.55))
                    break
        # flower patches + tufts on the lawn
        for k in range(min(12, int(a / 13 * (1.5 if mood == "tidy" else 1.0)))):
            q = _random_in(inner, rng)
            if q is not None and not any(q.buffer(0.4).intersects(pp) for pp in placed):
                self.pt("flower_patch", q.x, q.y, f"{sid}/fl{k}")
        for k in range(min(22, int(a / 6 * (1.6 if mood == "wild" else 1.0)))):
            q = _random_in(inner, rng)
            if q is not None and not any(q.buffer(0.2).intersects(pp) for pp in placed):
                self.pt("grass_tuft", q.x, q.y, f"{sid}/tu{k}")

    # ------------------------------------------------------------ green alleys, OSM beds, parks
    def alley_gardens(self):
        for r, line, w in self.alleys:
            if line.length < 8:
                continue
            rng = make_rng(self.seed, "alley", r.id)
            band = line.buffer(w / 2 + 1.7, cap_style=2).difference(self.roads).difference(self.others).difference(self.buf("bld", 0.25))
            for j, band_part in enumerate(_explode(band)):
                if band_part.area > 2.0:
                    self.poly("garden_ground", band_part, f"{r.id}/band{j}", kind="alley_bed")
            usable = band.buffer(-0.15)
            n = int(line.length // 2.2)
            for i in range(n):
                d = 1.2 + i * 2.2 + rng.uniform(-0.4, 0.4)
                if d >= line.length:
                    break
                p, q = line.interpolate(d), line.interpolate(min(d + 1, line.length))
                dx, dy = q.x - p.x, q.y - p.y
                ln = math.hypot(dx, dy) or 1.0
                for side in (1, -1):
                    if rng.random() < 0.25:
                        continue
                    off = (w / 2 + 0.2 + rng.uniform(0.15, 1.0))
                    x, y = p.x - dy / ln * off * side, p.y + dx / ln * off * side
                    if usable.is_empty or not usable.contains(Point(x, y)):
                        continue
                    rr = rng.random()
                    asset = "bush" if rr < 0.35 else ("flower_patch" if rr < 0.8 else "grass_tuft")
                    self.pt(asset, x, y, f"{r.id}/a{i}/{side}")
            if line.length > 18:  # wooden arbors at both entrances
                for k, d in enumerate((2.6, line.length - 2.6)):
                    p, q = line.interpolate(d), line.interpolate(d + (1 if k == 0 else -1))
                    ang = math.degrees(math.atan2(q.y - p.y, q.x - p.x)) + 90
                    if not self.buf("bld", 0.4).intersects(Point(p.x, p.y).buffer(1.8)):
                        self.pt("garden_arbor", p.x, p.y, f"{r.id}/arbor{k}", angle=round(ang % 360, 1))

    def osm_bed(self, s):
        P = _valid(rings_to_polygon(s.rings))
        rng = make_rng(self.seed, "osmbed", s.id)
        kind = s.params.get("kind", "bed")
        inner = P.buffer(-0.3)
        if inner.is_empty:
            return
        if kind == "veg":
            for k in range(min(10, int(P.area / 45))):
                q = _random_in(inner, rng)
                if q is not None:
                    self.pt("garden_shed" if k == 0 and P.area > 120 else "grass_tuft", q.x, q.y, f"{s.id}/p{k}",
                            **({"angle": round(rng.uniform(0, 360), 1)} if k == 0 and P.area > 120 else {}))
            return
        for k in range(min(30, int(P.area / 1.6))):
            q = _random_in(inner, rng)
            if q is not None:
                self.pt("flower_patch" if rng.random() < 0.75 else "bush", q.x, q.y, f"{s.id}/f{k}")

    def park(self, g):
        rng = make_rng(self.seed, "parkplants", g.id)
        P = _valid(rings_to_polygon(g.rings)).buffer(-1.3).difference(self.buf("roads", 0.2)).difference(self.paths)
        if not self.bld.is_empty:
            P = P.difference(self.buf("bld", 1.0))
        if P.is_empty:
            return
        area = P.area
        if not hasattr(self, "_trees_mp"):
            self._trees_mp = MultiPoint(self.trees) if self.trees else None  # built once, not per park
        trees = self._trees_mp
        for c in range(min(60, int(area / 260))):
            q = _random_in(P, rng)
            if q is None or (trees is not None and trees.distance(q) < 2.5):
                continue
            for k in range(rng.randint(2, 4)):  # shrub clump
                a = rng.uniform(0, 2 * math.pi)
                r = rng.uniform(0.2, 1.7)
                p = Point(q.x + math.cos(a) * r, q.y + math.sin(a) * r)
                if P.contains(p):
                    self.pt("bush", p.x, p.y, f"{g.id}/clump{c}/{k}")
            for k in range(rng.randint(1, 3)):
                p = Point(q.x + rng.uniform(-2.5, 2.5), q.y + rng.uniform(-2.5, 2.5))
                if P.contains(p):
                    self.pt("flower_patch" if rng.random() < 0.55 else "grass_tuft", p.x, p.y, f"{g.id}/clump{c}/p{k}")
        for k in range(min(260, int(area / 55))):
            q = _random_in(P, rng)
            if q is not None and (trees is None or trees.distance(q) > 1.2):
                self.pt("grass_tuft", q.x, q.y, f"{g.id}/tuft{k}")


def _random_in(poly, rng, tries=12):
    if poly.is_empty:
        return None
    x0, y0, x1, y1 = poly.bounds
    for _ in range(tries):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if shapely.contains_xy(poly, x, y):
            return Point(x, y)
    return None


# ------------------------------------------------------------------ asset types
class GardenGround(AssetType):
    name = "garden_ground"
    layer = "garden_ground"
    detail = True
    kind = "aggregate"
    geometry = "polygon"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#8fd16a"
    params = [Param("kind", str, "lawn", "lawn | bed | veg | patio | hedge | fence | alley_bed",
                    choices=KINDS, from_osm=True)]
    COLORS = {"lawn": "#8fd16a", "bed": "#7a5636", "veg": "#9a7048", "patio": "#cdbf9f", "hedge": "#3c8f48",
              "fence": "#b99a6b", "alley_bed": "#5a9a48"}

    def overpass(self):
        return ['way["landuse"~"^(flowerbed|allotments)$"]', 'relation["landuse"~"^(flowerbed|allotments)$"]']

    def match(self, tags):
        return tags.get("landuse") in ("flowerbed", "allotments")

    def osm_params(self, tags):
        return {"kind": "bed" if tags.get("landuse") == "flowerbed" else "veg"}

    def shape_color(self, shape):
        return self.COLORS.get(shape.params.get("kind"), "#8fd16a")

    def generate(self, shapes_by_asset, seed):
        return garden_plan(shapes_by_asset, seed)[self.name]

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        by: dict[str, list] = {}
        for sh in shapes:
            p = _valid(rings_to_polygon(sh["rings"]))
            p = p.intersection(ext)
            if not p.is_empty:
                by.setdefault(sh["params"].get("kind", "lawn"), []).append(p)
        parts: list[Part] = []

        def ex(g, z0, z1, col):
            parts.extend(Part(s, col) for s in extrude_geom(g, z0, z1))

        for kind, polys in sorted(by.items()):
            g = unary_union(polys).buffer(0).simplify(0.05)
            c = hex_color(self.COLORS.get(kind, "#8fd16a"))
            if kind == "lawn":  # mowed lawn: lighter and slightly raised over the mottled landuse
                for piece, col in mottled_cells(g, 5.0, lambda x, y: shade(grass_color(x, y, 11), 1.08)):
                    parts.extend(flat_parts(piece, 0.05, col))
            elif kind in ("bed", "alley_bed"):
                parts += flat_parts(g, 0.085, c)  # sides are hidden by the stone edging
                ex(g.difference(g.buffer(-0.14, join_style=2)), 0.02, 0.12, hex_color("#c9bfa6"))  # stone edging
            elif kind == "veg":
                ex(g, 0.02, 0.08, c)
                for p in _explode(g):
                    L, S, u = _mrr(p)
                    cx, cy = p.centroid.x, p.centroid.y
                    v = (-u[1], u[0])
                    t = -S / 2 + 0.45
                    k = 0
                    while t < S / 2 - 0.3:
                        row = LineString([(cx + v[0] * t - u[0] * L, cy + v[1] * t - u[1] * L),
                                          (cx + v[0] * t + u[0] * L, cy + v[1] * t + u[1] * L)]).intersection(p.buffer(-0.25))
                        for ln in _lines(row):
                            ex(ln.buffer(0.2, cap_style=2), 0.08, 0.24, hex_color("#58b24c" if k % 3 else "#8ddb5e"))
                        t += 0.65
                        k += 1
            elif kind == "patio":
                for piece, col in mottled_cells(g, 0.9, lambda x, y: shade(c, 0.9 + 0.2 * ((int(x // 0.9) + int(y // 0.9)) % 2))):
                    ex(piece, 0.02, 0.07, col) if piece.area > 0.7 else parts.extend(flat_parts(piece, 0.07, col))
            elif kind == "hedge":
                ex(g, 0.0, 0.8, hex_color(GRASS_SHADOW))
                ex(g.buffer(-0.04, join_style=2), 0.8, 1.0, hex_color(GRASS_MID))
                parts += flat_parts(g.buffer(-0.12, join_style=2), 1.08, hex_color(GRASS_LIT))
            elif kind == "fence":
                ex(g, 0.0, 1.05, c)
                ex(g.buffer(0.03, join_style=2), 1.05, 1.15, shade(c, 0.78))
                # chunky posts every ~2 m would be a separate prim; the top rail reads as the post/rail rhythm
        return parts

    def sample(self, rng):
        sh = [{"rings": [[(-30, -20), (30, -20), (30, 25), (-30, 25)]], "params": {"kind": "lawn"}},
              {"rings": [[(-25, -10), (-18, -10), (-18, -5), (-25, -5)]], "params": {"kind": "bed"}},
              {"rings": [[(-10, -10), (-4, -10), (-4, -5), (-10, -5)]], "params": {"kind": "veg"}},
              {"rings": [[(5, -10), (9, -10), (9, -6), (5, -6)]], "params": {"kind": "patio"}},
              {"rings": [[(-28, 15), (28, 15), (28, 15.7), (-28, 15.7)]], "params": {"kind": "hedge"}},
              {"rings": [[(-28, -18), (28, -18), (28, -17.9), (-28, -17.9)]], "params": {"kind": "fence"}}]
        return sh, [(-40, -40), (40, -40), (40, 40), (-40, 40)], []


class _Instanced(AssetType):
    kind = "instanced"
    detail = True
    geometry = "point"
    layer = "vegetation"
    tolerance = 0.2
    angular = 1.0

    def _place_params(scale=(0.8, 1.25)):  # noqa: N805
        return [Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360),
                      from_osm=True, placement=True),
                Param("scale", float, 1.0, "Uniform scale, placement only", range=scale,
                      from_osm=True, placement=True)]

    def generate(self, shapes_by_asset, seed):
        return garden_plan(shapes_by_asset, seed)[self.name]


class Bush(_Instanced):
    name = "bush"
    variant_names = ["round_green", "boxwood", "pink_blossom", "white_blossom", "hydrangea", "lilac"]
    variant_count = 6
    guide_color = "#3c8f48"
    guide_radius = 0.7
    params = _Instanced._place_params((0.8, 1.35))

    def build(self, params, variant, rng):
        m = Model()
        under, mid, top = hex_color("#2f7a3a"), hex_color("#4aa84e"), hex_color("#7bcb5a")
        z = Z0
        if variant == 1:  # boxwood: one chunky rounded block
            blob_up(m, under, (0, 0, z + 0.42), 0.62, 0.62, 0.45, n=8, rings=3, rng=rng, jitter=0.05, color_top=mid)
            m.blob(mid, (0, 0, z + 0.62), 0.45, 0.45, 0.3, n=7, rings=2, color_top=top)
        else:
            for dx, dy, r in ((0, 0, 0.62), (0.5, 0.2, 0.42), (-0.4, -0.3, 0.46)):
                blob_up(m, mid, (dx, dy, z + r * 0.7), r, r, r * 0.8, n=6, rings=3, rng=rng, jitter=0.08, color_top=top)
        flower = {2: "#f08fb0", 3: "#fffaf0", 4: "#8aa8e8", 5: "#b48ad8"}.get(variant)
        if variant == 4:
            for dx, dy in ((0.1, 0.1), (-0.35, -0.25), (0.45, 0.2)):
                m.blob(hex_color("#7d98e0"), (dx, dy, z + 0.95), 0.33, 0.33, 0.28, n=6, rings=2, color_top=hex_color(flower))
        elif flower:
            for k in range(7):
                a = k * 2.4 + 0.3
                m.gem(hex_color(flower), (math.cos(a) * 0.5 * (0.5 + 0.5 * (k % 2)), math.sin(a) * 0.45, z + 0.78 + 0.12 * (k % 3)), 0.12)
        if variant == 5:  # lilac is taller
            m.blob(mid, (0.05, 0.05, z + 1.15), 0.5, 0.5, 0.45, n=7, rings=3, color_top=top)
            for k in range(5):
                m.gem(hex_color("#b48ad8"), (math.cos(k * 1.3) * 0.35, math.sin(k * 1.3) * 0.35, z + 1.45 + 0.05 * k), 0.13)
        return m.parts()


class GrassTuft(_Instanced):
    name = "grass_tuft"
    variant_names = ["short_tuft", "tall_grass", "dry_grass"]
    variant_count = 3
    guide_color = "#7bcb5a"
    guide_radius = 0.3
    params = _Instanced._place_params((0.8, 1.5))

    def build(self, params, variant, rng):
        m = Model()
        cols = [("#6fbf4a", "#8ddb5e"), ("#58b24c", "#9be065"), ("#cdbb7a", "#e6d79a")][variant % 3]
        h = (0.45, 0.9, 0.6)[variant % 3]
        n = (4, 5, 4)[variant % 3]
        for i in range(n):
            a = i * 2 * math.pi / n + rng.uniform(-0.2, 0.2)
            r0 = rng.uniform(0.02, 0.12)
            lean = rng.uniform(0.12, 0.3) * (1.8 if variant == 1 else 1.0)
            hh = h * rng.uniform(0.65, 1.15)
            m.blade(hex_color(cols[i % 2]), math.cos(a) * r0, math.sin(a) * r0, Z0, math.cos(a) * (r0 + lean), math.sin(a) * (r0 + lean),
                    Z0 + hh, w=0.17 if variant != 1 else 0.12)
        if variant == 1:
            for i in range(3):
                a = i * 2.3
                m.gem(hex_color("#d9c98a"), (math.cos(a) * 0.2, math.sin(a) * 0.2, Z0 + 0.85), 0.05)
        return m.parts()


class FlowerPatch(_Instanced):
    name = "flower_patch"
    variant_names = ["red_tulips", "yellow_daisies", "purple_coneflowers", "white_daisies", "pink_peonies",
                     "orange_marigolds", "wild_mix"]
    variant_count = 7
    guide_color = "#f4a261"
    guide_radius = 0.5
    params = _Instanced._place_params((0.8, 1.4))
    COLORS = ["#e63946", "#ffd23f", "#9b5de5", "#fdfaf0", "#f78fb3", "#f4a261"]

    def build(self, params, variant, rng):
        m = Model()
        leaf, leaf_top = hex_color("#3c8f48"), hex_color("#6fbf4a")
        blob_up(m, leaf, (0, 0, Z0 + 0.1), 0.55, 0.5, 0.22, n=7, rings=2, color_top=leaf_top)
        for k in range(3):
            a = k * 2.1
            m.blade(leaf_top, math.cos(a) * 0.1, math.sin(a) * 0.1, Z0, math.cos(a) * 0.5, math.sin(a) * 0.5, Z0 + 0.45, w=0.1)
        for k in range(5):
            a = k * 2.4 + 0.4
            r = 0.12 + 0.14 * (k % 3)
            col = self.COLORS[variant] if variant < 6 else self.COLORS[k % 6]
            hgt = 0.42 + 0.14 * (k % 3)
            m.blade(leaf, math.cos(a) * r, math.sin(a) * r, Z0 + 0.08, math.cos(a) * r, math.sin(a) * r + 0.001, Z0 + hgt, w=0.03, both=False)
            m.gem(hex_color(col), (math.cos(a) * r, math.sin(a) * r, Z0 + hgt + 0.04), 0.125, sides=3)
        return m.parts()


class YardTree(_Instanced):
    name = "yard_tree"
    variant_names = ["apple_blossom", "lilac_tree", "small_maple", "thuja", "purple_plum"]
    variant_count = 5
    guide_color = "#e8a5c0"
    guide_radius = 1.6
    tolerance = 0.5
    params = [Param("height", float, 4.2, "Tree height (m)", range=(3.4, 5.2))] + _Instanced._place_params((0.9, 1.25))
    LOOK = [("#b8708a", "#e8a5c0", "#f8d7e4"), ("#7b55a8", "#a77fd0", "#cfa9ee"), ("#2f7a3a", "#58b552", "#8ddb5e"),
            ("#1f5f3a", "#2f8a4a", "#4cb86a"), ("#6e3a80", "#8e4a9e", "#b56ac0")]

    def build(self, params, variant, rng):
        h = float(params["height"])
        under, side, top = (hex_color(c) for c in self.LOOK[variant % 5])
        m = Model()
        bark = hex_color("#7a4b2c")
        m.cyl(bark, 0, 0, 0.3, 0.2, Z0, h * 0.5, n=6, top=False)
        if variant == 3:  # thuja: tall column
            for i in range(3):
                m.layer(side, top, under, 0, 0, Z0 + h * 0.12 + i * h * 0.27, Z0 + h * 0.38 + i * h * 0.27, h * 0.2 * (1 - 0.25 * i), n=8,
                        lobe=0.12, dome=0.5, taper=0.7, rot=i * 0.5, rng=rng)
        else:
            for z0, R, ox, oy in ((0.38, 0.34, 0, 0), (0.52, 0.27, 0.06, 0.03), (0.34, 0.18, 0.28, 0.1), (0.7, 0.18, -0.03, 0)):
                m.layer(side, top, under, ox * h, oy * h, Z0 + h * z0, Z0 + h * (z0 + 0.2), h * R, n=8, lobe=0.16, dome=0.25,
                        taper=0.78, rot=z0 * 7, rng=rng)
        return m.parts()


class GardenShed(_Instanced):
    name = "garden_shed"
    layer = "gardens"
    variant_names = ["wood_shed", "green_shed", "red_shed", "greenhouse"]
    variant_count = 4
    guide_color = "#b08a5a"
    guide_radius = 1.2
    params = _Instanced._place_params((1.0, 1.0))

    def build(self, params, variant, rng):
        m = Model()
        wall = hex_color(["#b08a5a", "#5c8f66", "#a5503a", "#cfe9e4"][variant])
        roof = hex_color(["#6a6a70", "#4c5160", "#5a5a5e", "#e8efe9"][variant])
        trim = hex_color("#f1ecdd")
        x0, x1, y0, y1 = -1.2, 1.2, -0.95, 0.95
        z = Z0
        if variant == 3:  # greenhouse: glass panels in a white frame
            m.box(hex_color("#8d8579"), x0, x1, y0, y1, z, z + 0.4)
            m.box(wall, x0 + 0.05, x1 - 0.05, y0 + 0.05, y1 - 0.05, z + 0.4, z + 1.95)
            for x in (x0, 0.0, x1 - 0.1):
                m.box(trim, x, x + 0.1, y0, y0 + 0.1, z + 0.4, z + 2.0)
                m.box(trim, x, x + 0.1, y1 - 0.1, y1, z + 0.4, z + 2.0)
            m.box(trim, x0, x1, y0, y0 + 0.1, z + 1.9, z + 2.0)
            m.prism(roof, [(y0 - 0.1, z + 1.95), (y1 + 0.1, z + 1.95), (0, z + 2.5)], x0, x1)
            return m.parts()
        m.box(shade(wall, 0.8), x0 - 0.08, x1 + 0.08, y0 - 0.08, y1 + 0.08, z, z + 0.25)  # plinth
        m.box(wall, x0, x1, y0, y1, z + 0.25, z + 2.0)
        for x in (x0, x1 - 0.12):  # corner boards
            for y in (y0, y1 - 0.12):
                m.box(trim, x, x + 0.12, y, y + 0.12, z + 0.25, z + 2.0)
        m.box(hex_color("#4a3626"), -0.45, 0.45, y1 - 0.02, y1 + 0.06, z + 0.25, z + 1.85)  # door (faces +y)
        m.box(trim, -0.55, 0.55, y1 - 0.02, y1 + 0.03, z + 1.85, z + 1.95)
        m.box(hex_color("#7fa6c8"), 0.65, 1.05, y1 - 0.02, y1 + 0.06, z + 1.0, z + 1.5)
        # gable roof (ridge along x) with overhang
        m.prism(roof, [(y0 - 0.3, z + 2.0), (y1 + 0.3, z + 2.0), (0.0, z + 2.8)], x0 - 0.3, x1 + 0.3)
        m.prism(shade(roof, 0.7), [(y0 - 0.3, z + 1.92), (y1 + 0.3, z + 1.92), (y1 + 0.3, z + 2.0), (y0 - 0.3, z + 2.0)],
                x0 - 0.3, x1 + 0.3)
        return m.parts()


class Clothesline(_Instanced):
    name = "clothesline"
    layer = "gardens"
    variant_names = ["laundry_line", "rotary_dryer"]
    variant_count = 2
    guide_color = "#e63946"
    guide_radius = 1.4
    params = _Instanced._place_params((1.0, 1.0))

    def build(self, params, variant, rng):
        m = Model()
        pole, wire = hex_color("#6a5238"), hex_color("#e9e6dc")
        cols = ["#ffffff", "#e63946", "#4361ee", "#ffd23f", "#2ec4b6", "#f4a261"]
        z = Z0
        if variant == 1:
            m.cyl(pole, 0, 0, 0.07, 0.06, z, z + 1.7, n=6)
            for k in range(4):
                a = k * math.pi / 2 + 0.4
                m.tube(pole, (0, 0, z + 1.7), (math.cos(a) * 1.4, math.sin(a) * 1.4, z + 1.9), 0.03, n=4)
                m.tube(wire, (math.cos(a) * 1.4, math.sin(a) * 1.4, z + 1.9), (math.cos(a + math.pi / 2) * 1.4, math.sin(a + math.pi / 2) * 1.4,
                                                                                  z + 1.9), 0.015, n=3)
            for k in range(4):
                a = k * math.pi / 2 + 0.4 + 0.4
                m.box(hex_color(rng.choice(cols)), math.cos(a) * 1.0 - 0.25, math.cos(a) * 1.0 + 0.25, math.sin(a) * 1.0 - 0.02,
                      math.sin(a) * 1.0 + 0.02, z + 1.2, z + 1.85)
            return m.parts()
        for x in (-2.0, 2.0):
            m.box(pole, x - 0.07, x + 0.07, -0.07, 0.07, z, z + 2.0)
            m.box(pole, x - 0.07, x + 0.07, -0.5, 0.5, z + 1.9, z + 2.0)
        for y in (-0.35, 0.0, 0.35):
            m.tube(wire, (-2.0, y, z + 1.93), (2.0, y, z + 1.85), 0.014, n=3)
        x = -1.7
        while x < 1.7:
            w = rng.uniform(0.35, 0.7)
            y = rng.choice((-0.35, 0.0, 0.35))
            m.box(hex_color(rng.choice(cols)), x, x + w, y - 0.025, y + 0.025, z + 1.15, z + 1.88)
            x += w + rng.uniform(0.1, 0.35)
        return m.parts()


class PatioSet(_Instanced):
    name = "patio_set"
    layer = "gardens"
    variant_names = ["umbrella_red", "umbrella_teal", "umbrella_yellow", "bbq_corner"]
    variant_count = 4
    guide_color = "#d2423a"
    guide_radius = 1.2
    params = _Instanced._place_params((1.0, 1.0))

    def build(self, params, variant, rng):
        m = Model()
        z = Z0 + 0.04  # the patio is 0.07 high
        wood, metal = hex_color("#a67c52"), hex_color("#3a3d44")
        if variant == 3:
            m.cyl(metal, 0.5, 0.2, 0.34, 0.3, z, z + 0.55, n=8, bottom=True)
            m.cyl(hex_color("#22242a"), 0.5, 0.2, 0.38, 0.38, z + 0.55, z + 0.78, n=8)
            for k, (cx, cy) in enumerate(((-0.7, -0.5), (-0.7, 0.5))):
                m.box(wood, cx - 0.25, cx + 0.25, cy - 0.25, cy + 0.25, z + 0.38, z + 0.46)
                m.box(wood, cx - 0.25, cx - 0.17, cy - 0.25, cy + 0.25, z + 0.46, z + 0.95)
                for lx in (cx - 0.22, cx + 0.22):
                    for ly in (cy - 0.22, cy + 0.22):
                        m.box(metal, lx - 0.03, lx + 0.03, ly - 0.03, ly + 0.03, z, z + 0.38)
            return m.parts()
        umb = hex_color(["#d84a3a", "#2f9e8f", "#e8b030"][variant])
        m.cyl(wood, 0, 0, 0.5, 0.5, z + 0.72, z + 0.8, n=8)
        m.cyl(metal, 0, 0, 0.06, 0.06, z, z + 0.72, n=6)
        for a in (0.3, 2.2, 4.2):
            cx, cy = math.cos(a) * 0.95, math.sin(a) * 0.95
            m.box(metal, cx - 0.22, cx + 0.22, cy - 0.22, cy + 0.22, z + 0.42, z + 0.5)
            for lx in (cx - 0.19, cx + 0.19):
                for ly in (cy - 0.19, cy + 0.19):
                    m.box(metal, lx - 0.03, lx + 0.03, ly - 0.03, ly + 0.03, z, z + 0.42)
        m.cyl(hex_color("#e9e6dc"), 0, 0, 0.04, 0.04, z + 0.8, z + 2.1, n=5)
        m.cyl(umb, 0, 0, 1.45, 0.08, z + 1.85, z + 2.4, n=8)
        m.cyl(shade(umb, 0.8), 0, 0, 1.5, 1.45, z + 1.8, z + 1.85, n=8)
        return m.parts()


class GardenArbor(_Instanced):
    name = "garden_arbor"
    layer = "gardens"
    variant_names = ["wooden_arch", "vine_arch"]
    variant_count = 2
    guide_color = "#8a6b45"
    guide_radius = 1.6
    params = _Instanced._place_params((1.0, 1.0))

    def build(self, params, variant, rng):
        m = Model()
        wood = hex_color("#8a7a62")
        dark = shade(wood, 0.75)
        z = Z0
        for x in (-1.7, 1.7):  # chunky posts
            m.box(wood, x - 0.12, x + 0.12, -0.12, 0.12, z, z + 2.5)
            m.bar(dark, (x, 0, z + 1.7), (x * 0.75, 0, z + 2.4), 0.09)  # diagonal brace
        m.box(wood, -2.05, 2.05, -0.1, 0.1, z + 2.5, z + 2.68)  # top beams
        for y in (-0.38, 0.38):
            m.box(dark, -2.0, 2.0, y - 0.06, y + 0.06, z + 2.68, z + 2.8)
        for k in range(5):
            m.box(wood, -1.9 + k * 0.95, -1.9 + k * 0.95 + 0.1, -0.5, 0.5, z + 2.8, z + 2.88)
        if variant == 1:  # vines
            leaf, top = hex_color("#4aa84e"), hex_color("#7bcb5a")
            for x in (-1.7, 1.7):
                for zz in (0.5, 1.2, 1.9):
                    m.blob(leaf, (x, 0, z + zz), 0.32, 0.3, 0.38, n=6, rings=2, rng=rng, jitter=0.1, color_top=top)
            for x in (-1.0, 0.0, 1.0):
                m.blob(leaf, (x, 0, z + 2.85), 0.45, 0.5, 0.22, n=6, rings=2, rng=rng, jitter=0.1, color_top=top)
            for k in range(5):
                m.gem(hex_color("#f08fb0"), (-1.2 + k * 0.6, 0.3, z + 2.95), 0.1)
        return m.parts()


GARDEN_ASSETS = ["garden_ground", "bush", "grass_tuft", "flower_patch", "yard_tree", "garden_shed", "clothesline",
                 "patio_set", "garden_arbor"]

if __name__ == "__main__":
    from .base import script_main
    script_main(Bush())
