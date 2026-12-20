"""Overhead utilities: wooden utility poles (instanced) and the wires strung between them (aggregate).

Poles are generated at fetch time along streets and back alleys (`gen_utility_pole_*` prims). Each carries
its `run` (the road it follows) and `idx` (order in the run); `power_line.generate` joins consecutive
poles of a run into spans, one `gen_power_line_*` prim per span (`pole_a`/`pole_b` name the poles). A
span's wires attach to the crossarm points of the two poles (`WIRES`), so spans and poles stay in sync;
`scad-city select --deactivate <pole>` also deactivates its spans.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.prepared import prep

from .. import ground_ctx
from ..mesh import LIT_COLOR, Model, Raw, _cross, _norm, _sub
from ..palette import hex_color
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .street_util import CITY_STREETS, along, lateral_angle

POLE_H = 10.5  # all poles have the same height so that the wires meet the crossarms
# wire attachment points in the pole frame: (lateral offset along the crossarm, dz below the pole top)
WIRES = [(-1.0, -0.3), (1.0, -0.3), (0.0, 0.2), (0.0, -2.3)]
SPACING = 36.0
WOOD = "#8a6845"
WOOD_DARK = "#6d5238"
INSULATOR = "#7fa1b5"
WIRE = "#26262c"
STEEL = "#8f959e"


class UtilityPole(AssetType):
    name = "utility_pole"
    layer = "utilities"
    kind = "instanced"
    geometry = "point"
    variant_names = ["single_crossarm", "double_crossarm", "transformer", "streetlight_arm"]
    variant_count = 4
    guide_color = "#8a6845"
    guide_radius = 0.8
    tolerance = 0.2
    angular = 1.2
    params = [
        Param("height", float, POLE_H, "Pole height (m); the wires assume the default", range=(POLE_H, POLE_H)),
        Param("run", str, "", "Run (road id) the pole belongs to", from_osm=True),
        Param("idx", int, 0, "Position of the pole in its run", from_osm=True),
        Param("angle", float, 0.0, "Rotation around Z (deg): the crossarm runs along +X (the light arm points to +X)",
              from_osm=True, placement=True, range=(0, 180)),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["power"="pole"]']

    def match(self, tags):
        return tags.get("power") == "pole"

    def build(self, params, variant, rng):
        H = POLE_H
        m = Model()
        wood, dark, ins, steel = (hex_color(c) for c in (WOOD, WOOD_DARK, INSULATOR, STEEL))
        m.cyl(dark, 0, 0, 0.26, 0.2, 0, 0.6, n=6, top=False)  # buried base, charred
        m.cyl(wood, 0, 0, 0.2, 0.12, 0.6, H, n=6)
        m.box(steel, 0.1, 0.16, -0.05, 0.05, 0.3, H - 2.6)  # grounding conduit
        # top crossarm with braces and pin insulators
        m.box(wood, -1.2, 1.2, -0.07, 0.07, H - 0.45, H - 0.3)
        for s in (-1, 1):
            m.bar(dark, (0, 0, H - 1.25), (s * 0.9, 0, H - 0.4), 0.07, 0.1)
            m.cyl(ins, s * 1.0, 0, 0.07, 0.05, H - 0.3, H - 0.05, n=5)
        m.cyl(ins, 0, 0, 0.07, 0.05, H - 0.1, H + 0.25, n=5)  # top pin
        # secondary spool
        m.box(steel, -0.04, 0.04, 0.12, 0.2, H - 2.4, H - 2.2)
        m.cyl(ins, 0, 0.2, 0.07, 0.07, H - 2.4, H - 2.2, n=5)
        if variant == 1:  # second, lower crossarm (telecom / secondary)
            m.box(wood, -0.8, 0.8, -0.07, 0.07, H - 2.5, H - 2.35)
            for s in (-1, 1):
                m.bar(dark, (0, 0, H - 3.1), (s * 0.6, 0, H - 2.45), 0.06, 0.09)
                m.cyl(ins, s * 0.65, 0, 0.06, 0.04, H - 2.35, H - 2.15, n=5)
            m.box(steel, -0.07, 0.07, 0.12, 0.3, H - 3.6, H - 3.2)  # cable box
        elif variant == 2:  # pole-top transformer drum
            grey = hex_color("#9aa0a8")
            m.cyl(grey, 0.5, 0, 0.36, 0.36, H - 2.5, H - 1.2, n=10, bottom=True)
            m.cyl(hex_color("#6f757d"), 0.5, 0, 0.3, 0.3, H - 1.2, H - 1.05, n=10)
            m.bar(steel, (0.12, 0, H - 1.9), (0.3, 0, H - 1.9), 0.1)
            for s in (-0.12, 0.12):
                m.cyl(ins, 0.5 + s, 0, 0.04, 0.03, H - 1.05, H - 0.8, n=4)
        elif variant == 3:  # street light arm (points to +X: toward the road)
            m.bar(steel, (0.1, 0, H - 1.4), (0.9, 0, H - 1.15), 0.09, 0.09)
            m.bar(steel, (0.9, 0, H - 1.15), (1.9, 0, H - 1.0), 0.07, 0.07)
            m.box(hex_color("#b9bdc4"), 1.6, 2.4, -0.17, 0.17, H - 1.12, H - 0.9)  # cobra head
            m.box(hex_color("#ffe9a6"), 1.7, 2.3, -0.12, 0.12, H - 1.17, H - 1.12)
            m.lit.box(LIT_COLOR, 1.65, 2.35, -0.14, 0.14, H - 1.2, H - 1.12)  # lit lens (night, see sun.py)
        # step bolts
        for i in range(3):
            m.box(steel, -0.05, 0.05, -0.17 if i % 2 else 0.12, -0.12 if i % 2 else 0.17, 2.6 + i * 0.8, 2.66 + i * 0.8)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        """Poles every ~36 m along one side of each street and along back alleys, skipping buildings."""
        bld = [Polygon(s.rings[0], s.rings[1:]).buffer(0) for n, shp in shapes_by_asset.items()
               if n.startswith("building") or n == "silo" for s in shp if s.kind == "polygon"]
        blocked = prep(unary_union(bld)) if bld else None
        existing = [s.rings[0][0] for s in shapes_by_asset.get(self.name, [])]
        out = []
        for r in shapes_by_asset.get("road", []):
            hw = r.params.get("highway")
            if r.kind != "polyline" or r.params.get("bridge"):  # no poles on an elevated deck
                continue
            alley = hw == "service" and r.params.get("service") != "parking_aisle"
            if hw not in CITY_STREETS and not alley:
                continue
            line = LineString(r.rings[0])
            if line.length < 16:
                continue
            rng = make_rng(seed, "pole", r.id)
            w = float(r.params.get("width", 6.0))
            off = (w / 2 + (0.5 if alley else 2.0))
            side = rng.choice([-1, 1])
            step = (SPACING - 2) if alley else SPACING
            d = 5.0 + rng.uniform(0, 6)
            run, idx, last_ok = r.id, 0, False
            run_start = len(out)
            while d < line.length - 4:
                x, y, tx, ty = along(line, d, side * off)
                dd = d
                d += step + rng.uniform(-3, 3)
                if blocked is not None and blocked.contains(Point(x, y)):
                    last_ok = False
                    idx += 1  # a gap in the run: no span over a building
                    continue
                if any((x - ex) ** 2 + (y - ey) ** 2 < 25 for ex, ey in existing):
                    continue
                n = idx
                idx += 1
                roadward = (ty * side, -tx * side)  # from the pole toward the road centerline
                if hw in {"secondary", "tertiary", "primary"} and n % 6 == 5 or (alley and n % 5 == 3):
                    variant = "streetlight_arm"
                elif n % 7 == 3:
                    variant = "transformer"
                else:
                    variant = "single_crossarm" if rng.random() < 0.6 else "double_crossarm"
                p = {"run": run, "idx": n, "variant": variant, "angle": lateral_angle(*roadward)}
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]], p, f"gen/pole/{r.id}/{n}", self.name))
                existing.append((x, y))
        return out


class PowerLine(AssetType):
    name = "power_line"
    layer = "utilities"
    kind = "aggregate"
    drape = False  # wires hang between pole tops: heights come from the terrain at the poles
    tile_clip = False  # a span joins two poles: never cut at a tile edge
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#d9a21b"
    params = [
        Param("width", float, 0.5, "Width of the flat guide ribbon (m)", range=(0.5, 0.5), from_osm=True),
        Param("pole_a", str, "", "Prim name of the first pole (deactivating the pole deactivates the span)", from_osm=True),
        Param("pole_b", str, "", "Prim name of the second pole", from_osm=True),
        Param("angle_a", float, 0.0, "Crossarm axis at pole A (deg, along +X rotated)", from_osm=True),
        Param("angle_b", float, 0.0, "Crossarm axis at pole B (deg)", from_osm=True),
        Param("radius", float, 0.05, "Wire radius (m)", range=(0.05, 0.05)),
    ]

    def overpass(self):
        return ['way["power"~"^(line|minor_line)$"]']

    def match(self, tags):
        return tags.get("power") in ("line", "minor_line")

    def to_guide(self, el, osm, proj):
        """One span (2-point polyline) per consecutive pair of OSM nodes."""
        pts = osm.way_points(el, proj)
        out = []
        for i in range(len(pts) - 1):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            if math.hypot(bx - ax, by - ay) < 3:
                continue
            ang = lateral_angle(-(by - ay), bx - ax)
            out.append(Shape("polyline", [[(ax, ay), (bx, by)]], {"angle_a": ang, "angle_b": ang, "width": 0.5},
                             f"way/{el['id']}" + (f"#{i}" if i else ""), self.name))
        return out

    def generate(self, shapes_by_asset, seed):
        """Join consecutive poles of each run into spans (a gap in the idx numbering breaks the run)."""
        from ..guide import prim_name

        runs: dict[str, list[Shape]] = {}
        for p in shapes_by_asset.get("utility_pole", []):
            if p.params.get("run"):
                runs.setdefault(p.params["run"], []).append(p)
        out = []
        for run, poles in sorted(runs.items()):
            poles.sort(key=lambda s: s.params["idx"])
            for a, b in zip(poles, poles[1:]):
                if b.params["idx"] != a.params["idx"] + 1:
                    continue
                pa, pb = a.rings[0][0], b.rings[0][0]
                if math.dist(pa, pb) > 60:
                    continue
                out.append(Shape("polyline", [[pa, pb]], {
                    "pole_a": prim_name(a), "pole_b": prim_name(b), "width": 0.5,
                    "angle_a": a.params["angle"], "angle_b": b.params["angle"]},
                    f"gen/span/{run}/{a.params['idx']}", self.name))
        return out

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        color = hex_color(WIRE)
        raw = Raw()
        r = float(params.get("radius", 0.05))
        for sh in shapes:
            ring = sh["rings"][0]
            sp = sh["params"]
            (ax, ay), (bx, by) = ring[0], ring[-1]
            L = math.hypot(bx - ax, by - ay)
            if L < 2:
                continue
            la = math.radians(float(sp.get("angle_a", 0.0)))
            lb = math.radians(float(sp.get("angle_b", 0.0)))
            n = max(3, round(L / 6))
            za, zb = float(ground_ctx.height(ax, ay)), float(ground_ctx.height(bx, by))  # poles stand on the terrain
            for k, (lat, dz) in enumerate(WIRES):
                sag = (0.011 + 0.0008 * k) * L
                pa = (ax + math.cos(la) * lat, ay + math.sin(la) * lat, za + POLE_H + dz)
                pb = (bx + math.cos(lb) * lat, by + math.sin(lb) * lat, zb + POLE_H + dz)
                pts = []
                for i in range(n + 1):
                    t = i / n
                    pts.append((pa[0] + (pb[0] - pa[0]) * t, pa[1] + (pb[1] - pa[1]) * t,
                                pa[2] + (pb[2] - pa[2]) * t - 4 * sag * t * (1 - t)))
                _wire(raw, pts, r)
        return [Part(raw, color)]

    def sample(self, rng):
        mk = lambda a, b, aa: {"rings": [[a, b]], "params": {"angle_a": aa, "angle_b": aa}}
        shapes = [mk((-30, -10), (5, -8), 90), mk((5, -8), (40, -6), 90), mk((-20, 15), (15, 14), 90)]
        return shapes, [(-45, -30), (50, -30), (50, 30), (-45, 30)], []


class ServiceDrop(AssetType):
    """Thin drop wires from a pole's secondary spool to a bracket high on the nearest facade."""
    name = "service_drop"
    layer = "utilities"
    kind = "aggregate"
    drape = False
    tile_clip = False  # a span joins two poles: never cut at a tile edge
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#d9a21b"
    params = [
        Param("width", float, 0.3, "Width of the flat guide ribbon (m)", range=(0.3, 0.3), from_osm=True),
        Param("pole_a", str, "", "Prim name of the pole (deactivating the pole deactivates the drop)", from_osm=True),
        Param("wall_z", float, 8.5, "Height of the wall bracket (m)", from_osm=True),
        Param("radius", float, 0.03, "Wire radius (m)", range=(0.03, 0.03)),
    ]
    MAX_DIST = 25.0
    MIN_DIST = 3.0

    def overpass(self):
        return []

    def match(self, tags):
        return False

    def generate(self, shapes_by_asset, seed):
        """Each house gets one drop from its nearest pole (<= 25 m); at most 3 drops per pole; the
        segment may not cross another building."""
        from shapely.geometry import LineString
        from shapely.ops import nearest_points
        from shapely.strtree import STRtree

        from .. import registry
        from ..guide import prim_name

        types = registry.all_types()
        poles = list(shapes_by_asset.get("utility_pole", []))
        blds, info = [], []
        for n, shp in shapes_by_asset.items():
            if not n.startswith("building") or n in ("building_industrial", "building_civic"):
                continue
            dh = next((q.default for q in types[n].params if q.name == "height"), 9.0)
            for s in shp:
                if s.kind == "polygon":
                    poly = Polygon(s.rings[0], s.rings[1:]).buffer(0)
                    if poly.is_empty:
                        continue
                    blds.append(poly)
                    info.append(float(s.params.get("height", dh)))
        allb = [Polygon(s.rings[0], s.rings[1:]).buffer(0) for n, shp in shapes_by_asset.items()
                if n.startswith("building") or n == "silo" for s in shp if s.kind == "polygon"]
        if not poles or not blds:
            return []
        tree = STRtree(allb)
        btree = STRtree(blds)
        cands = []
        for pi, p in enumerate(poles):
            pt = Point(p.rings[0][0])
            for bi in btree.query(pt.buffer(self.MAX_DIST)):
                b = blds[bi]
                q = nearest_points(b.exterior, pt)[0]
                d = pt.distance(q)
                if d < self.MIN_DIST or d > self.MAX_DIST or b.contains(pt):
                    continue
                cands.append((d, pi, bi, (q.x, q.y)))
        cands.sort()
        used_b, per_pole, out = set(), {}, []
        for d, pi, bi, (qx, qy) in cands:
            if bi in used_b or per_pole.get(pi, 0) >= 3:
                continue
            p = poles[pi]
            px, py = p.rings[0][0]
            seg = LineString([(px, py), (qx, qy)])
            ok = True
            for j in tree.query(seg):
                o = allb[j]
                if o.distance(Point(qx, qy)) < 0.05 and o.buffer(0.05).contains(Point(qx, qy)) and o.equals(blds[bi]):
                    # target building: the wire may only touch it at its end
                    if o.buffer(-0.05).intersects(seg):
                        ok = False
                elif o.intersects(seg):
                    ok = False
                if not ok:
                    break
            if not ok:
                continue
            used_b.add(bi)
            per_pole[pi] = per_pole.get(pi, 0) + 1
            wz = round(max(3.2, info[bi] - 1.0), 2)
            out.append(Shape("polyline", [[(round(px, 2), round(py, 2)), (round(qx, 2), round(qy, 2))]],
                             {"pole_a": prim_name(p), "wall_z": wz, "width": 0.3},
                             f"gen/drop/{p.params.get('run', '')}/{p.params.get('idx', 0)}/{per_pole[pi]}", self.name))
        return out

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        raw = Raw()
        m = Model()
        r = float(params.get("radius", 0.03))
        for sh in shapes:
            (ax, ay), (bx, by) = sh["rings"][0][0], sh["rings"][0][-1]
            L = math.hypot(bx - ax, by - ay)
            if L < 2:
                continue
            wz = float(sh["params"].get("wall_z", 8.5))
            ux, uy = (bx - ax) / L, (by - ay) / L
            ex, ey = bx - ux * 0.12, by - uy * 0.12  # the wire ends on the bracket, just off the wall
            ga, gb = float(ground_ctx.height(ax, ay)), float(ground_ctx.height(bx, by))
            za, zb = ga + POLE_H - 2.3, gb + wz
            n = max(3, round(L / 5))
            sag = 0.018 * L
            pts = []
            for i in range(n + 1):
                t = i / n
                pts.append((ax + (ex - ax) * t, ay + (ey - ay) * t, za + (zb - za) * t - 4 * sag * t * (1 - t)))
            _wire(raw, pts, r)
            m.box(hex_color(STEEL), min(bx, ex) - 0.06, max(bx, ex) + 0.06, min(by, ey) - 0.06, max(by, ey) + 0.06,
                  gb + wz - 0.06, gb + wz + 0.06)
        return [Part(raw, hex_color(WIRE))] + m.parts()

    def sample(self, rng):
        shapes = [{"rings": [[(-10, 0), (8, 6)]], "params": {"wall_z": 8.5}},
                  {"rings": [[(-10, 0), (6, -9)]], "params": {"wall_z": 7.0}}]
        return shapes, [(-20, -15), (20, -15), (20, 15), (-20, 15)], []


def _wire(raw: Raw, pts, r: float):
    """Triangular-section tube along the 3D polyline `pts` (closed, outward faces)."""
    rings = []
    for i, p in enumerate(pts):
        q0, q1 = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        t = _norm(_sub(q1, q0))
        s = _norm(_cross(t, (0.0, 0.0, 1.0)))
        u = _cross(s, t)
        rings.append([(p[0] + (s[0] * a + u[0] * b) * r, p[1] + (s[1] * a + u[1] * b) * r,
                       p[2] + (s[2] * a + u[2] * b) * r) for a, b in ((0.0, 1.0), (-0.87, -0.5), (0.87, -0.5))])
    for i in range(len(rings) - 1):
        for j in range(3):
            a, b = rings[i][j], rings[i][(j + 1) % 3]
            d, e = rings[i + 1][j], rings[i + 1][(j + 1) % 3]
            c = tuple((a[q] + b[q] + d[q] + e[q]) / 4 for q in range(3))
            ctr = tuple(sum(rings[i][k][q] for k in range(3)) / 3 for q in range(3))
            nrm = _cross(_sub(b, a), _sub(d, a))
            dirv = _sub(c, ctr)
            raw.poly([a, b, e, d] if nrm[0] * dirv[0] + nrm[1] * dirv[1] + nrm[2] * dirv[2] > 0 else [a, d, e, b])
    for ring, flip in ((rings[0], True), (rings[-1], False)):  # end caps
        ring = ring[::-1] if flip else ring
        raw.poly(ring)


if __name__ == "__main__":
    from .base import script_main
    script_main(UtilityPole())
