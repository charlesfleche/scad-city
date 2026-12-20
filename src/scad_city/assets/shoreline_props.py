"""Beaches, marinas, piers and wetlands (ISLAND-ANALYSIS section 11).

* Ground: `natural=beach` / `natural=sand` are pale sand, `natural=wetland` a muddy teal-green, `leisure=marina` a boardwalk-grey apron
  (`ground.py`, the water polygons cut out of them).
* `BeachProp` (instanced, layer `shore`): beach umbrellas (red / blue / yellow / striped) with towels, lifeguard chairs, beach balls, scattered
  on `natural=beach` polygons (lattice, clustered by noise).
* `Pontoon` (instanced, `on_water`): floating finger pontoons and a main walkway, laid out as a comb inside every `leisure=marina` polygon
  (the part that is water); `MooredBoat` (a `Boat` that reuses the models of `boats.py`) fills the slips between the fingers, bow to the pier.
* `Pier` (aggregate): `man_made=pier` lines as plank decks on piles over the water (or a boardwalk on land), with bollards.
* `ReedClump` (instanced): reeds and cattails in the `natural=wetland` polygons, in patches.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from .. import ground_ctx
from ..mesh import Model, extrude_geom
from ..palette import hex_color, shade
from ..trim import extrude_geom_nb
from ..util import make_rng
from . import scatter
from .base import AssetType, Param, Part, Shape
from .boats import BOATS, Boat, Lift, MOORED_MIX
from .ground import rings_to_polygon
from .life_util import heading, oriented_box, pick_weighted
from .water import WATER_LEVEL

C = hex_color

# ---- beach props -----------------------------------------------------------------------------
BEACH = ["umbrella_red", "umbrella_blue", "umbrella_yellow", "umbrella_striped", "lifeguard_chair", "towel_pair", "beach_ball"]


class BeachProp(AssetType):
    name = "beach_prop"
    layer = "shore"
    kind = "instanced"
    geometry = "point"
    guide_color = "#e5453b"
    guide_radius = 1.2
    tolerance = 0.2
    angular = 1.2
    variant_names = BEACH
    variant_count = len(BEACH)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return []

    def build(self, params, variant, rng):
        m = Model()
        name = BEACH[variant % len(BEACH)]
        pole = C("#f4f1e6")
        if name.startswith("umbrella"):
            cols = {"umbrella_red": ("#e5453b", "#f4f1e6"), "umbrella_blue": ("#3f78c8", "#f4f1e6"),
                    "umbrella_yellow": ("#f2c230", "#f08a2c"), "umbrella_striped": ("#e5453b", "#f4f1e6")}[name]
            m.cyl(pole, 0, 0, 0.05, 0.05, 0.0, 2.4, n=4)
            n = 8
            for i in range(n):  # canopy: 8 wedges alternating colors
                a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
                col = C(cols[i % 2])
                m.solid(col, [(0, 0, 2.7), (math.cos(a0) * 1.5, math.sin(a0) * 1.5, 2.2), (math.cos(a1) * 1.5, math.sin(a1) * 1.5, 2.2), (0, 0, 2.2)],
                        [[0, 1, 2], [3, 2, 1], [0, 1, 3], [0, 2, 3]])
            m.box(C("#f4f1e6" if name != "umbrella_striped" else "#3f78c8"), 1.3, 2.3, -0.4, 0.4, 0.0, 0.05)  # towel
        elif name == "lifeguard_chair":
            wood, red = C("#f4f1e6"), C("#e5453b")
            for sx in (-0.5, 0.5):
                m.bar(wood, (sx, -0.5, 0.0), (sx, -0.2, 2.2), 0.12, 0.12)
                m.bar(wood, (sx, 0.5, 0.0), (sx, 0.2, 2.2), 0.12, 0.12)
            m.box(wood, -0.65, 0.65, -0.35, 0.35, 2.2, 2.3)
            m.box(red, -0.65, 0.65, -0.45, -0.3, 2.3, 3.0)  # backrest
            m.box(red, -0.7, 0.7, -0.6, 0.5, 3.4, 3.5)  # roof
            for sx in (-0.6, 0.6):
                m.bar(wood, (sx, 0.4, 2.3), (sx, 0.4, 3.4), 0.06, 0.06)
            m.bar(wood, (0, 0.6, 0.0), (0, 0.45, 2.2), 0.08, 0.08)
        elif name == "towel_pair":
            m.box(C("#3f78c8"), -1.2, -0.3, -0.45, 0.45, 0.0, 0.04)
            m.box(C("#f08a2c"), 0.3, 1.2, -0.45, 0.45, 0.0, 0.04)
            m.blob(C("#e8b890"), (-0.7, 0.0, 0.18), 0.4, 0.15, 0.13, n=6, rings=3)
        else:
            m.blob(C("#e5453b"), (0, 0, 0.35), 0.35, 0.35, 0.35, n=8, rings=4, color_top=C("#f2c230"))
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        beaches = scatter.ground_polys(shapes_by_asset, {"beach"})
        if not beaches:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=2.0, path_pad=1.5, building_pad=2.5, water=True, water_pad=1.5)
        sal = int(seed) % 9973
        out = []
        for g, poly in beaches:
            if poly.area < 300:
                continue
            xs, ys, ci, cj = scatter.lattice(poly.buffer(-1.0), 9.0, salt=sal + 71, jitter=0.4, avoid=avoid)
            clump = scatter.vnoise_arr(xs, ys, 40.0, sal + 72)
            for x, y, i, j, cl in zip(xs, ys, ci, cj, clump):
                h = float(scatter.hash01(i, j, sal + 73))
                if h > 0.5 * cl * 1.8:
                    continue
                v = BEACH[int(scatter.hash01(i, j, sal + 74) * 7) % 7]
                if v == "lifeguard_chair" and scatter.hash01(i, j, sal + 75) > 0.1:
                    v = "umbrella_red"
                out.append(Shape("point", [[(round(float(x), 2), round(float(y), 2))]],
                                 {"variant": v, "angle": round(float(scatter.hash01(i, j, sal + 76)) * 360, 1)},
                                 f"scatter/beach/{g.id}/{int(i)}_{int(j)}", self.name))
        return out


# ---- marinas ---------------------------------------------------------------------------------
PONTOONS = ["finger_pontoon", "walkway_pontoon", "main_pier_pontoon"]
SIZES = {"finger_pontoon": (1.4, 10.0), "walkway_pontoon": (2.4, 24.0), "main_pier_pontoon": (3.2, 40.0)}


def deck(m: Model, w: float, L: float):
    """A floating pontoon: grey float body, wooden deck, cleats; centered on the origin, long side along Y, waterline at 0."""
    lift = Lift(m)
    lift.box(C("#8f959e"), -w / 2, w / 2, -L / 2, L / 2, -0.35, 0.05)
    lift.box(C("#c9a06a"), -w / 2 + 0.08, w / 2 - 0.08, -L / 2 + 0.05, L / 2 - 0.05, 0.05, 0.22)
    for y in np.arange(-L / 2 + 1.5, L / 2, 3.0):
        for sx in (-1, 1):
            lift.box(C("#2a2a2e"), sx * (w / 2 - 0.2) - 0.07, sx * (w / 2 - 0.2) + 0.07, y - 0.1, y + 0.1, 0.22, 0.42)


class Pontoon(AssetType):
    name = "pontoon"
    layer = "shore"
    kind = "instanced"
    geometry = "point"
    on_water = True
    guide_color = "#c9a06a"
    guide_radius = 1.5
    tolerance = 0.2
    angular = 1.2
    variant_names = PONTOONS
    variant_count = 3
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg): the long side runs along Y", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['nwr["leisure"="marina"]']

    def build(self, params, variant, rng):
        m = Model()
        w, L = SIZES[PONTOONS[variant % 3]]
        deck(m, w, L)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        return marina_layout(shapes_by_asset, seed)[0]


def marina_layout(shapes_by_asset, seed):
    """([pontoon Shapes], [(x, y, angle, boat variant)] slips) for every marina polygon (cached per `shapes_by_asset`)."""
    key = ("marina", id(shapes_by_asset))
    if key in scatter._cache:
        return scatter._cache[key]
    from .farmland import rotated_grid  # noqa: F401  (kept for symmetry with the other layouts)
    marinas = scatter.ground_polys(shapes_by_asset, {"marina"})
    water = [rings_to_polygon(s.rings) for s in shapes_by_asset.get("water", []) if s.kind == "polygon"]
    wu = unary_union([w if w.is_valid else w.buffer(0) for w in water]) if water else None
    clip = scatter.current_clip()
    pontoons, slips = [], []
    if wu is not None:
        for g, poly in marinas:
            area = poly.intersection(wu)
            if area.is_empty or area.area < 800:
                continue
            area = max(getattr(area, "geoms", [area]), key=lambda a: a.area).buffer(-2.0)
            if area.is_empty or area.area < 500:
                continue
            ang = scatter.long_axis_angle(area)
            rng = make_rng(seed, "marina", g.id)
            a = math.radians(ang)
            ux, uy = math.cos(a), math.sin(a)      # along the marina
            vx, vy = -uy, ux                        # across
            c = area.centroid
            rect = area.minimum_rotated_rectangle
            xs = [p[0] for p in rect.exterior.coords]
            ys = [p[1] for p in rect.exterior.coords]
            half_l = max(abs((px - c.x) * ux + (py - c.y) * uy) for px, py in zip(xs, ys))
            half_w = max(abs((px - c.x) * vx + (py - c.y) * vy) for px, py in zip(xs, ys))
            # a main walkway along the long axis, fingers across it every 8.5 m (slips between them)
            nwalk = max(1, int(half_l * 2 // 38))
            for k in range(nwalk):
                s = -half_l + (k + 0.5) * (2 * half_l) / nwalk
                p = (c.x + ux * s, c.y + uy * s)
                if area.contains(Point(p)):
                    pontoons.append(Shape("point", [[(round(p[0], 2), round(p[1], 2))]], {"variant": "main_pier_pontoon", "angle": round((ang + 90) % 360, 1)},
                                          f"gen/pontoon/{g.id}/w{k}", "pontoon"))
            step = 8.6
            s = -half_l + 6
            fi = 0
            while s < half_l - 3:
                for side in (-1, 1):
                    L = 10.0
                    ctr = (c.x + ux * s + vx * side * (1.6 + L / 2), c.y + uy * s + vy * side * (1.6 + L / 2))
                    fb = oriented_box(ctr[0], ctr[1], heading(vx, vy), 1.4, L)
                    if area.buffer(1.0).contains(fb):
                        pontoons.append(Shape("point", [[(round(ctr[0], 2), round(ctr[1], 2))]],
                                              {"variant": "finger_pontoon", "angle": round(heading(vx, vy), 1)},
                                              f"gen/pontoon/{g.id}/f{fi}{'a' if side > 0 else 'b'}", "pontoon"))
                        # the slip: the berth to the next finger, a boat in about 60 %
                        if rng.random() < 0.62:
                            v = pick_weighted(rng, [m for m in MOORED_MIX if m[0] not in ("tour_boat",)])
                            _, bl, bw = BOATS[v]
                            bx = c.x + ux * (s + step / 2) + vx * side * (1.6 + bl / 2 + 0.3)
                            by = c.y + uy * (s + step / 2) + vy * side * (1.6 + bl / 2 + 0.3)
                            box = oriented_box(bx, by, heading(vx, vy), bw, bl)
                            if area.buffer(1.0).contains(box):
                                slips.append((bx, by, heading(vx * side, vy * side) + (180 if rng.random() < 0.5 else 0), v, f"{g.id}/{fi}{side}"))
                fi += 1
                s += step
    if clip is not None:
        pontoons = [p for p in pontoons if clip[0] <= p.rings[0][0][0] < clip[2] and clip[1] <= p.rings[0][0][1] < clip[3]]
        slips = [s for s in slips if clip[0] <= s[0] < clip[2] and clip[1] <= s[1] < clip[3]]
    scatter._cache[key] = (pontoons, slips)
    return pontoons, slips


class MooredBoat(Boat):
    """Boats of `boats.py` standing in the slips of a marina (`leisure=marina`), bow to the finger."""

    name = "moored_boat"
    layer = "boats"

    def overpass(self):
        return []

    def generate(self, shapes_by_asset, seed):
        out = []
        for x, y, ang, v, sid in marina_layout(shapes_by_asset, seed)[1]:
            out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"variant": v, "angle": round(ang % 360, 1)}, f"gen/slip/{sid}", self.name))
        return out


# ---- piers -----------------------------------------------------------------------------------
class Pier(AssetType):
    name = "pier"
    layer = "shore"
    kind = "aggregate"
    geometry = "line"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#c9a06a"
    drape = False
    params = [Param("width", float, 3.0, "Deck width (m)", range=(1.5, 8.0), from_osm=True)]

    def overpass(self):
        return ['way["man_made"="pier"]']

    def match(self, tags):
        return tags.get("man_made") == "pier"

    def to_guide(self, el, osm, proj):
        # closed pier ways are area piers: the deck is the polygon; open ones are walkways
        geom = osm.geometry(el, "line", proj)
        if geom is None or geom.is_empty or geom.length < 4:
            return []
        w = 3.0
        try:
            w = max(1.2, min(10.0, float(str(el.get("tags", {}).get("width", 3.0)).split()[0])))
        except ValueError:
            pass
        floating = el.get("tags", {}).get("floating") == "yes"
        from .base import shape_from_geom
        s = shape_from_geom(geom, "line", {"width": w, "floating": floating}, f"{el['type']}/{el['id']}", self.name)
        return [s] if s else []

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        ext = rings_to_polygon(extent)
        bodies = [(rings_to_polygon(w["rings"]), float(w.get("level", 0.0))) for w in water]
        parts: list[Part] = []
        m = Model()
        wood, dark, pile = C("#c9a06a"), C("#8a6845"), C("#5a4a3a")
        for sh in shapes:
            line = LineString(sh["rings"][0])
            if line.length < 2.0:
                continue
            w = float(sh["params"].get("width", 3.0))
            lv = None
            for body, level in bodies:
                if body.intersects(line):
                    lv = level
                    break
            body = line.buffer(w / 2, cap_style=2, join_style=2).intersection(ext)
            if body.is_empty:
                continue
            if lv is not None:  # on the water: deck a little above the surface, piles to the bed
                top = lv + WATER_LEVEL + 0.55
                bot = top - 0.3
            else:  # a boardwalk on land
                mid = line.interpolate(0.5, normalized=True)
                top = float(ground_ctx.height(mid.x, mid.y)) + 0.45
                bot = top - 0.3
            for g in getattr(body, "geoms", [body]):
                if g.geom_type != "Polygon" or g.is_empty:
                    continue
                parts += [Part(s, wood) for s in extrude_geom_nb(g, bot, top)]
            n = max(2, int(line.length // 4.5))
            for i in range(n + 1):
                p = line.interpolate(i * line.length / n)
                if not ext.contains(p):
                    continue
                a, b = line.interpolate(max(0, i * line.length / n - 1)), line.interpolate(min(line.length, i * line.length / n + 1))
                dx, dy = b.x - a.x, b.y - a.y
                L = math.hypot(dx, dy) or 1.0
                nx, ny = -dy / L, dx / L
                for sg in (-1, 1):
                    x, y = p.x + nx * sg * (w / 2 - 0.15), p.y + ny * sg * (w / 2 - 0.15)
                    zlow = (lv + WATER_LEVEL - 1.0) if lv is not None else bot - 0.5
                    m.cyl(pile, x, y, 0.18, 0.18, zlow, top + 0.55, n=5)
        return parts + m.parts()

    def sample(self, rng):
        sh = [{"rings": [[(-30, 0), (20, 3)]], "params": {"width": 3.0}}, {"rings": [[(0, -20), (0, -2)]], "params": {"width": 2.0}}]
        return sh, [(-40, -30), (40, -30), (40, 30), (-40, 30)], [{"rings": [[(-40, -30), (40, -30), (40, 10), (-40, 10)]], "level": 0.0}]


# ---- reeds -----------------------------------------------------------------------------------
REEDS = ["green_reeds", "cattails", "golden_reeds"]


class ReedClump(AssetType):
    name = "reed_clump"
    layer = "shore"
    kind = "instanced"
    geometry = "point"
    guide_color = "#7fa860"
    guide_radius = 1.0
    tolerance = 0.2
    angular = 1.2
    variant_names = REEDS
    variant_count = 3
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg), placement only", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(0.8, 1.3), from_osm=True, placement=True),
    ]

    def overpass(self):
        return []

    def build(self, params, variant, rng):
        m = Model()
        cols = {"green_reeds": ("#4f9a48", "#86cc5a"), "cattails": ("#5fa04a", "#8b5a2b"), "golden_reeds": ("#b49a3a", "#e6cf72")}[REEDS[variant % 3]]
        stem, head = C(cols[0]), C(cols[1])
        for i in range(9):
            a = rng.uniform(0, 6.28)
            r = rng.uniform(0.0, 0.7)
            x, y = math.cos(a) * r, math.sin(a) * r
            h = rng.uniform(1.6, 2.6)
            lean = rng.uniform(-0.35, 0.35)
            m.tube(shade(stem, rng.uniform(0.9, 1.1)), (x, y, 0.0), (x + lean, y + lean * 0.5, h), 0.06, 0.03, n=3, caps=False)
            if variant == 1:  # the brown cattail spike
                m.tube(head, (x + lean * 0.8, y + lean * 0.4, h * 0.72), (x + lean * 0.95, y + lean * 0.47, h * 0.92), 0.1, 0.09, n=4)
            elif variant == 2 or i % 3 == 0:
                m.blob(head, (x + lean, y + lean * 0.5, h), 0.12, 0.12, 0.2, n=4, rings=2)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        wet = scatter.ground_polys(shapes_by_asset, {"wetland"})
        if not wet:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=1.5, path_pad=1.5, building_pad=2.0, water=True, water_pad=0.0)
        sal = int(seed) % 9973
        out = []
        for g, poly in wet:
            xs, ys, ci, cj = scatter.lattice(poly.buffer(-0.5), 4.5, salt=sal + 81, jitter=0.45, avoid=avoid, max_points=300000)
            if not len(xs):
                continue
            patch = scatter.vnoise_arr(xs, ys, 38.0, sal + 82)
            for x, y, i, j, pa in zip(xs, ys, ci, cj, patch):
                h = float(scatter.hash01(i, j, sal + 83))
                if pa < 0.42 or h > 0.9 * (pa - 0.25):
                    continue
                v = REEDS[0 if pa < 0.62 else (1 if h < 0.3 else 2)]
                out.append(Shape("point", [[(round(float(x), 2), round(float(y), 2))]],
                                 {"variant": v, "angle": round(float(scatter.hash01(i, j, sal + 84)) * 360, 1),
                                  "scale": round(0.8 + 0.6 * float(scatter.hash01(i, j, sal + 85)), 2)},
                                 f"scatter/reeds/{g.id}/{int(i)}_{int(j)}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(BeachProp())
