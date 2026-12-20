"""Port, rail yards and tank farms (ISLAND-ANALYSIS section 10): container stacks, quay gantry cranes, bulk tanks, rail wagons.

* `ContainerStack` (instanced, layer `port`): a block of 5 containers across, stacked 1-4 high, in 7 named color schemes
  (mixed, red/blue, orange, green/teal, grey, white/yellow, tall). `generate()` lays them on a lattice rotated to the long side of
  every `industrial=port` / `landuse=port` / `harbour=yes` polygon, with aisles, a free lane along the quay and the rail, holes
  by noise (the yard is never full).
* `GantryCrane` (instanced): ship-to-shore container crane (portal frame, raised boom, trolley, cabin), 3 color schemes, one every
  ~60 m along the quay edge of a container yard (the side that touches a water polygon), boom out over the water.
* `BulkTank` (instanced, matched before the buildings): `man_made=storage_tank` mapped with `building=*` (the oil / grain / bitumen tank
  farms of the east end), scaled to its footprint: white floating-roof, silver cone-roof and green tanks with a stair, a ring wall.
* `RailWagon` (instanced, layer `rail_yard`): box cars, tank cars, hoppers and container flats standing in strings of 3-9 on the yard / siding
  tracks of `landuse=railway` polygons and `service=yard|siding|spur` rail ways.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from ..mesh import Model
from ..palette import hex_color, shade
from ..util import make_rng
from . import scatter
from .base import AssetType, Param, Shape
from .ground import rings_to_polygon
from .life_util import heading
from .props import Prop, c, locate, placement

C = hex_color

BOX_COLORS = ["#c8402f", "#2f62b5", "#e08a2c", "#2f9a5a", "#2aa9a0", "#e8c83a", "#d9d6cc", "#8a5a3a", "#6b7380", "#b13f78"]
SCHEMES = {
    "mixed": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    "red_blue": [0, 1, 0, 1, 6],
    "orange_yellow": [2, 5, 2, 7, 6],
    "green_teal": [3, 4, 3, 6, 1],
    "grey_white": [8, 6, 8, 6, 1],
    "brown_red": [7, 0, 7, 2, 6],
    "tall_mixed": [0, 1, 2, 3, 4, 5, 6, 8],
}
STACKS = list(SCHEMES)
CELL_X, CELL_Y = 15.5, 14.2  # lattice cell: block of 5 containers (2.55 m each) x 12.2 m, aisles between


def container(m: Model, x0, x1, y0, y1, z0, z1, col):
    side = C(col)
    m.box(side, x0, x1, y0, y1, z0, z1)
    # corrugation / door end: a darker frame on both short ends and a lighter top
    m.box(shade(side, 0.78), x0 + 0.1, x1 - 0.1, y1 - 0.01, y1 + 0.03, z0 + 0.15, z1 - 0.15)
    m.box(shade(side, 1.12), x0, x1, y0, y1, z1, z1 + 0.04)


class ContainerStack(AssetType):
    name = "container_stack"
    layer = "port"
    kind = "instanced"
    geometry = "point"
    guide_color = "#c8402f"
    guide_radius = 4.0
    tolerance = 0.2
    angular = 1.2
    variant_names = STACKS
    variant_count = len(STACKS)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg): the containers' long side runs along +Y", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return []

    def build(self, params, variant, rng):
        m = Model()
        pal = SCHEMES[STACKS[variant % len(STACKS)]]
        tall = STACKS[variant % len(STACKS)] == "tall_mixed"
        W, Lc, H = 2.55, 12.2, 2.62
        for i in range(5):
            x = (i - 2) * W
            levels = rng.choice([3, 4, 4, 5] if tall else [1, 2, 2, 3, 4])
            col = pal[rng.randrange(len(pal))]
            for lv in range(levels):
                if rng.random() < 0.3:
                    col = pal[rng.randrange(len(pal))]
                container(m, x - W / 2 + 0.03, x + W / 2 - 0.03, -Lc / 2, Lc / 2, lv * H, (lv + 1) * H - 0.03, BOX_COLORS[col])
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        yards = port_polys(shapes_by_asset)
        if not yards:
            return []
        avoid = scatter.avoid_geometry(shapes_by_asset, road_pad=3.0, path_pad=2.0, building_pad=6.0, water=True, water_pad=22.0, rail=True)
        from .farmland import rotated_grid
        sal = int(seed) % 9973
        out = []
        for g, poly in yards:
            if poly.area < 6000:
                continue
            ang = scatter.long_axis_angle(poly)
            for (x, y), tag in rotated_grid(poly, ang, CELL_X, CELL_Y, inset=6.0, avoid=avoid):
                i, j = (int(v) for v in tag.split("_"))
                if i % 5 == 0 or scatter.vnoise_arr(x, y, 90.0, sal + 61) < 0.36:  # aisles and empty patches
                    continue
                h = float(scatter.hash01(i, j, sal + 62))
                v = STACKS[int(scatter.vnoise_arr(x, y, 160.0, sal + 63) * len(STACKS)) % len(STACKS)] if h < 0.7 else STACKS[int(h * 97) % len(STACKS)]
                out.append(Shape("point", [[(round(x, 2), round(y, 2))]],
                                 {"variant": v, "angle": round((ang - 90 + (180 if h > 0.5 else 0)) % 360, 1)},
                                 f"scatter/container/{g.id}/{tag}", self.name))
        return out


def port_polys(shapes_by_asset):
    """[(Shape, polygon)] of the cargo yards: ground polygons tagged industrial=port / landuse=port / harbour=yes."""
    out = []
    for g in shapes_by_asset.get("ground", []):
        if g.kind != "polygon":
            continue
        t = g.tags
        if t.get("industrial") == "port" or t.get("landuse") == "port" or t.get("harbour") == "yes":
            poly = rings_to_polygon(g.rings)
            poly = poly if poly.is_valid else poly.buffer(0)
            if not poly.is_empty:
                out.append((g, poly))
    return out


# ---- gantry cranes ---------------------------------------------------------------------------
CRANE_COLORS = [("#3f78c8", "#f4f1e6"), ("#e5453b", "#cfd3d8"), ("#8f979f", "#f2c230")]
CRANE_NAMES = ["blue_crane", "red_crane", "grey_yellow_crane"]


class GantryCrane(AssetType):
    name = "gantry_crane"
    layer = "port"
    kind = "instanced"
    geometry = "point"
    guide_color = "#3f78c8"
    guide_radius = 6.0
    tolerance = 0.2
    angular = 1.2
    variant_names = CRANE_NAMES
    variant_count = 3
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg): the boom looks to +Y (the water)", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['nwr["man_made"~"^(crane|gantry)$"]']

    def match(self, tags):
        return tags.get("man_made") == "crane" and tags.get("crane:type", "gantry") in ("gantry", "portal_crane", "container_crane")

    def to_guide(self, el, osm, proj):
        pt = locate(el, osm, proj)
        return [Shape("point", [[(round(pt.x, 2), round(pt.y, 2))]], {}, f"{el['type']}/{el['id']}", self.name)] if pt else []

    def build(self, params, variant, rng):
        m = Model()
        main, light = (C(x) for x in CRANE_COLORS[variant % 3])
        dark, rail = C("#4a4f58"), C("#2a2a2e")
        G, B = 16.0, 20.0  # gauge (along X), base (along Y, the legs)
        H = 38.0
        for sx in (-1, 1):  # legs and sill beams on the rails
            for sy in (-1, 1):
                m.box(main, sx * G / 2 - 1.5, sx * G / 2 + 1.5, sy * B / 2 - 1.5, sy * B / 2 + 1.5, 0.0, H)
            m.box(dark, sx * G / 2 - 1.2, sx * G / 2 + 1.2, -B / 2 - 1.5, B / 2 + 1.5, 0.0, 1.2)
            m.box(light, sx * G / 2 - 0.6, sx * G / 2 + 0.6, -B / 2, B / 2, H * 0.55, H * 0.55 + 0.8)
            m.box(rail, sx * G / 2 - 0.3, sx * G / 2 + 0.3, -B / 2 - 6, B / 2 + 6, 0.0, 0.2)
        for z in (H * 0.35, H * 0.75):  # cross bracing
            for sy in (-1, 1):
                m.bar(light, (-G / 2, sy * B / 2, z), (G / 2, sy * B / 2, z), 1.3, 1.3)
        m.box(main, -G / 2 - 1.4, G / 2 + 1.4, -B / 2 - 1.2, B / 2 + 1.2, H, H + 2.6)  # portal beam / machinery house
        m.box(light, -G / 2 - 1.4, G / 2 + 1.4, -B / 2 - 1.2, B / 2 + 1.2, H + 2.6, H + 2.8)
        # boom: out over the water (+Y), raised a little at the tip; back-reach beam to the landside
        for sx in (-1, 1):
            m.bar(main, (sx * 2.6, -B / 2 - 14, H + 2.0), (sx * 2.6, -B / 2, H + 1.4), 2.2, 2.6)
            m.bar(main, (sx * 2.6, -B / 2, H + 1.4), (sx * 2.6, B / 2 + 42, H + 12), 2.4, 2.8)
        m.bar(light, (-2.6, B / 2 + 41, H + 11.8), (2.6, B / 2 + 41, H + 11.8), 0.8, 0.8)
        m.box(light, -3.4, 3.4, B / 2 + 12, B / 2 + 17, H + 3.2, H + 6.5)  # trolley / cab
        m.bar(dark, (-1.2, B / 2 + 14.5, H + 3.2), (-1.2, B / 2 + 14.5, H - 6), 0.12, 0.12)
        m.box(light, -1.6, 1.6, B / 2 + 13.5, B / 2 + 15.5, H - 9.0, H - 6.0)  # spreader on its ropes
        # A-frame and stays
        m.bar(main, (-G / 2, 0, H + 2.6), (-0.8, 0, H + 20), 1.8, 1.8)
        m.bar(main, (G / 2, 0, H + 2.6), (0.8, 0, H + 20), 1.8, 1.8)
        m.bar(dark, (0, 0, H + 20), (0, B / 2 + 41, H + 11.8), 0.5, 0.5)
        m.bar(dark, (0, 0, H + 20), (0, -B / 2 - 14, H + 2.0), 0.5, 0.5)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        yards = port_polys(shapes_by_asset)
        water = scatter.avoid_geometry(shapes_by_asset, roads=False, buildings=False, water=True, water_pad=0.0)
        if not yards or water is None:
            return []
        clip = scatter.current_clip()
        out = []
        for g, poly in yards:
            if poly.area < 20000:
                continue
            quay = poly.boundary.intersection(water.buffer(14.0))
            lines = [l for l in getattr(quay, "geoms", [quay]) if l.geom_type == "LineString" and l.length > 80]
            for k, ln in enumerate(lines):
                n = int(ln.length // 95)
                for i in range(n):
                    s = (i + 0.5) * ln.length / n
                    p = ln.interpolate(s)
                    if clip is not None and not (clip[0] <= p.x < clip[2] and clip[1] <= p.y < clip[3]):
                        continue
                    a, b = ln.interpolate(max(0, s - 6)), ln.interpolate(min(ln.length, s + 6))
                    tx, ty = b.x - a.x, b.y - a.y
                    tl = math.hypot(tx, ty) or 1.0
                    nx, ny = ty / tl, -tx / tl  # a normal; pick the one pointing to the water
                    probe = Point(p.x + nx * 25, p.y + ny * 25)
                    if not water.contains(probe):
                        nx, ny = -nx, -ny
                    x, y = p.x - nx * 11, p.y - ny * 11  # the rails stand 11 m inside the quay edge
                    var = CRANE_NAMES[sum(map(ord, g.id)) % 3]
                    out.append(Shape("point", [[(round(x, 2), round(y, 2))]], {"variant": var, "angle": heading(nx, ny)},
                                     f"gen/crane/{g.id}/{k}_{i}", self.name))
        return out


# ---- bulk tanks ------------------------------------------------------------------------------
TANKS = ["white_floating_roof", "silver_cone_roof", "green_tank", "grey_dome_tank"]


class BulkTank(Prop):
    """`man_made=storage_tank` with a `building=*` tag (tank farms): a cylinder fitted to its footprint."""

    name = "bulk_tank"
    layer = "industrial"
    guide_color = "#e8e4d6"
    guide_radius = 4.0
    variant_names = TANKS
    variant_count = len(TANKS)
    TAGS = {"man_made": {"storage_tank"}}
    params = placement()

    def match(self, tags):
        return tags.get("man_made") == "storage_tank" and tags.get("building") not in (None, "", "no")

    def to_guide(self, el, osm, proj):
        out = super().to_guide(el, osm, proj)
        g = osm.geometry(el, "polygon", proj) if el["type"] != "node" else None
        if out and g is not None and not g.is_empty:
            d = math.sqrt(4 * g.area / math.pi)
            out[0].params["scale"] = round(max(0.4, min(5.0, d / 10.0)), 2)
            out[0].params["variant"] = TANKS[int(el["id"]) % len(TANKS)]
        return out

    def build(self, params, variant, rng):
        m = Model()
        R, H = 5.0, 9.0
        name = TANKS[variant % len(TANKS)]
        body = c({"white_floating_roof": "#ece9df", "silver_cone_roof": "#b8c0c8", "green_tank": "#5f9a7c", "grey_dome_tank": "#a7adb4"}[name])
        m.cyl(c("#8f959e"), 0, 0, R + 0.5, R + 0.5, 0, 0.5, n=14, bottom=True)  # foundation ring
        m.cyl(body, 0, 0, R, R, 0.5, H, n=14)
        for z in (3.2, 6.0):  # weld bands
            m.cyl(shade(body, 0.88), 0, 0, R + 0.03, R + 0.03, z, z + 0.25, n=14)
        if name == "white_floating_roof":
            m.cyl(shade(body, 0.8), 0, 0, R + 0.1, R + 0.1, H, H + 0.5, n=14)
            m.cyl(c("#d9d6cc"), 0, 0, R - 0.3, R - 0.3, H - 1.2, H - 0.9, n=14)
        elif name == "grey_dome_tank":
            m.blob(shade(body, 1.05), (0, 0, H), R, R, R * 0.55, n=12, rings=3)
        else:
            m.cyl(shade(body, 1.08), 0, 0, R + 0.1, 0.4, H, H + 2.2, n=14)
        # spiral stair (a few steps on the wall) and a pipe
        for k in range(8):
            a = 0.6 + k * 0.28
            m.box(c("#3a3f48"), R * math.cos(a) - 0.3 + 0.1, R * math.cos(a) + 0.3, R * math.sin(a) - 0.3, R * math.sin(a) + 0.3, 0.8 + k * 1.0, 1.0 + k * 1.0)
        m.bar(c("#4a4f58"), (R + 0.6, 0, 0.6), (R + 3.0, 0, 0.6), 0.4, 0.4)
        return m.parts()


# ---- rail wagons -----------------------------------------------------------------------------
WAGONS = ["boxcar_red", "boxcar_brown", "tank_car_black", "hopper_grey", "container_flat", "covered_hopper_yellow"]
WAGON_W = [18, 12, 22, 16, 18, 14]


class RailWagon(AssetType):
    name = "rail_wagon"
    layer = "rail_yard"
    kind = "instanced"
    geometry = "point"
    guide_color = "#8a4a36"
    guide_radius = 2.0
    tolerance = 0.2
    angular = 1.2
    variant_names = WAGONS
    variant_count = len(WAGONS)
    params = [
        Param("angle", float, 0.0, "Rotation around Z (deg): the wagon runs along +Y", range=(0, 360), from_osm=True, placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0), from_osm=True, placement=True),
    ]

    def overpass(self):
        return []

    def build(self, params, variant, rng):
        m = Model()
        L, W = 15.0, 3.1
        bogie, steel = C("#2a2a2e"), C("#4a4f58")
        for y in (-5.2, 5.2):  # bogies
            m.box(bogie, -1.3, 1.3, y - 1.3, y + 1.3, 0.35, 1.1)
            for x in (-1.0, 1.0):
                m.cyl(steel, x, y - 0.8, 0.45, 0.45, 0.0, 0.9, n=5)
                m.cyl(steel, x, y + 0.8, 0.45, 0.45, 0.0, 0.9, n=5)
        m.box(steel, -0.9, 0.9, -L / 2, L / 2, 1.1, 1.5)  # chassis
        name = WAGONS[variant % len(WAGONS)]
        if name.startswith("boxcar"):
            col = c("#a8452f" if name.endswith("red") else "#7a5238")
            m.box(col, -W / 2, W / 2, -L / 2 + 0.3, L / 2 - 0.3, 1.5, 4.6)
            m.prism(shade(col, 0.85), [(-W / 2, 4.6), (W / 2, 4.6), (W / 2 - 0.3, 4.9), (-W / 2 + 0.3, 4.9)], -L / 2 + 0.3, L / 2 - 0.3)
            m.box(shade(col, 0.7), -W / 2 - 0.04, W / 2 + 0.04, -1.3, 1.3, 1.9, 4.2)  # sliding door
        elif name == "tank_car_black":
            m.tube(c("#2f3138"), (0, -L / 2 + 0.6, 2.9), (0, L / 2 - 0.6, 2.9), 1.55, 1.55, n=10)
            m.cyl(c("#2f3138"), 0, 0, 0.7, 0.7, 4.3, 4.8, n=6)
            m.box(steel, -0.6, 0.6, -1.0, 1.0, 4.8, 4.9)
        elif name == "hopper_grey":
            col = c("#8f959e")
            m.box(col, -W / 2, W / 2, -L / 2 + 1.0, L / 2 - 1.0, 2.2, 4.3)
            for y in (-3.3, 3.3):
                m.cyl(shade(col, 0.8), 0, y, 1.3, 0.4, 1.5, 2.2, n=6)
            m.box(shade(col, 1.1), -W / 2 + 0.2, W / 2 - 0.2, -L / 2 + 1.2, L / 2 - 1.2, 4.3, 4.45)
        elif name == "covered_hopper_yellow":
            col = c("#e8c83a")
            m.box(col, -W / 2, W / 2, -L / 2 + 1.0, L / 2 - 1.0, 2.0, 4.4)
            m.prism(shade(col, 0.9), [(-W / 2, 4.4), (W / 2, 4.4), (0.5, 5.1), (-0.5, 5.1)], -L / 2 + 1.0, L / 2 - 1.0)
            for y in (-4.0, 0.0, 4.0):
                m.cyl(shade(col, 0.7), 0, y, 0.45, 0.45, 5.1, 5.35, n=5)
        else:  # flat car with two containers
            m.box(c("#6b7380"), -W / 2, W / 2, -L / 2, L / 2, 1.5, 1.85)
            for k, (y0, col) in enumerate(((-7.0, "#2f62b5"), (0.4, "#c8402f"))):
                container(m, -1.2, 1.2, y0 + 0.2, y0 + 6.9, 1.85, 4.45, col)
        return m.parts()

    def generate(self, shapes_by_asset, seed):
        rails = [r for r in shapes_by_asset.get("railway", []) if r.kind == "polyline" and
                 (r.tags.get("service") in ("yard", "siding", "spur") or r.tags.get("railway") in ("siding", "spur"))]
        yards = scatter.ground_polys(shapes_by_asset, {"railway"})
        if yards:  # any rail inside a railway landuse counts as a yard track
            yu = unary_union([p for _, p in yards])
            rails += [r for r in shapes_by_asset.get("railway", []) if r.kind == "polyline" and r not in rails
                      and LineString(r.rings[0]).intersects(yu)]
        if not rails:
            return []
        rng_seed = int(seed) % 9973
        clip = scatter.current_clip()
        out = []
        for r in rails:
            line = LineString(r.rings[0])
            if line.length < 40:
                continue
            rng = make_rng(seed, "wagons", r.id)
            if rng.random() < 0.3:
                continue
            s = rng.uniform(5, 25)
            while s < line.length - 20:
                n = rng.randint(3, 9)
                var = rng.choice(WAGONS)
                mixed = rng.random() < 0.4
                for _ in range(n):
                    L = 16.2
                    if s + L > line.length - 4:
                        break
                    p = line.interpolate(s + L / 2)
                    a, b = line.interpolate(s), line.interpolate(s + L)
                    d = (b.x - a.x, b.y - a.y)
                    if math.hypot(*d) > 1:
                        if clip is None or (clip[0] <= p.x < clip[2] and clip[1] <= p.y < clip[3]):
                            out.append(Shape("point", [[(round(p.x, 2), round(p.y, 2))]],
                                             {"variant": rng.choice(WAGONS) if mixed else var, "angle": heading(*d)},
                                             f"gen/wagon/{r.id}/{int(s)}", self.name))
                    s += L
                s += rng.uniform(25, 120)  # a gap between strings
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(ContainerStack())
