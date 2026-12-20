"""Ground: base slab (the cull area) plus colored landuse/leisure polygons."""

from __future__ import annotations

from shapely.geometry import Polygon
from shapely.ops import unary_union

import math

import numpy as np
from shapely import affinity
from shapely.geometry import box as sbox
from shapely.geometry.polygon import orient

from ..palette import hex_color, shade
from .. import ground_ctx
from ..mesh import Raw, flat_parts
from ..trim import extrude_geom_nb as extrude_geom
from .base import AssetType, Param, Part

PARKS = {"park", "garden", "grass", "recreation_ground", "village_green", "meadow", "common"}
GOLF = {"golf_course", "fairway", "golf_green", "golf_tee", "golf_rough"}
FARM = {"farmland", "orchard", "vineyard", "greenhouse_horticulture", "farmyard"}
GREEN = PARKS | {"forest", "wood", "playground", "pitch", "cemetery", "scrub", "wetland"} | GOLF | {"orchard", "vineyard"}
FOREST = {"forest", "wood"}
# polygons that are drawn above a wood (clearings): the forest scatter keeps off them too
CLEARINGS = {"grass", "meadow", "village_green", "recreation_ground", "playground", "pitch", "parking", "garden",
             "cemetery", "scrub", "wetland"} | GOLF | FARM | {"sand", "beach", "bunker", "apron", "quarry", "landfill",
                                                              "construction", "brownfield"}
LANDUSE_TAGS = {"residential", "industrial", "commercial", "retail", "railway", "cemetery",
                "grass", "forest", "meadow", "recreation_ground", "village_green", "construction",
                "brownfield", "parking", "farmland", "orchard", "vineyard", "greenhouse_horticulture", "farmyard",
                "quarry", "landfill", "port"}
GOLF_TAGS = {"fairway": "fairway", "green": "golf_green", "tee": "golf_tee", "bunker": "bunker", "rough": "golf_rough"}
NATURAL_TAGS = {"wood": "forest", "scrub": "scrub", "grass": "grass", "grassland": "grass", "heath": "scrub",
                "sand": "sand", "beach": "beach", "wetland": "wetland", "bare_rock": "quarry", "shingle": "sand"}
LEISURE_TAGS = {"park", "garden", "pitch", "playground", "common"}
# diorama colors (sRGB hex)
SOIL = "#7a5a3c"        # slab sides
TOPSOIL = "#b89a68"     # thin layer under the landuse colors (visible on the slab edge)
LANDUSE_COLORS = {
    "park": "#6fc455", "garden": "#6fc455", "grass": "#78ca5a", "recreation_ground": "#82cf60",
    "playground": "#b9df72", "pitch": "#5fc06a", "forest": "#4aa851", "wood": "#4aa851",
    "village_green": "#78ca5a", "cemetery": "#86c872", "meadow": "#94d474", "scrub": "#7fc060",
    "parking": "#a8a49a", "industrial": "#c4b8a2", "railway": "#9c9487", "retail": "#d9c0b4",
    "commercial": "#d9c9b4", "residential": "#69b852", "construction": "#d1b990",
    "brownfield": "#cdb98f", "default": "#69b852",
    # land use generators (forest.py, golf.py, farmland.py, airport.py, port.py, shoreline_props.py)
    "golf_course": "#74c457", "fairway": "#8ee060", "golf_green": "#a6ee6c", "golf_tee": "#9fe070", "golf_rough": "#5fae48",
    "bunker": "#f1dca2", "sand": "#efd9a0", "beach": "#f3deaa", "wetland": "#6fb88a",
    "farmland": "#c2a169", "orchard": "#86c25a", "vineyard": "#9bbf5c", "greenhouse_horticulture": "#b8c9a0",
    "farmyard": "#cdb48a", "quarry": "#b4aca0", "landfill": "#a69c86", "apron": "#c4c2bc", "port": "#b9b9b4", "aerodrome": "#a9d77a", "marina": "#b9ad94",
}
# Grass classes are mottled (lit lime <-> shadow green, value noise per cell) with a darker edge band (EoW).
GRASS_LIT, GRASS_MID, GRASS_SHADOW = "#7bcb5a", "#5cb04a", "#3c8f48"
MOTTLED = {"park", "garden", "grass", "recreation_ground", "village_green", "meadow", "forest", "wood", "cemetery",
           "scrub", "residential", "golf_course", "golf_rough", "wetland", "orchard", "vineyard"}
# under the canopy: a darker, bluer green than the lawns, so woods read from far away
FOREST_LIT, FOREST_MID, FOREST_SHADOW = "#4a9a4a", "#3c8641", "#2c6e3a"
EDGE_BAND = {"park", "garden", "grass", "recreation_ground", "village_green", "meadow", "forest", "wood", "cemetery"}
STRIPED = {"fairway": (4.0, 0.9, 1.07), "golf_green": (2.4, 0.95, 1.05)}  # mowing stripes: (width m, dark k, light k)
PRIORITY = {"residential": 1, "industrial": 1, "commercial": 1, "retail": 1, "railway": 1,
            "construction": 1, "brownfield": 1, "port": 1, "aerodrome": 0.5, "marina": 1}  # everything else is drawn above (2-3)


def _hash01(ix: int, iy: int, salt: int = 0) -> float:
    h = (ix * 374761393 + iy * 668265263 + salt * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def vnoise(x: float, y: float, scale: float = 18.0, salt: int = 0) -> float:
    """Smooth 2D value noise in 0..1 (bilinear on a hashed lattice)."""
    gx, gy = x / scale, y / scale
    ix, iy = math.floor(gx), math.floor(gy)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    v00, v10 = _hash01(ix, iy, salt), _hash01(ix + 1, iy, salt)
    v01, v11 = _hash01(ix, iy + 1, salt), _hash01(ix + 1, iy + 1, salt)
    return (v00 * (1 - fx) + v10 * fx) * (1 - fy) + (v01 * (1 - fx) + v11 * fx) * fy


def lerp_color(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def grass_color(x: float, y: float, salt: int = 0):
    """Mottled lawn color: lit lime (low-frequency patches) <-> mid <-> shadow green, plus per-cell jitter."""
    n = 0.65 * vnoise(x, y, 26.0, salt) + 0.35 * vnoise(x, y, 7.0, salt + 5)
    lit, mid, dark = hex_color(GRASS_LIT), hex_color(GRASS_MID), hex_color(GRASS_SHADOW)
    c = lerp_color(dark, mid, min(1.0, n * 2)) if n < 0.5 else lerp_color(mid, lit, (n - 0.5) * 2)
    return shade(c, 0.97 + 0.06 * _hash01(int(x // 3), int(y // 3), salt + 9))


def forest_color(x: float, y: float, salt: int = 0):
    n = 0.6 * vnoise(x, y, 30.0, salt + 2) + 0.4 * vnoise(x, y, 9.0, salt + 7)
    lit, mid, dark = hex_color(FOREST_LIT), hex_color(FOREST_MID), hex_color(FOREST_SHADOW)
    c = lerp_color(dark, mid, min(1.0, n * 2)) if n < 0.5 else lerp_color(mid, lit, (n - 0.5) * 2)
    return shade(c, 0.97 + 0.06 * _hash01(int(x // 3), int(y // 3), salt + 9))


def stripe_parts(geom, base: str, width: float, dark: float, light: float, z: float):
    """Fairway mowing stripes: each polygon is cut into bands `width` m wide running along its long axis, alternately
    darker and lighter than `base` (fewer, cleaner triangles than a checkerboard of cells)."""
    out = []
    b = hex_color(base)
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type != "Polygon" or g.is_empty or g.area < 1.0:
            continue
        r = g.minimum_rotated_rectangle
        ang = 0.0
        if r.geom_type == "Polygon":
            c = list(r.exterior.coords)
            e = max(((math.dist(c[i], c[i + 1]), c[i], c[i + 1]) for i in range(2)), key=lambda t: t[0])
            ang = math.degrees(math.atan2(e[2][1] - e[1][1], e[2][0] - e[1][0]))
        o = g.centroid
        q = affinity.rotate(g, -ang, origin=o)
        x0, y0, x1, y1 = q.bounds
        bands = ([], [])
        k0 = math.floor(y0 / width)
        for k in range(k0, math.ceil(y1 / width)):
            bands[k % 2].append(sbox(x0 - 1, k * width, x1 + 1, (k + 1) * width))
        for i, (bs, kk) in enumerate(zip(bands, (dark, light))):
            if not bs:
                continue
            piece = affinity.rotate(q.intersection(unary_union(bs)), ang, origin=o)
            out += flat_parts(piece, z, shade(b, kk))
    return out


def mottled_cells(geom, cell: float, color_at, max_cells: int = 14000):
    """Split `geom` on a grid and yield (piece, (x, y)) so every cell gets its own color."""
    if geom.is_empty:
        return
    x0, y0, x1, y1 = geom.bounds
    while ((x1 - x0) / cell + 1) * ((y1 - y0) / cell + 1) > max_cells:
        cell *= 1.3
    i0, j0 = math.floor(x0 / cell), math.floor(y0 / cell)
    i1, j1 = math.ceil(x1 / cell), math.ceil(y1 / cell)
    for i in range(i0, i1):
        for j in range(j0, j1):
            piece = geom.intersection(sbox(i * cell, j * cell, (i + 1) * cell, (j + 1) * cell))
            if piece.is_empty or piece.area < 0.4:
                continue
            yield piece, color_at((i + 0.5) * cell, (j + 0.5) * cell)


BANK = 0.6  # canal wall thickness (m)
CANAL_BED = -2.4  # canal floor level (m)


def skirt(geom, depth: float, step: float = 10.0) -> list[Part]:
    """Soil wall along the outline of `geom` from the floor (z = -depth, absolute) up to the terrain (final coordinates)."""
    r = Raw()
    soil = hex_color(SOIL)
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type != "Polygon":
            continue
        g = orient(g, 1.0)
        for ring in [g.exterior, *g.interiors]:
            pts = np.asarray(ring.coords)
            for a, b in zip(pts[:-1], pts[1:]):
                n = max(1, int(math.ceil(math.dist(a, b) / step)))
                xs, ys = np.linspace(a[0], b[0], n + 1), np.linspace(a[1], b[1], n + 1)
                zs = ground_ctx.height(xs, ys) - 0.25
                for i in range(n):
                    r.poly([(xs[i], ys[i], -depth), (xs[i + 1], ys[i + 1], -depth),
                            (xs[i + 1], ys[i + 1], zs[i + 1]), (xs[i], ys[i], zs[i])])
    return [Part(r, soil, fixed=True)] if r.t else []


def classify(tags: dict) -> str | None:
    if tags.get("leisure") in LEISURE_TAGS:
        return "park" if tags["leisure"] == "common" else tags["leisure"]
    if tags.get("amenity") == "parking":
        return "parking"
    if tags.get("leisure") == "marina":
        return "marina"
    if tags.get("leisure") == "golf_course":
        return "golf_course"
    if tags.get("golf") in GOLF_TAGS:
        return GOLF_TAGS[tags["golf"]]
    if tags.get("aeroway") == "apron":
        return "apron"
    if tags.get("aeroway") == "aerodrome":
        return "aerodrome"
    if tags.get("industrial") == "port" or tags.get("landuse") == "port" or tags.get("harbour") == "yes":
        return "port"
    if tags.get("landuse") in LANDUSE_TAGS:
        return tags["landuse"]
    if tags.get("natural") in NATURAL_TAGS:
        return NATURAL_TAGS[tags["natural"]]
    return None


def rings_to_polygon(rings) -> Polygon:
    return Polygon(rings[0], rings[1:])


class Ground(AssetType):
    name = "ground"
    layer = "ground"
    kind = "aggregate"
    geometry = "polygon"
    variant_names = ["default"]
    variant_count = 1
    guide_color = "#9ad77a"
    drape_lift = 0.0
    params = [
        Param("landuse", str, "residential", "Land class of each polygon (per-shape OSM param)",
              choices=sorted(LANDUSE_COLORS), from_osm=True),
        Param("slab_depth", float, 8.0, "Thickness of the diorama base slab (m)", range=(8.0, 8.0)),
    ]

    def overpass(self):
        return ['way["landuse"]', 'relation["landuse"]', 'way["leisure"]', 'relation["leisure"]',
                'way["amenity"="parking"]', 'way["natural"~"^(grass|wood|scrub)$"]']

    def match(self, tags):
        return classify(tags) is not None

    def osm_params(self, tags):
        return {"landuse": classify(tags)}

    def shape_color(self, shape):
        return LANDUSE_COLORS.get(shape.params.get("landuse"), LANDUSE_COLORS["default"])

    def build_aggregate(self, shapes, params, variant, rng, extent, water):
        """Diorama slab: soil block, a thin topsoil cap, then landuse tiles; the canal is carved
        out (water.py builds its walls and water on the same footprint)."""
        d = float(params["slab_depth"])
        ext = rings_to_polygon(extent)
        wat = unary_union([rings_to_polygon(w["rings"]) for w in water]).buffer(BANK) if water else None
        land = ext.difference(wat) if wat is not None else ext
        if ground_ctx.active():
            # on the terrain: the soil top is a decal 0.25 m under the draped landuse decals, with a skirt down to
            # the slab floor (-d, absolute) along the edge of the area; everything but the skirt is draped by assetgen
            parts = flat_parts(land, -0.25, hex_color(TOPSOIL))
            parts += skirt(ext, d)
        else:
            parts = [Part(s, hex_color(SOIL)) for s in extrude_geom(ext, -d, CANAL_BED)]
            parts += [Part(s, hex_color(SOIL)) for s in extrude_geom(land, CANAL_BED, -0.4)]
            parts += [Part(s, hex_color(TOPSOIL)) for s in extrude_geom(land, -0.4, 0)]
        # Height stack (m): slab top 0.00 < landuse 0.02 (residential/industrial...) / 0.04 (parks) / 0.06
        # (parking, pitch, playground) < paths 0.08 < asphalt 0.10 < markings 0.12 < sidewalks 0.22 (road.py).
        # Landuse polygons never overlap: each class is clipped by the higher-priority ones.
        by_class: dict[str, list] = {}
        for sh in shapes:
            cls = sh["params"].get("landuse", "default")
            poly = rings_to_polygon(sh["rings"])
            poly = (poly if poly.is_valid else poly.buffer(0)).intersection(land)
            if not poly.is_empty:
                by_class.setdefault(cls, []).append(poly)
        prio_of = lambda c: PRIORITY.get(c, 3 if c in ("parking", "pitch", "playground") or c in GOLF - {"golf_course", "golf_rough"}
                                         or c in ("sand", "beach", "bunker", "apron") else 2)
        # inside one priority: clearings (meadow, grass, fields...) above woods above parks
        order = lambda c: 0 if c in CLEARINGS else 1 if c in FOREST else 2
        occupied = None
        for cls in sorted(by_class, key=lambda c: (-prio_of(c), order(c), c)):
            geom = unary_union(by_class[cls]).buffer(0)
            vis = geom if occupied is None else geom.difference(occupied)
            occupied = geom if occupied is None else occupied.union(geom)
            hexc = LANDUSE_COLORS.get(cls, LANDUSE_COLORS["default"])
            top = 0.02 * prio_of(cls)
            if cls in STRIPED:
                w, dk, lt = STRIPED[cls]
                parts += stripe_parts(vis, hexc, w, dk, lt, top)
            elif cls in MOTTLED:
                cell = 8.0 if cls == "residential" else 8.0
                color_at = (lambda x, y: forest_color(x, y)) if cls in FOREST else (lambda x, y: grass_color(x, y))
                for piece, col in mottled_cells(vis, cell, color_at):
                    parts += flat_parts(piece, top, col)  # decal: sides/bottom are buried
                if cls in EDGE_BAND:  # darker rim where the lawn meets paths and walls
                    ring = vis.difference(vis.buffer(-1.1))
                    parts += flat_parts(ring, top + 0.012, shade(hex_color(FOREST_SHADOW if cls in FOREST else GRASS_SHADOW), 1.08))
            else:
                for piece, col in mottled_cells(vis, 12.0, lambda x, y: shade(hex_color(hexc), 0.96 + 0.08 * vnoise(x, y, 40.0, 3))):
                    parts += flat_parts(piece, top, col)
        return parts

    def sample(self, rng):
        ext = [(-40, -40), (40, -40), (40, 40), (-40, 40)]
        sh = [{"rings": [[(-35, -35), (0, -35), (0, 10), (-35, 10)]], "params": {"landuse": "park"}},
              {"rings": [[(5, -30), (35, -30), (35, 0), (5, 0)]], "params": {"landuse": "industrial"}},
              {"rings": [[(-30, 20), (30, 20), (30, 35), (-30, 35)]], "params": {"landuse": "residential"}},
              {"rings": [[(10, 5), (30, 5), (30, 15), (10, 15)]], "params": {"landuse": "parking"}}]
        water = []
        return sh, ext, water


if __name__ == "__main__":
    from .base import script_main
    script_main(Ground())
