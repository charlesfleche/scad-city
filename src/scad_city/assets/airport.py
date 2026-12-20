"""Airport (YUL): runways and taxiways with markings, parked planes, terminal and hangar buildings, windsocks and helipads.

* `AirStrip` (aggregate, layer `airfield`): `aeroway=runway|taxiway|taxilane` lines. Dark asphalt ribbons (paved runways 45-61 m,
  taxiways 23 m, taxilanes 15 m; grass / dirt strips are drawn as a pale lawn band), the runway's white edge lines, dashed
  center line, threshold bars, aiming-point blocks and its **designator numbers** (7-segment glyphs read from the `ref`, `06R/24L`),
  the taxiways' yellow center line. Markings are built from the whole line (`prepare`), so every tile cuts the same pattern.
* `ParkedPlane` (instanced, `airfield`): 6 named variants (narrow-body jets with red / blue / green tails, a regional jet, a turboprop,
  a wide-body), put on `aeroway=parking_position` / `gate` nodes (nose to the terminal) or, without any, on big aprons.
* `AirBuilding` (footprint): `aeroway=terminal` (glass-fronted low terminal with a roof slab), `aeroway=hangar` / `building=hangar`
  (barrel or gable roof, big door on the short side).
* `AirProp` (instanced): `aeroway=windsock`, `aeroway=helipad` (the yellow H) and `aeroway=navigationaid` lights.
The apron itself is a ground class (`ground.py`: `aeroway=apron`, light concrete).
"""

from __future__ import annotations

import math

import shapely
import shapely.ops
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box as sbox
from shapely.ops import unary_union

from .. import ground_ctx
from ..mesh import Model, flat_parts
from ..palette import hex_color, shade
from ..trim import extrude_geom_nb
from ..util import make_rng
from . import scatter
from .base import AssetType, Param, Part, Shape
from .building import Builder, footprint_polygon, list_edges
from .ground import rings_to_polygon
from .life_util import heading

C = hex_color
ASPHALT_RUNWAY, ASPHALT_TAXI = "#4f525a", "#5e616a"
WHITE, YELLOW = "#f6f3e8", "#f4c430"
WIDTH = {"runway": 45.0, "taxiway": 23.0, "taxilane": 15.0}
PAVED = {"asphalt", "concrete", "paved", "bitumen", ""}

# ---- 7-segment glyphs for the runway numbers -------------------------------------------------
SEG = {"a": (0, 1, 1, 0), "b": (1, 1, 1, 0.5), "c": (1, 0.5, 1, 0), "d": (0, 0, 1, 0), "e": (0, 0.5, 0, 0), "f": (0, 1, 0, 0.5), "g": (0, 0.5, 1, 0.5)}
DIGITS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg",
          "9": "abcdfg", "L": "fed", "R": "abfeg", "C": "afed"}


def glyph_polygon(ch: str, w: float, h: float, s: float):
    """Polygon of one character in glyph coordinates (x right, y up, origin bottom-left), stroke width s."""
    boxes = []
    for sg in DIGITS.get(ch, ""):
        x0, y0, x1, y1 = SEG[sg]
        if x0 == x1:  # vertical bar
            xx = x0 * (w - s)
            boxes.append(sbox(xx, min(y0, y1) * (h - s), xx + s, max(y0, y1) * (h - s) + s))
        else:  # horizontal bar
            yy = y0 * (h - s)
            boxes.append(sbox(0, yy, w, yy + s))
    if ch == "R":
        boxes.append(Polygon([(w * 0.35, h * 0.5), (w * 0.35 + s, h * 0.5), (w, 0), (w - s, 0)]))
    return unary_union(boxes) if boxes else Polygon()


def label_polygon(text: str, c, up, right, w=6.0, h=13.0, s=1.6, gap=2.0):
    """The characters of `text` side by side, centered on `c`, as one world polygon (glyph y along `up`, x along `right`)."""
    n = len(text)
    total = n * w + (n - 1) * gap
    out = []
    for i, ch in enumerate(text):
        g = glyph_polygon(ch, w, h, s)
        if g.is_empty:
            continue
        x0 = -total / 2 + i * (w + gap)
        # glyph (x, y) -> world: c + (x0 + x) * right + (y - h / 2) * up  (an affine map keeps the holes of 0, 6, 8, 9)
        mat = [right[0], up[0], right[1], up[1], c[0] + x0 * right[0] - h / 2 * up[0], c[1] + x0 * right[1] - h / 2 * up[1]]
        out.append(affinity.affine_transform(g, mat))
    return unary_union(out)


def frame(p0, p1):
    d = (p1[0] - p0[0], p1[1] - p0[1])
    L = math.hypot(*d) or 1.0
    d = (d[0] / L, d[1] / L)
    return d, (d[1], -d[0])  # forward, right


def at(p, d, r, s, t):
    """Point p + s along the forward axis d and t to the right (r)."""
    return (p[0] + d[0] * s + r[0] * t, p[1] + d[1] * s + r[1] * t)


def rect(p, d, r, s0, s1, t0, t1):
    return Polygon([at(p, d, r, s0, t0), at(p, d, r, s1, t0), at(p, d, r, s1, t1), at(p, d, r, s0, t1)])


class AirStrip(AssetType):
    name = "air_strip"
    layer = "airfield"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#4f525a"
    tile_clip = True
    params = [
        Param("aeroway", str, "taxiway", "runway | taxiway | taxilane", choices=["runway", "taxiway", "taxilane"], from_osm=True),
        Param("ref", str, "", "Designators of a runway, e.g. 06R/24L", from_osm=True),
        Param("surface", str, "asphalt", "Surface tag: asphalt, concrete, grass...", from_osm=True),
    ]

    def overpass(self):
        return ['way["aeroway"~"^(runway|taxiway|taxilane)$"]']

    def match(self, tags):
        return tags.get("aeroway") in ("runway", "taxiway", "taxilane")

    def osm_params(self, tags):
        out = {"aeroway": tags["aeroway"], "surface": tags.get("surface", "asphalt")}
        try:
            out["width"] = float(str(tags.get("width", "")).split()[0])
        except (ValueError, IndexError):
            out["width"] = WIDTH[tags["aeroway"]]
        if tags.get("ref"):
            out["ref"] = tags["ref"]
        return out

    def prepare(self, by_type):
        """Whole-line copy (island meters) in every shape: tiles cut the same markings from the same line."""
        for s in by_type.get("air_strip", []):
            if s.kind == "polyline" and len(s.rings[0]) > 1:
                s.params["full"] = [[round(x, 2), round(y, 2)] for x, y in s.rings[0]]

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        ox, oy = ground_ctx._state["ox"], ground_ctx._state["oy"]
        terrain = ground_ctx.active()
        parts: list[Part] = []
        layers: dict[tuple, list] = {}
        runways, yellow = [], []

        def add(geom, z, color):
            layers.setdefault((z, color), []).append(geom)

        for sh in shapes:
            p = sh["params"]
            kind = p.get("aeroway", "taxiway")
            pts = [(x - ox, y - oy) for x, y in p.get("full", sh["rings"][0])] if (terrain and p.get("full")) else sh["rings"][0]
            line = LineString(pts)
            if line.length < 1.0:
                continue
            w = float(p.get("width") or WIDTH.get(kind, 20))
            surface = p.get("surface", "asphalt")
            cap = dict(cap_style=2, join_style=1, quad_segs=2)
            if surface not in PAVED:  # grass / dirt strip
                add(line.buffer(w / 2, **cap), 0.04, "#b8d484")
                continue
            body = line.buffer(w / 2, **cap)
            if kind == "runway":  # runways lie over the taxiways that cross them
                add(body, 0.09, ASPHALT_RUNWAY)
                runways.append(body)
                self.runway_marks(line, w, p.get("ref", ""), add)
            else:
                add(body, 0.085, ASPHALT_TAXI)
                yellow.append(line.buffer(0.5, cap_style=2))
        if yellow:  # taxiway center lines stop at the runway edge
            y = unary_union(yellow)
            add(y.difference(unary_union(runways).buffer(0.5)) if runways else y, 0.1, YELLOW)
        for (z, color), geoms in sorted(layers.items(), key=lambda kv: kv[0][0]):
            g = unary_union(geoms).intersection(ext)
            if g.is_empty:
                continue
            g = g.buffer(0).simplify(0.05)
            if terrain:
                g = shapely.segmentize(g, 8.0)
            parts += flat_parts(g, z, C(color))
        return parts

    @staticmethod
    def runway_marks(line, w, ref, add):
        L = line.length
        if L < 120:
            return
        pts = list(line.coords)
        d0, r0 = frame(pts[0], pts[min(2, len(pts) - 1)] if len(pts) > 2 else pts[-1])
        d1, r1 = frame(pts[-1], pts[-3] if len(pts) > 2 else pts[0])  # looking back along the line from the far end
        white = []
        # edge lines
        for off in (-w / 2 + 1.2, w / 2 - 1.2):
            white.append(line.offset_curve(off, join_style=2))
        edges = []
        for g in white:
            gg = [g] if g.geom_type == "LineString" else list(getattr(g, "geoms", []))
            edges += [x.buffer(0.45, cap_style=2) for x in gg]
        # center dashes (36 m dash, 24 m gap), keeping 360 m clear at each end for thresholds and numbers
        dashes, s = [], 300.0
        while s + 36 < L - 300.0:
            seg = shapely.ops.substring(line, s, s + 36)
            dashes.append(seg.buffer(0.7, cap_style=2))
            s += 60.0
        add(unary_union(edges + dashes), 0.11, WHITE)
        marks = []
        for end, p, d, r in ((0, pts[0], d0, r0), (1, pts[-1], d1, r1)):
            # threshold bars (8 per side pair), 12 m from the end
            n = 6
            for i in range(n):
                for sgn in (-1, 1):
                    t = sgn * (3.0 + i * min(5.0, (w / 2 - 6) / n))
                    marks.append(rect(p, d, r, 12, 42, t - 0.9, t + 0.9))
            # aiming point blocks at ~300 m
            for sgn in (-1, 1):
                marks.append(rect(p, d, r, 300, 340, sgn * (w * 0.2) - 3.5 + (0 if sgn > 0 else 0), sgn * (w * 0.2) + 3.5))
            # touchdown zone bars at 150 m, 450 m
            for s0 in (150, 450):
                for sgn in (-1, 1):
                    for k in (0, 1):
                        marks.append(rect(p, d, r, s0, s0 + 22, sgn * (w * 0.28 + k * 2.6) - 0.7, sgn * (w * 0.28 + k * 2.6) + 0.7))
            # designator numbers: top of the glyphs points down the runway; the letter sits below the digits
            names = (ref.split("/") + ["", ""])[:2] if ref else ["", ""]
            nm = names[end]
            if nm:
                digits = "".join(ch for ch in nm if ch.isdigit())
                letters = "".join(ch for ch in nm if ch.isalpha())
                if digits:
                    marks.append(label_polygon(digits, at(p, d, r, 70.0, 0), d, r, w=min(7.5, w * 0.12), h=min(16.0, w * 0.26), s=min(2.0, w * 0.035)))
                if letters:
                    marks.append(label_polygon(letters, at(p, d, r, 48.0, 0), d, r, w=min(7.5, w * 0.12), h=min(16.0, w * 0.26), s=min(2.0, w * 0.035)))
        add(unary_union(marks), 0.115, WHITE)

    def sample(self, rng):
        rw = [(-60, -20), (60, 12)]
        sh = [{"rings": [rw], "params": {"aeroway": "runway", "width": 28.0, "ref": "06R/24L", "surface": "asphalt"}},
              {"rings": [[(-50, 0), (-20, 30), (30, 30)]], "params": {"aeroway": "taxiway", "width": 12.0}}]
        return sh, [(-70, -40), (70, -40), (70, 50), (-70, 50)], []


# ---- planes ----------------------------------------------------------------------------------
PLANES = ["narrowbody_red_tail", "narrowbody_blue_tail", "narrowbody_green_tail", "regional_jet", "turboprop", "widebody_white"]
TAILS = {"narrowbody_red_tail": "#d3262e", "narrowbody_blue_tail": "#1f5fb0", "narrowbody_green_tail": "#2fa05a", "regional_jet": "#f2a32e",
         "turboprop": "#2f78c8", "widebody_white": "#1f3f7a"}


def build_plane(m: Model, kind: str):
    """A chunky toy airliner, nose to +Y, wheels on z = 0: fat fuselage, light-grey swept wings, a big colored fin."""
    white, grey = C("#f7f5ef"), C("#d3d8e0")
    tail = C(TAILS[kind])
    base = kind.split("_")[0]
    L, R, span, eng = {"narrowbody": (38, 2.7, 36, 2), "regional": (29, 2.2, 27, 2), "turboprop": (23, 1.9, 28, 2),
                       "widebody": (64, 4.1, 60, 4)}[base]
    nose, tailx = L * 0.5, -L * 0.5
    zc = R + 1.4 + (0.5 if base == "turboprop" else 0.0)  # fuselage axis height
    m.tube(white, (0, tailx + L * 0.14, zc), (0, nose - L * 0.12, zc), R, R, n=8)
    m.tube(white, (0, nose - L * 0.12, zc), (0, nose, zc - 0.2), R, R * 0.4, n=8)  # nose
    m.tube(tail, (0, tailx + L * 0.14, zc), (0, tailx - 0.3, zc + R * 0.8), R, R * 0.35, n=8)  # painted tail cone
    m.tube(grey, (0, tailx + L * 0.22, zc - R * 0.7), (0, nose - L * 0.18, zc - R * 0.7), R * 0.8, R * 0.8, n=6)  # belly fairing
    m.box(C("#33465e"), -R * 0.6, R * 0.6, nose - L * 0.09, nose - L * 0.065, zc + R * 0.2, zc + R * 0.6)  # cockpit windows
    for sx in (-1, 1):  # passenger window band
        m.box(C("#33465e"), sx * (R * 0.96) - 0.05, sx * (R * 0.96) + 0.05, tailx + L * 0.22, nose - L * 0.2, zc + R * 0.22, zc + R * 0.45)
        m.box(tail, sx * (R * 0.97) - 0.04, sx * (R * 0.97) + 0.04, tailx + L * 0.22, nose - L * 0.2, zc + R * 0.05, zc + R * 0.18)  # cheat line
    # swept wings, thick and light grey
    root_y, wing_z = L * 0.0, zc - R * 0.55
    th = R * 0.34
    for sx in (-1, 1):
        s = span / 2
        pts = [(sx * R * 0.5, root_y + L * 0.14, wing_z), (sx * s, root_y - L * 0.22, wing_z + 0.8), (sx * s, root_y - L * 0.31, wing_z + 0.8),
               (sx * R * 0.5, root_y - L * 0.14, wing_z)]
        m.solid(grey, pts + [(x, y, z + th * (1.0 if i < 1 or i > 2 else 0.4)) for i, (x, y, z) in enumerate(pts)],
                [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])
        m.box(tail, sx * s - 0.12, sx * s + 0.12, root_y - L * 0.3, root_y - L * 0.22, wing_z + 0.8, wing_z + 1.9)  # winglet
        st = span * 0.19  # horizontal stabilizer
        m.solid(grey, [(sx * 0.6, tailx + L * 0.1, zc + R * 0.5), (sx * st, tailx - 0.2, zc + R * 0.5 + 0.2), (sx * st, tailx - 2.8, zc + R * 0.5 + 0.2),
                       (sx * 0.6, tailx - 0.8, zc + R * 0.5), (sx * 0.6, tailx + L * 0.1, zc + R * 0.5 + 0.5), (sx * st, tailx - 0.2, zc + R * 0.5 + 0.7),
                       (sx * st, tailx - 2.8, zc + R * 0.5 + 0.7), (sx * 0.6, tailx - 0.8, zc + R * 0.5 + 0.5)],
                [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])
    # engines
    ex = [span * 0.2] if eng == 2 else [span * 0.17, span * 0.34]
    for xx in ex:
        for sx in (-1, 1):
            if base == "turboprop":
                m.tube(grey, (sx * xx, root_y - 2.0, wing_z + 1.0), (sx * xx, root_y + 3.6, wing_z + 0.8), 1.0, 0.8, n=6)
                m.box(C("#2a2a2e"), sx * xx - 2.6, sx * xx + 2.6, root_y + 3.7, root_y + 3.85, wing_z + 0.8 - 2.6, wing_z + 0.8 + 2.6)  # prop disc
            else:
                m.tube(C("#c4c9d2"), (sx * xx, root_y - L * 0.02, wing_z - R * 0.45), (sx * xx, root_y + L * 0.13, wing_z - R * 0.45), R * 0.62, R * 0.55, n=7)
                m.tube(C("#2a2a2e"), (sx * xx, root_y + L * 0.13, wing_z - R * 0.45), (sx * xx, root_y + L * 0.135, wing_z - R * 0.45), R * 0.44, R * 0.44, n=7)
    # vertical fin (the colored tail)
    fh, z0 = R * 3.3, zc + R * 0.55
    m.solid(tail, [(-0.25, tailx + L * 0.12, z0), (0.25, tailx + L * 0.12, z0), (0.25, tailx - 1.0, z0), (-0.25, tailx - 1.0, z0),
                   (-0.18, tailx - 4.2, z0 + fh), (0.18, tailx - 4.2, z0 + fh), (0.18, tailx - 6.2, z0 + fh), (-0.18, tailx - 6.2, z0 + fh)],
            [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])
    dark = C("#2a2a2e")
    for x, y in ((0, nose - L * 0.16), (-R * 0.7, -L * 0.04), (R * 0.7, -L * 0.04)):
        m.cyl(dark, x, y, 0.55, 0.55, 0, zc - R * 0.7, n=5)


class ParkedPlane(AssetType):
    name = "parked_plane"
    layer = "airfield"
    kind = "instanced"
    geometry = "point"
    guide_color = "#dcdad2"
    guide_radius = 4.0
    tolerance = 0.3
    angular = 1.2
    variant_names = PLANES
    variant_count = len(PLANES)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg): the nose looks to +Y", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["aeroway"~"^(parking_position|gate)$"]']

    def build(self, params, variant, rng):
        m = Model()
        build_plane(m, PLANES[variant % len(PLANES)])
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        pos = [s for s in shapes_by_asset.get("air_prop", []) if s.params.get("variant") == "stand_marker"]
        aprons = scatter.ground_polys(shapes_by_asset, {"apron"})
        terms = [rings_to_polygon(s.rings) for s in shapes_by_asset.get("air_building", []) if s.params.get("variant") == "terminal_glass"]
        tcent = [t.centroid for t in terms]
        clip = scatter.current_clip()
        out, taken = [], []
        rng = make_rng(seed, "planes")
        apron_u = unary_union([p for _, p in aprons]).buffer(8.0) if aprons else None
        for s in sorted(pos, key=lambda s: s.id):
            x, y = s.rings[0][0]
            if apron_u is not None and not apron_u.contains(Point(x, y)):
                continue  # a stand mapped outside every apron polygon: no plane
            if any((x - tx) ** 2 + (y - ty) ** 2 < 34.0 ** 2 for tx, ty in taken) or scatter.hash01(int(x), int(y), 7) < 0.25:
                continue  # one plane per stand: the mapped positions of big and small stands overlap
            taken.append((x, y))  # (decided from the whole data set, so that every tile agrees)
            if clip is not None and not (clip[0] <= x < clip[2] and clip[1] <= y < clip[3]):
                continue
            ang = self.stand_heading(x, y, terms, shapes_by_asset, make_rng(seed, "plane-heading", s.id))
            out.append(self.plane(x, y, ang, s.id, make_rng(seed, "plane", s.id)))
        # big aprons without any mapped stand: a few planes on a lattice
        if not pos:
            avoid = scatter.avoid_geometry(shapes_by_asset, roads=False, buildings=True, building_pad=18.0)
            for g, poly in aprons:
                if poly.area < 40000:
                    continue
                xs, ys, ci, cj = scatter.lattice(poly.buffer(-25), 75.0, salt=91, jitter=0.15, avoid=avoid)
                for x, y, i, j in zip(xs, ys, ci, cj):
                    if scatter.hash01(i, j, 5) > 0.35:
                        continue
                    ang = round(float(scatter.hash01(i, j, 6)) * 4 * 90 % 360, 1)
                    out.append(self.plane(float(x), float(y), ang, f"{g.id}/{i}_{j}", make_rng(seed, "plane", g.id, i, j)))
        return out

    def plane(self, x, y, ang, sid, rng):
        var = rng.choices(PLANES, [24, 22, 12, 18, 8, 16])[0]
        return Shape("point", [[(round(x, 2), round(y, 2))]], {"variant": var, "angle": ang}, f"gen/plane/{sid}", self.name)

    @staticmethod
    def stand_heading(x, y, terms, shapes_by_asset, rng):
        """Nose to the closest terminal wall (planes park nose-in), else along the nearest taxi line's normal."""
        best, tgt = 1e9, None
        for t in terms:
            d = t.distance(Point(x, y))
            if d < best:
                best = d
                q = shapely.ops.nearest_points(t, Point(x, y))[0]
                tgt = (q.x - x, q.y - y)
        if tgt is not None and best < 400 and math.hypot(*tgt) > 1:
            return heading(*tgt)
        return round(rng.choice([0, 90, 180, 270]) + rng.uniform(-6, 6), 1)


# ---- buildings -------------------------------------------------------------------------------
class AirBuilding(AssetType):
    name = "air_building"
    layer = "airfield"
    kind = "footprint"
    geometry = "polygon"
    guide_color = "#c9c6bc"
    variant_names = ["terminal_glass", "hangar_arched", "hangar_gable", "cargo_shed"]
    variant_count = 4
    sample_scale = 2.5
    params = [Param("height", float, 12.0, "Wall height (m)", range=(10.0, 16.0), from_osm=True)]

    def overpass(self):
        return ['nwr["aeroway"~"^(terminal|hangar)$"]', 'nwr["building"="hangar"]']

    def match(self, tags):
        return tags.get("aeroway") in ("terminal", "hangar") or tags.get("building") == "hangar"

    def osm_params(self, tags):
        out = {}
        try:
            out["height"] = float(str(tags["height"]).split()[0])
        except (KeyError, ValueError):
            pass
        return out

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        tags = el.get("tags", {})
        for s in out:
            s.params["variant"] = "terminal_glass" if tags.get("aeroway") == "terminal" else (
                "hangar_gable" if (int(el["id"]) % 3 == 0) else "hangar_arched")
        return [s for s in out if Polygon(s.rings[0]).area > 40]

    def build(self, params, variant, rng):
        poly = footprint_polygon(params)
        h = float(params["height"])
        b = Builder()
        parts: list[Part] = []
        name = self.variant_names[variant % 4]
        if name == "terminal_glass":
            h = min(max(h, 10.0), 18.0)
            parts += [Part(s, C("#d8d6ce")) for s in extrude_geom_nb(poly, 0, h, top=False)]
            parts += [Part(s, C("#8a8e96")) for s in extrude_geom_nb(poly.buffer(1.8, join_style=2), h, h + 0.9)]  # roof slab
            for e in list_edges(poly):
                if e.L < 8:
                    continue
                b.quad(e.a, e.t, e.n, 1.0, e.L - 1.0, 0.06, 3.0, h - 1.5, C("#2f5f8a"))  # glass curtain wall
                k = int(e.L / 9)
                for i in range(1, k):
                    b.quad(e.a, e.t, e.n, i * e.L / k - 0.2, i * e.L / k + 0.2, 0.08, 3.0, h - 1.5, C("#e6e4dc"))  # mullions
            return parts + b.parts()
        r = poly.minimum_rotated_rectangle
        c = list(r.exterior.coords)[:4] if r.geom_type == "Polygon" else None
        if c is None:
            return [Part(s, C("#b8bcc2")) for s in extrude_geom_nb(poly, 0, h)]
        e0, e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1]), (c[2][0] - c[1][0], c[2][1] - c[1][1])
        long_e, short_e = (e0, e1) if math.hypot(*e0) >= math.hypot(*e1) else (e1, e0)
        L, W = math.hypot(*long_e), math.hypot(*short_e)
        t = (long_e[0] / L, long_e[1] / L)
        n = (-t[1], t[0])
        o = (r.centroid.x, r.centroid.y)
        h = min(max(h, 8.0), 20.0)
        wall = C("#b8bcc2" if name != "cargo_shed" else "#c9b8a0")
        roof = C("#8f96a0" if name != "cargo_shed" else "#9a6a52")
        b.box(o, t, n, -L / 2, L / 2, -W / 2, W / 2, 0.0, h * 0.6, wall, skip=("top",))
        if name == "hangar_arched":
            k = 8
            prof = [(math.cos(math.pi * i / k) * W / 2, h * 0.6 + math.sin(math.pi * i / k) * h * 0.55) for i in range(k + 1)]
            raw = b._r(roof)

            def P(s, rr, z):
                return (o[0] + t[0] * s + n[0] * rr, o[1] + t[1] * s + n[1] * rr, z)
            for i in range(k):
                quad = [P(-L / 2, prof[i][0], prof[i][1]), P(L / 2, prof[i][0], prof[i][1]), P(L / 2, prof[i + 1][0], prof[i + 1][1]), P(-L / 2, prof[i + 1][0], prof[i + 1][1])]
                raw.poly(quad)
                raw.poly(quad[::-1])
            for s in (-L / 2, L / 2):
                gab = [P(s, rr, z) for rr, z in prof]
                wr = b._r(wall)
                wr.poly(gab)
                wr.poly(gab[::-1])
        else:
            ridge = h * 0.6 + W * 0.12
            for sg in (-1, 1):
                b.solid([(o[0] + t[0] * s + n[0] * rr, o[1] + t[1] * s + n[1] * rr, z) for s, rr, z in
                         ((-L / 2, sg * W / 2, h * 0.6), (L / 2, sg * W / 2, h * 0.6), (L / 2, 0, ridge), (-L / 2, 0, ridge),
                          (-L / 2, sg * W / 2, h * 0.6 - 0.2), (L / 2, sg * W / 2, h * 0.6 - 0.2), (L / 2, 0, ridge - 0.2), (-L / 2, 0, ridge - 0.2))],
                        [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]], roof)
        # big door on one short side
        o2 = (o[0] + t[0] * (L / 2 + 0.06), o[1] + t[1] * (L / 2 + 0.06))
        b.quad(o2, n, t, -W * 0.4, W * 0.4, 0.0, 0.0, h * 0.5, C("#3a424e"))
        b.quad(o2, n, t, -W * 0.4, W * 0.4, 0.0, h * 0.5, h * 0.55, C("#c64a3a"))
        return b.parts()

    def sample(self, rng):  # not used (footprint types: the sheet draws its own samples)
        return None


# ---- small airfield props --------------------------------------------------------------------
PROPS = ["windsock", "helipad_h", "stand_marker", "beacon"]


class AirProp(AssetType):
    name = "air_prop"
    layer = "airfield"
    kind = "instanced"
    geometry = "point"
    guide_color = "#f4c430"
    guide_radius = 2.0
    tolerance = 0.2
    angular = 1.2
    variant_names = PROPS
    variant_count = len(PROPS)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['nwr["aeroway"~"^(windsock|helipad|parking_position|gate|navigationaid)$"]']

    def match(self, tags):
        return tags.get("aeroway") in ("windsock", "helipad", "parking_position", "gate")

    def to_guide(self, el, osm, proj):
        from .props import locate
        pt = locate(el, osm, proj)
        if pt is None:
            return []
        a = el["tags"]["aeroway"]
        var = {"windsock": "windsock", "helipad": "helipad_h"}.get(a, "stand_marker")
        return [Shape("point", [[(round(pt.x, 2), round(pt.y, 2))]], {"variant": var}, f"{el['type']}/{el['id']}", self.name)]

    def build(self, params, variant, rng):
        m = Model()
        name = PROPS[variant % len(PROPS)]
        if name == "windsock":
            m.cyl(C("#c9c6bc"), 0, 0, 0.25, 0.18, 0, 7.0, n=5)
            for i, col in enumerate(("#f26a2a", "#f6f3e8", "#f26a2a", "#f6f3e8")):
                x0 = 0.3 + i * 0.9
                m.tube(C(col), (x0, 0, 7.0 - i * 0.12), (x0 + 0.9, 0, 7.0 - i * 0.22), 0.65 - i * 0.12, 0.55 - i * 0.12, n=6, caps=False)
        elif name == "helipad_h":
            m.box(C("#8f939b"), -6, 6, -6, 6, 0.0, 0.06)
            m.box(C("#f4c430"), -3.2, -2.2, -3.4, 3.4, 0.06, 0.1)
            m.box(C("#f4c430"), 2.2, 3.2, -3.4, 3.4, 0.06, 0.1)
            m.box(C("#f4c430"), -2.2, 2.2, -0.5, 0.5, 0.06, 0.1)
        elif name == "beacon":
            m.cyl(C("#c9c6bc"), 0, 0, 0.3, 0.3, 0, 3.0, n=5)
            m.blob(C("#8fe0a0"), (0, 0, 3.3), 0.5, 0.5, 0.5, n=6, rings=3)
        else:  # stand marker: a small yellow lead-in disc (planes stand on it)
            m.cyl(C("#f4c430"), 0, 0, 0.7, 0.7, 0.0, 0.05, n=8)
        return m.parts()


if __name__ == "__main__":
    from .base import script_main
    script_main(AirStrip())
