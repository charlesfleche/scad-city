"""Selection layer -> randomization -> param JSON files + build/<area>/scene.ninja (`scad-city plan`).

Everything is planned per tile (grid.py): a footprint or point belongs to the tile of its prim, aggregates (ground,
water, roads...) are clipped to each tile, and every tile gets its own assets, its own scene layer
(`build/<area>/scene/tiles/<tile>.usda`) and a ninja target `tile_<tile>`."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
from shapely import STRtree
from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, unary_union

from . import grid, ground_ctx, guide, placements as placements_mod, proxy, registry, terrain as terrain_mod, usdio
from .assets.base import Shape
from .assets.ground import CANAL_BED, GREEN, LANDUSE_COLORS
from .geo import Projection
from .util import make_rng, short_hash, slug, write_if_changed, write_json_if_changed

CMD = "uv run --no-sync scad-city"
BATCH = 8  # footprint assets per ninja edge


def _r(v: float) -> float:
    return round(v, 3)


def _rings(rings):
    return [[[_r(x), _r(y)] for x, y in ring] for ring in rings]


def clip_aggregate(shapes: list[Shape], cull) -> list[Shape]:
    """Clip lines/landuse polygons of aggregate types to the boundary (None keeps everything)."""
    if cull is None:
        return shapes
    out = []
    for s in shapes:
        if s.kind == "point":
            if cull.contains(Point(*s.rings[0][0])):
                out.append(s)
            continue
        geom = (Polygon(s.rings[0], s.rings[1:]) if s.kind == "polygon" else LineString(s.rings[0]))
        if not geom.is_valid:
            geom = geom.buffer(0)
        clipped = geom.intersection(cull)
        for i, g in enumerate(getattr(clipped, "geoms", [clipped])):
            if g.is_empty or g.geom_type not in ("Polygon", "LineString"):
                continue
            if g.geom_type == "Polygon":
                rings = [list(g.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in g.interiors]
                if g.area < 0.5:
                    continue
            else:
                rings = [list(g.coords)]
            out.append(Shape(s.kind, rings, s.params, s.id + (f"#c{i}" if i else ""), s.asset))
    return out


def drop_in_water(culled: dict[str, list[Shape]], types) -> int:
    """Point props (instanced types: trees, cars, people, lamps, OSM nodes...) standing in an active water
    polygon are not built, unless they lie on an active road/path (a bridge deck). Types declaring `on_water`
    (boats, ducks) are the opposite: dropped when NOT inside active water. Done at plan time so it covers
    generated and OSM-tagged points alike and follows the selection. Returns how many were dropped."""
    wpolys = [Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("water", []) if g.kind == "polygon"]
    water = unary_union(wpolys) if wpolys else Polygon()
    corridor = unary_union([LineString(r.rings[0]).buffer(float(r.params.get("width") or 7) / 2 + 2.4)
                            for r in culled.get("road", []) if r.kind == "polyline" and len(r.rings[0]) > 1] or [Polygon()])
    dropped = 0
    for name, t in types.items():
        if t.kind != "instanced" or not culled.get(name):
            continue
        shapes = culled[name]
        pts = [i for i, s in enumerate(shapes) if s.kind == "point"]
        xs = np.array([shapes[i].rings[0][0][0] for i in pts], dtype=float)
        ys = np.array([shapes[i].rings[0][0][1] for i in pts], dtype=float)
        in_water = shapely.contains_xy(water, xs, ys) if len(pts) and not water.is_empty else np.zeros(len(pts), bool)
        if t.on_water:
            gone = {i for i, w in zip(pts, in_water) if not w}
        else:
            on_deck = shapely.contains_xy(corridor, xs, ys) if len(pts) and not corridor.is_empty else np.zeros(len(pts), bool)
            gone = {i for i, w, d in zip(pts, in_water, on_deck) if w and not d}
        if gone:
            culled[name] = [s for i, s in enumerate(shapes) if i not in gone]
            dropped += len(gone)
    return dropped


def _rel(f: str) -> str:
    p = Path(f).resolve()
    return str(p.relative_to(Path.cwd())) if p.is_relative_to(Path.cwd()) else str(p)


STREETS = {"residential", "tertiary", "secondary", "primary", "unclassified", "living_street"}


def street_union(roads: list[Shape]):
    """Centerlines of the roads buildings face (not service roads / footways)."""
    lines = [LineString(r.rings[0]) for r in roads
             if r.kind == "polyline" and r.params.get("highway") in STREETS and len(r.rings[0]) > 1]
    return unary_union(lines) if lines else None


def street_front(poly: Polygon, streets, max_dist: float = 45.0) -> dict:
    """Footprint edge facing the nearest street: {front_edge, front_dist, front_pt}. `front_edge` is the
    index of the edge in the exterior ring as written to params (0 = first vertex); `front_pt` its
    midpoint (what buildings use: they re-orient/simplify the ring). Empty when no street is near."""
    if streets is None:
        return {}
    ring = list(orient(poly, 1.0).exterior.coords)[:-1]
    orig = list(poly.exterior.coords)[:-1]
    best, best_score = None, 1e18
    cands = []  # (score, a, b, d, n) of every street-facing edge (for the corner-lot side edge)
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        L = math.dist(a, b)
        if L < 4.0:
            continue
        m = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        n = ((b[1] - a[1]) / L, -(b[0] - a[0]) / L)  # outward for a CCW ring
        d = streets.distance(m)
        if d > max_dist:
            continue
        p = nearest_points(streets, m)[0]
        vx, vy = p.x - m.x, p.y - m.y
        if d > 0.5 and (vx * n[0] + vy * n[1]) < 0.35 * d:
            continue  # the street is not on the outer side of this edge
        score = d - 0.12 * min(L, 20.0)
        cands.append((score, a, b, d, n))
        if score < best_score:
            best, best_score = (a, b, d), score
    if best is None:
        return {}
    a, b, d = best
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    # index in the ring as written (the original orientation)
    idx = min(range(len(orig)), key=lambda i: Point(*mid).distance(
        LineString([orig[i], orig[(i + 1) % len(orig)]])))
    out = {"front_edge": idx, "front_dist": _r(d), "front_pt": [_r(mid[0]), _r(mid[1])]}
    # corner lot: a second street-facing edge turned away from the front (roughly perpendicular)
    fn = next(c[4] for c in cands if c[1] == a and c[2] == b)
    sides = sorted((c for c in cands if c[4][0] * fn[0] + c[4][1] * fn[1] < 0.5 and c[3] < 22.0
                    and c[0] < best_score + 14.0), key=lambda c: c[0])
    if sides:
        sa, sb = sides[0][1], sides[0][2]
        out["side_pt"] = [_r((sa[0] + sb[0]) / 2), _r((sa[1] + sb[1]) / 2)]
    return out


def _variant_index(forced, names: list[str], default: int) -> int:
    """`city:variant` override (a variant name or an index) or the randomly chosen one."""
    if forced is None or forced == "":
        return default
    if str(forced) in names:
        return names.index(str(forced))
    if str(forced).isdigit() and int(forced) < len(names):
        return int(forced)
    print(f"warning: unknown variant {forced!r}, using {names[default]}")
    return default


MARGIN = 40.0  # m: aggregate shapes are cut this far outside the tile (the builders clip at the exact edge)
FALLBACK_HEIGHT = 7.0
TERRACE = 14.0  # m: flat ground around a water body, at the level of its shore (terrain.npy)


def area_tiles(cull) -> dict[str, list[Polygon]]:
    """Tiles of the shared grid that overlap the area, with the pieces of the area inside each (island meters)."""
    x0, y0, x1, y1 = cull.bounds
    (i0, j0), (i1, j1) = grid.tile_of(x0, y0), grid.tile_of(x1, y1)
    out = {}
    for j in range(j0, j1 + 1):
        for i in range(i0, i1 + 1):
            part = cull.intersection(box(*grid.tile_bounds(i, j)))
            pieces = [g for g in getattr(part, "geoms", [part]) if g.geom_type == "Polygon" and g.area > 1.0]
            if pieces:
                out[grid.tile_name(i, j)] = pieces
    return out


def _local(g, ox: float, oy: float):
    return translate(g, -ox, -oy)


def _to_local(s: Shape, ox: float, oy: float) -> Shape:
    return guide.localized(s, ox, oy)


def _polys(geom):
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type == "Polygon" and not g.is_empty:
            yield g


class Index:
    """An STRtree over shapes (valid shapely geometry), to find the ones near a tile."""

    def __init__(self, shapes: list[Shape]):
        self.shapes = shapes
        geoms = []
        for s in shapes:
            if s.kind == "point":
                geoms.append(Point(*s.rings[0][0]))
                continue
            g = Polygon(s.rings[0], s.rings[1:]) if s.kind == "polygon" else LineString(s.rings[0])
            geoms.append(g if g.is_valid else g.buffer(0))
        self.geoms = geoms
        self.tree = STRtree(geoms) if geoms else None

    def near(self, region) -> list[int]:
        return sorted(self.tree.query(region, predicate="intersects")) if self.tree is not None else []


def _showcase(scene_path: Path) -> list[str] | None:
    """The tiles listed in `<scene folder>/showcase.txt` (one name per line, `#` comments), or None when the file does not
    exist (a small area: everything is planned in full and its default target builds everything)."""
    f = Path(scene_path).with_name("showcase.txt")
    if not f.exists():
        return None
    names = [ln.split("#")[0].strip() for ln in f.read_text().splitlines()]
    return sorted({n for n in names if n})


PROXY_TYPES = ("water", "ground")  # (and every building type) what the proxy of a tile outside the showcase is made of


def _read_island(scene_path: Path, showcase: list[str], types) -> tuple["guide.SceneData", set[str]]:
    """An island does not fit in memory (one stage over ~560 tiles = 30 GB): read the boundary, then the showcase tiles and their
    neighbours with every feature (the neighbours give the streets, water and bridges at the edge of a showcase tile), and the other
    tiles chunk by chunk with only what a proxy needs (buildings, water, ground). Returns (data, tiles planned in full)."""
    base = guide.read_scene(scene_path, tiles=[])
    files = guide.osm_tile_files(scene_path)
    cull = Polygon(base.boundary).buffer(0)
    land = [t for t in area_tiles(cull) if t in files]
    full = {t for t in showcase if t in land}
    ring = set(full)
    for t in full:
        i, j = grid.parse_tile_name(t)
        ring |= {n for di in (-1, 0, 1) for dj in (-1, 0, 1) if (n := grid.tile_name(i + di, j + dj)) in land}
    data = guide.read_scene(scene_path, tiles=sorted(ring))
    wanted = {n for n in types if n.startswith("building") or n in PROXY_TYPES}
    scopes = sorted({types[n].layer for n in wanted})
    others = sorted(set(land) - ring)
    for i in range(0, len(others), 20):
        part = guide.read_scene(scene_path, tiles=others[i:i + 20], scopes=scopes)
        data.shapes += [s for s in part.shapes if s.asset in wanted]
    data.tile_files = files
    data.layer_files = [str(scene_path), *[f for f in data.layer_files if f.endswith("keep-polygon.usdc")]]
    print(f"island: {len(land)} land tiles, {len(full)} in full, {len(ring) - len(full)} as context, {len(others)} as proxy; {len(data.shapes)} shapes")
    return data, full


def plan(scene_path: Path, out_ninja: Path | None = None, depfile: Path | None = None) -> dict:
    """Write param specs and the inner ninja file. Returns stats (counts per type).

    `scene_path` is the selection layer (scenes/<area>/scene.usda). Only *active* prims with a
    `city:asset` are built; the boundary prim (or else the fetch bbox) is the slab / clip area."""
    types = registry.all_types()
    showcase_names = _showcase(scene_path)
    full = None  # island: the tiles planned in full detail (the showcase); the others get a tile layer with just the proxy
    if showcase_names is None:
        data = guide.read_scene(scene_path)
    else:
        data, full = _read_island(scene_path, showcase_names, types)
    seed = data.seed
    area = data.area
    if out_ninja is None:
        out_ninja = Path(f"build/{area}/scene.ninja")
    build = out_ninja.parent  # everything generated for this area lives next to scene.ninja
    by_type: dict[str, list[Shape]] = defaultdict(list)
    for s in data.shapes:
        by_type[s.asset].append(s)

    for t in types.values():
        t.prepare(by_type)  # whole-element params (viaduct chains...), before the shapes are clipped per tile

    if data.boundary:
        extent_ring = data.boundary
    else:  # no /World/boundary: the fetched bbox
        proj = Projection(*data.origin)
        (x0, y0), (x1, y1) = proj.to_local(*data.bbox[:2]), proj.to_local(*data.bbox[2:])
        extent_ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    cull = Polygon(extent_ring).buffer(0)
    extent = [list(extent_ring)]
    ext_poly = Polygon(extent[0])
    x0, y0, x1, y1 = ext_poly.bounds
    center = [(x0 + x1) / 2, (y0 + y1) / 2]
    radius = math.hypot(x1 - x0, y1 - y0) / 2
    # oriented bounding rectangle -> (half long side, half short side, long axis angle in deg [0,180))
    mrr_poly = ext_poly.minimum_rotated_rectangle
    if mrr_poly.geom_type != "Polygon":  # degenerate boundary (point / collinear): fall back to the bbox
        mrr_poly = box(x0, y0, x1, y1)
    mrr = list(mrr_poly.exterior.coords)
    e = sorted([(math.dist(mrr[i], mrr[i + 1]), mrr[i], mrr[i + 1]) for i in range(2)], reverse=True)
    ang = math.degrees(math.atan2(e[0][2][1] - e[0][1][1], e[0][2][0] - e[0][1][0])) % 180
    rect = [_r(e[0][0] / 2), _r(e[1][0] / 2), _r(ang)]
    rc = mrr_poly.centroid
    if rect[0] > 1.6 * rect[1]:
        center = [rc.x, rc.y]
    tile_pieces = area_tiles(cull)
    if full is not None:
        tile_pieces = {t: p for t, p in tile_pieces.items() if t in data.tile_files}
    full_pieces = tile_pieces if full is None else {t: p for t, p in tile_pieces.items() if t in full}
    tb = {t: {"items": [], "instancers": [], "outs": [], "buildings": []} for t in tile_pieces}

    # selection (deactivation) already happened in the USD layer; aggregates are clipped per tile below,
    # and to the boundary here (what drop_in_water and the cameras look at)
    culled = {n: (clip_aggregate(by_type.get(n, []), cull) if t.kind == "aggregate" and t.tile_clip else by_type.get(n, []))
              for n, t in types.items()}
    # service roads inside parking lots are part of the parking surface: drop them
    parkings = unary_union([Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("ground", [])
                            if g.params.get("landuse") == "parking"] or [Polygon()])
    if not parkings.is_empty and "road" in culled:
        culled["road"] = [r for r in culled["road"]
                          if not (r.params.get("highway") == "service" and r.kind == "polyline"
                                  and LineString(r.rings[0]).intersection(parkings).length
                                  > 0.6 * LineString(r.rings[0]).length)]
    n_wet = drop_in_water(culled, types)
    if n_wet:
        print(f"skipped {n_wet} point props standing in water")
    water_index = Index([g for g in culled.get("water", []) if g.kind == "polygon"])

    # terrain (build/dem/island.npy, `scad-city dem`): flat water bodies carved into it, saved next to scene.ninja
    raw_dem = None
    if terrain_mod.DEFAULT_PATH.exists():
        raw_dem = terrain_mod.Terrain.load().crop(*cull.bounds, margin=600.0)  # this area only: small files, fast loads
    else:
        print(f"warning: {terrain_mod.DEFAULT_PATH} not found (run `scad-city dem`): the scene is built flat")
    terr, tfile, raw_file, levels = None, None, None, {}
    if raw_dem is not None:
        near_area = cull.buffer(300)
        bodies, terraces = [], []
        for s in by_type.get("water", []):
            if s.kind != "polygon":
                continue
            poly = Polygon(s.rings[0], s.rings[1:])
            poly = poly if poly.is_valid else poly.buffer(0)
            if poly.is_empty or not poly.intersects(near_area):
                continue
            lv = max(raw_dem.shore_level(g) for g in _polys(poly))
            levels[s.id] = _r(lv)
            # the basin, and a terrace around it at the level of the shore (the quay is then a uniform 1.3 m wall
            # instead of a cliff on the uphill side of a lake)
            terraces += [(g.buffer(TERRACE), lv) for g in _polys(poly)]
            bodies += [(g, lv + CANAL_BED) for g in _polys(poly)]
        terr = raw_dem.flatten_bodies(terraces + bodies)  # in this order: the basins are cut into the terraces
        tfile = build / "terrain.npy"
        terr.save(tfile)
        raw_file = build / "terrain_raw.npy"  # before the water was flattened: bridge ends stand on the banks
        raw_dem.save(raw_file)

    def level_of(s: Shape) -> float:
        return levels.get(re.sub(r"(#c\d+)+$", "", s.id), 0.0)

    def water_level_at(x: float, y: float) -> float | None:
        """Level of the water body containing the point (None on land)."""
        pt = Point(x, y)
        for i in water_index.near(pt):
            if water_index.geoms[i].contains(pt):
                return level_of(water_index.shapes[i])
        return None

    def ground_z(x: float, y: float, on_water: bool = False) -> float:
        """Height of an instanced prop's anchor: the terrain, the water level for boats, above the bank on a bridge."""
        if terr is None:
            return 0.0
        lv = water_level_at(x, y)
        if lv is not None:
            return lv if on_water else lv + 0.2
        return float(terr.height(x, y)) + ground_ctx.LIFT  # the draped roads and paths sit LIFT above the terrain

    streets = street_union(by_type.get("road", []))  # active roads, also just outside the boundary
    edges: list[str] = []
    blds: list[dict] = []  # building footprints + heights for the automatic cameras
    phonies: dict[str, list[str]] = {}
    lib_outs: dict[str, str] = {}  # instanced type -> its shared library (usda), a dependency of tiles that use it
    tile_libs: dict[str, set[str]] = {t: set() for t in tile_pieces}
    counts = {}
    lm_cams: dict[str, dict] = {}  # close-up camera per landmark (`view` of the type), see landmark_camera

    def landmark_camera(t, ident: str, x: float, y: float, z: float, heading: float = 0.0):
        """Camera `lm_<name>` in front of a landmark (front = +Y turned by its heading): view = (distance, elevation deg, target height, focal)."""
        if getattr(t, "view_one", False) and any(c.get("type") == t.name for c in lm_cams.values()):
            return  # a repeated asset (the 30 spans of rainbow balls): one camera is enough
        dist, el, tz, focal = t.view
        h = math.radians(heading + getattr(t, "view_az", 0.0))
        fx, fy = -math.sin(h), math.cos(h)
        eye = [x + fx * dist * math.cos(math.radians(el)), y + fy * dist * math.cos(math.radians(el)), z + tz + dist * math.sin(math.radians(el))]
        lm_cams["lm_" + slug(ident.rsplit("/", 1)[-1])] = {"eye": [_r(v) for v in eye], "target": [_r(x), _r(y), _r(z + tz)],
                                                           "focal": float(focal), "near": 1.0, "far": 40000.0, "type": t.name}

    def tile_of_shape(s: Shape, proxy: bool = False) -> str | None:
        t = grid.tile_in_path(s.prim)
        if full is not None and t in tile_pieces and t not in full and not proxy:
            return None  # an island tile planned as a proxy only
        if t not in tile_pieces:
            if getattr(types.get(s.asset), "unique", False):
                return None  # a landmark of the shared placement layer in a tile this area does not build
            print(f"warning: {s.prim} is not under a tile of the area, ignored")
            return None
        return t

    for name, t in types.items():
        shapes = culled[name]
        if getattr(t, "unique", False):  # landmarks of the shared placement layer: only the ones inside this area
            shapes = [s for s in shapes if grid.tile_in_path(s.prim) in tile_pieces and cull.buffer(20).contains(Point(*s.rings[0][0]))]
        counts[name] = len(shapes)
        deps = " ".join(registry.source_files(t))
        tdir = build / "assets" / name
        outs: list[str] = []
        vnames = t.get_variant_names()

        def add_edge(rule, spec_path, key, nvar, tile=None, extra=""):
            d = tdir / tile if tile else tdir
            usda = d / f"{key}.usda"
            usdcs = [d / f"{key}.v{i}.usdc" for i in range(nvar)]
            outs.extend(str(p) for p in [usda, *usdcs])
            if tile:
                tb[tile]["outs"].extend(str(p) for p in [usda, *usdcs])
            edges.append(f"build {usda} {' '.join(map(str, usdcs))}: {rule} {spec_path} | {deps}{extra}\n"
                         f"  usda = {usda}\n")

        if t.kind == "aggregate":
            if not shapes:
                continue
            index = Index(shapes) if t.tile_clip else None
            owned: dict[str, list[Shape]] = defaultdict(list)
            if not t.tile_clip:
                for s in shapes:
                    if (tn := tile_of_shape(s)):
                        owned[tn].append(s)
            for tile, pieces in full_pieces.items():
                ox, oy = grid.origin_of_name(tile)
                for k, piece in enumerate(pieces):
                    region = piece.buffer(MARGIN)
                    if t.tile_clip:
                        sub = clip_aggregate([shapes[i] for i in index.near(region)], region)
                        # the slab is the diorama base: every tile of the area gets one
                        if not sub and name != "ground":
                            continue
                    else:
                        sub = owned.get(tile, []) if k == 0 else []
                        if not sub:
                            continue
                    wat = ([] if name == "water" else
                           [{"rings": _rings(_to_local(w, ox, oy).rings), "level": level_of(w)} for w in
                            clip_aggregate([water_index.shapes[i] for i in water_index.near(region)], region)])
                    key = f"{name}_{tile}" + (f"_{k}" if k else "")
                    rng = make_rng(seed, name, "aggregate", tile, k)
                    spec = {"type": name, "key": key, "kind": t.kind, "seed": seed, "variants": t.variant_count,
                            "tile": tile, "params": t.randomize({}, rng),
                            "extent": _rings([list(_local(piece, ox, oy).exterior.coords)[:-1]]),
                            "water": wat,
                            "shapes": [{"kind": s.kind, "rings": _rings(_to_local(s, ox, oy).rings),
                                        "params": {**s.params, "level": level_of(s)} if name == "water" else s.params,
                                        "id": s.id} for s in sub]}
                    if terr is not None:
                        spec.update(terrain=str(tfile), raw_terrain=str(raw_file), tile_origin=[ox, oy])
                    sp = build / "params" / name / tile / f"{key}.json"
                    write_json_if_changed(sp, spec)
                    add_edge("asset", sp, key, t.variant_count, tile,
                             f" {tfile} {raw_file}" if terr is not None else "")
                    tb[tile]["items"].append({"layer": t.layer, "path": f"{grid.tile_prim_path(tile)}/{t.layer}/render"
                                              + (f"_{k}" if k else ""),
                                              "asset": str(tdir / tile / f"{key}.usda"), "variant": vnames[0], "type": name})
        elif t.kind == "instanced":
            if not shapes:
                continue
            lib = {"type": name, "key": name, "kind": t.kind, "seed": seed, "variants": t.variant_count,
                   "variant_params": [t.randomize({}, make_rng(seed, name, "lib", v))
                                      for v in range(t.variant_count)]}
            sp = build / "params" / name / f"{name}.json"
            write_json_if_changed(sp, lib)
            add_edge("library", sp, name, t.variant_count)
            lib_outs[name] = str(tdir / f"{name}.usda")
            per_pts: dict[str, list[tuple]] = defaultdict(list)
            for s in shapes:
                tile = tile_of_shape(s)
                if tile is None:
                    continue
                tile_libs[tile].add(name)
                if getattr(t, "unique", False):
                    # a hand-placed landmark (scenes/placements.usda): ONE render prim under its own prim, not a
                    # PointInstancer, so the artist can load / unload / move it by name; city:z = absolute height
                    ox, oy = grid.origin_of_name(tile)
                    sp_ = dict(s.params)
                    forced, zabs = sp_.pop("variant", None), sp_.pop("z", None)
                    p = t.randomize(sp_, make_rng(seed, name, s.id))
                    vi = _variant_index(forced, vnames, 0)
                    gz = float(zabs) if zabs is not None else ground_z(*s.rings[0][0])
                    if getattr(t, "view", None):
                        landmark_camera(t, s.prim, *s.rings[0][0], gz, float(p.get("angle", 0.0)))
                    tb[tile]["items"].append({
                        "layer": t.layer, "path": f"{s.prim}/render", "asset": str(tdir / f"{name}.usda"),
                        "variant": vnames[vi], "position": [0.0, 0.0, _r(gz)],  # x, y come from the placement prim's own translate
                        "angle": float(p.get("angle", 0.0)), "scale": float(p.get("scale", 1.0)), "type": name,
                        "meta": {"id": s.id, "variant_index": vi}})
                    continue
                rng = make_rng(seed, name, s.id)
                sp_ = dict(s.params)
                forced = sp_.pop("variant", None)
                p = t.randomize(sp_, rng)
                vi = _variant_index(forced, vnames, rng.randrange(t.variant_count))
                gz = ground_z(*s.rings[0][0], on_water=t.on_water)
                per_pts[tile].append((s, vi, p, gz))
            # ONE PointInstancer per tile and type: a prototype per variant used, `ids` = stable integer per point
            for tile, pts in per_pts.items():
                ox, oy = grid.origin_of_name(tile)
                used = sorted({vi for _, vi, _, _ in pts})
                seen: set[int] = set()
                ids, positions = [], []
                for s, vi, p, gz in pts:
                    pid = usdio.point_id(s.id)
                    while pid in seen:
                        pid += 1
                    seen.add(pid)
                    ids.append(pid)
                    positions.append([_r(s.rings[0][0][0] - ox), _r(s.rings[0][0][1] - oy), _r(gz)])
                tb[tile]["instancers"].append({
                    "layer": t.layer, "type": name, "name": f"{name}_instancer", "asset": str(tdir / f"{name}.usda"),
                    "variants": [vnames[v] for v in used], "variant_indices": used,
                    "proto": [used.index(vi) for _, vi, _, _ in pts],
                    "positions": positions, "ids": ids, "osm_ids": [s.id for s, *_ in pts],
                    "angles": [float(p.get("angle", 0.0)) for _, _, p, _ in pts],
                    "scales": [float(p.get("scale", 1.0)) for _, _, p, _ in pts]})
        else:  # footprint
            used: dict[str, set[str]] = defaultdict(set)
            batches: dict[tuple[str, int], list[tuple[str, str, int]]] = defaultdict(list)
            per_tile: dict[str, list[Shape]] = defaultdict(list)
            for s in shapes:
                if (tn := tile_of_shape(s, proxy=name.startswith("building"))):
                    per_tile[tn].append(s)
            for tile, tshapes in per_tile.items():
                ox, oy = grid.origin_of_name(tile)
                nbatch = max(1, math.ceil(len(tshapes) / BATCH))
                for s in tshapes:
                    key = slug(s.prim.rsplit("/", 1)[-1])
                    while key in used[tile]:
                        key += "_"
                    used[tile].add(key)
                    poly = Polygon(s.rings[0], s.rings[1:])
                    if not poly.is_valid:
                        poly = poly.buffer(0)
                        if poly.geom_type != "Polygon":
                            continue
                    c = poly.centroid
                    z0 = z1 = 0.0
                    if terr is not None:  # the building stands at the highest point of its outline
                        z0, z1 = terr.footprint_range(poly)
                    rel_poly = translate(poly, -c.x, -c.y)
                    rng = make_rng(seed, name, s.id)
                    sp_ = dict(s.params)
                    forced = sp_.pop("variant", None)
                    params = t.randomize(sp_, rng)
                    vi = _variant_index(forced, vnames, t.default_variant(sp_, rng))
                    params["footprint"] = _rings([list(rel_poly.exterior.coords)[:-1]]
                                                 + [list(r.coords)[:-1] for r in rel_poly.interiors])
                    if name.startswith("building"):
                        if full is None or tile in full:
                            blds.append({"id": s.id, "type": name, "poly": poly,
                                         "height": float(params.get("height") or 10.0)})
                        ring = proxy.box_footprint(_local(poly, ox, oy))
                        if ring:
                            tb[tile]["buildings"].append({"ring": ring, "h": round(float(params.get("height") or FALLBACK_HEIGHT), 1),
                                                          "c": proxy.BUILDING_COLORS.get(name, proxy.DEFAULT_BUILDING_COLOR),
                                                          "z": [_r(z0 - 0.3), _r(z1)]})
                        fr = street_front(poly, streets) if full is None or tile in full else None
                        if fr:
                            for k in ("front_pt", "side_pt"):
                                if k in fr:
                                    fr[k] = [_r(fr[k][0] - c.x), _r(fr[k][1] - c.y)]
                            params.update(fr)
                    if full is not None and tile not in full:
                        continue  # proxy only
                    if getattr(t, "view", None):  # a hero building (landmark_peck): its own close-up camera
                        landmark_camera(t, s.prim, c.x, c.y, z1, 0.0)
                    spec = {"type": name, "key": key, "kind": t.kind, "seed": seed, "tile": tile,
                            "variants": t.variant_count, "params": params, "origin": [_r(c.x), _r(c.y)]}
                    if z1 - z0 > 0.3:  # a plinth reaches the lowest point of the outline
                        spec["plinth"] = _r(z1 - z0 + 0.3)
                    sp = build / "params" / name / tile / f"{key}.json"
                    write_json_if_changed(sp, spec)
                    batches[(tile, int(short_hash(key, 6), 16) % nbatch)].append((str(sp), key, t.variant_count))
                    tb[tile]["items"].append({
                        "layer": s.prim.split("/")[-2], "path": f"{s.prim}/render", "asset": str(tdir / tile / f"{key}.usda"),
                        "variant": vnames[vi], "position": [_r(c.x - ox), _r(c.y - oy), _r(z1 + (ground_ctx.LIFT if terr is not None else 0.0))],
                        "type": name, "meta": {"id": s.id, "osm_params": s.params, "variant_index": vi}})
            # one ninja edge per batch: python + build123d start-up dominates small assets
            for (tile, i), members in sorted(batches.items()):
                members.sort()
                bouts = []
                for _, key, nvar in members:
                    bouts += [str(tdir / tile / f"{key}.usda")] + [str(tdir / tile / f"{key}.v{v}.usdc") for v in range(nvar)]
                outs.extend(bouts)
                tb[tile]["outs"].extend(bouts)
                edges.append(f"build {' '.join(bouts)}: batch {' '.join(m[0] for m in members)} | {deps}\n"
                             f"  outdir = {tdir / tile}\n")
        if outs:  # an empty phony would be dirty forever
            phonies[name] = outs

    # tile proxies: crude geometry of the OSM data (buildings were added above), then the tile layers + scene
    green_index = Index([g for g in culled.get("ground", []) if g.kind == "polygon" and g.params.get("landuse") in GREEN])
    core = " ".join(registry.core_files())
    layer_files = []
    tile_targets = []
    for tile, pieces in tile_pieces.items():
        ox, oy = grid.origin_of_name(tile)
        region = unary_union(pieces)
        px = {"ground": [[(round(x, 2), round(y, 2)) for x, y in list(_local(g, ox, oy).exterior.coords)[:-1]] for g in pieces],
              "water": [], "green": [], "buildings": tb[tile]["buildings"]}
        if terr is not None:
            px.update(terrain=str(tfile), origin=[ox, oy])
        for i in water_index.near(region):
            for g in _polys(water_index.geoms[i].intersection(region)):
                g = _local(g.simplify(1.0), ox, oy)
                if not g.is_empty and g.geom_type == "Polygon" and g.area > 20:
                    px["water"].append({"rings": _rings([list(g.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in g.interiors]),
                                        "level": level_of(water_index.shapes[i])})
        for i in green_index.near(region):
            col = LANDUSE_COLORS.get(green_index.shapes[i].params.get("landuse"), LANDUSE_COLORS["default"])
            for g in _polys(green_index.geoms[i].intersection(region)):
                g = _local(g.simplify(1.0), ox, oy)
                if not g.is_empty and g.geom_type == "Polygon" and g.area > 30:
                    px["green"].append({"rings": _rings([list(g.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in g.interiors]),
                                        "c": col})
        mp = build / "params" / "tiles" / f"{tile}.json"
        write_json_if_changed(mp, {"tile": tile, "seed": seed, "items": tb[tile]["items"],
                                "instancers": tb[tile]["instancers"], "proxy": px})
        lf = build / "scene" / "tiles" / f"{tile}.usda"
        layer_files.append(str(lf))
        tile_outs = tb[tile]["outs"] + [lib_outs[n] for n in sorted(tile_libs[tile])]
        # the tile layer only points at the asset files (payloads, unloaded until the artist loads them): it does not wait for them,
        # so the whole hierarchy of an island can be built without any asset. `tile_<name>` = the layer + all its assets.
        edges.append(f"build {lf}: tile {mp} | {core}" + (f" {tfile}" if terr is not None else "") + "\n")
        edges.append(f"build tile_{tile}: phony {lf} {' '.join(tile_outs)}\n")
        tile_targets.append(f"tile_{tile}")
    civic_polys = sorted((Polygon(g.rings[0]) for g in culled.get("building_civic", [])), key=lambda p: -p.area)
    # many civic buildings: look at the largest one that is not a huge slab (church/school, not an arena)
    civic = [p.centroid for p in ([q for q in civic_polys if q.area < 4000][:1] if len(civic_polys) > 4 else civic_polys)]
    focus = [_r(sum(p.x for p in civic) / len(civic)), _r(sum(p.y for p in civic) / len(civic))] if civic else center
    from .cameras import plan_cameras
    wpolys = [Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("water", []) if g.kind == "polygon"]
    cameras = plan_cameras(ext_poly, sorted(blds, key=lambda b: b["id"]),
                           [w for w in wpolys if w.geom_type == "Polygon" and not w.is_empty], terrain=terr)
    cameras.update({k: {a: b for a, b in v.items() if a != "type"} for k, v in lm_cams.items()})
    sj = build / "params" / "scene.json"
    write_json_if_changed(sj, {"area": area, "seed": seed, "center": [_r(v) for v in center],
                               "radius": _r(radius), "rect": rect, "focus": focus, "cameras": cameras,
                               "tiles": list(tile_pieces), "selection": str(scene_path), "island": full is not None,
                               "terrain": str(tfile) if terr is not None else None,
                               "placements": str(_pl) if (_pl := placements_mod.path_for(scene_path)).exists() else None})
    scene = build / "scene" / "scene.usda"
    asset_deps = " ".join(f"assets_{n}" for n in phonies)
    # the scene and its renders also depend on the selection layer and the OSM layer files
    src = " ".join(_rel(f) for f in data.layer_files)
    edges.append(f"build {scene}: scene {sj} {' '.join(layer_files)} | {core} {src}" + (f" {tfile}" if terr is not None else "") + "\n")
    for n, outs in phonies.items():
        edges.append(f"build assets_{n}: phony {' '.join(outs)}\n")
    edges.append(f"build tiles: phony {' '.join(tile_targets)}\n")
    all_targets = [str(scene)]
    for cam, png in (("iso", "scene"), ("top", "scene_top"), ("close", "scene_close"), ("close_street", "scene_close_street"),
                     *((c, f"scene_{c}") for c in cameras if c not in ("iso", "top"))):
        out = build / "renders" / f"{png}.png"
        edges.append(f"build {out}: render {scene} | {asset_deps} {src}\n  camera = /World/cameras/{cam}\n"
                     f"  width = 1600\n")
        all_targets.append(str(out))
    # the overview seen from the tile proxies only (no assets needed): the top and a 3/4 view of the whole area
    proxy_edges, proxy_pngs = [], []
    for cam in ("iso", "top"):
        out = build / "renders" / f"proxy_{cam}.png"
        proxy_edges.append(f"build {out}: render_proxy {scene}\n  camera = /World/cameras/{cam}\n  width = 2400\n")
        proxy_pngs.append(str(out))
    edges += proxy_edges + [f"build island: phony {' '.join(proxy_pngs)}\n"]
    # the selection layer seen from above with the flat guides on (review the selection as an image)
    selview = build / "selection" / "view.usda"
    edges.append(f"build {selview}: selview {sj} | {core} {src}\n")
    sel_png = build / "renders" / "selection.png"
    edges.append(f"build {sel_png}: render_guides {selview}\n  camera = /World/cameras/top\n  width = 1600\n")
    all_targets.append(str(sel_png))
    # animated sun: sun.usda (light animation) + scene_animated.usda (sun over scene), and 8 frames of the day
    sun_usd, animated = build / "scene" / "sun.usda", build / "scene" / "scene_animated.usda"
    edges.append(f"build {sun_usd} {animated}: sun {scene} | {src} {core} {_rel(str(Path(__file__).with_name('sun.py')))}\n"
                 f"  area = {area}\n  sun_file = {sun_usd}\n")
    sun_png = build / "renders" / "sun_strip.png"
    edges.append(f"build {sun_png}: sun_strip {animated} | {asset_deps}\n  camera = /World/cameras/iso\n")
    all_targets += [str(sun_usd), str(animated), str(sun_png)]
    # opt-in (`ninja sun_gif`, not in `all`): animated GIF of the whole day from the overview camera
    sun_gif = build / "renders" / "sun.gif"
    edges.append(f"build {sun_gif}: sun_gif {animated} | {asset_deps}\n  camera = /World/cameras/iso\n"
                 f"build sun_gif: phony {sun_gif}\n")
    stats = build / "stats.txt"
    edges.append(f"build {stats}: stats {scene} | {asset_deps}\n")
    all_targets.append(str(stats))
    # contact sheets for every asset type
    sheet_srcs = {n: " ".join(registry.source_files(t)) for n, t in types.items()}
    for n, t in types.items():
        su = build / "sheets" / f"{n}.usda"
        sp = build / "sheets" / f"{n}.png"
        lib_dep = f" || assets_{n}" if t.kind == "instanced" and n in phonies else ""
        edges.append(f"build {su}: sheet | {sheet_srcs[n]}{lib_dep}\n  type = {n}\n")
        edges.append(f"build {sp}: render {su}\n  camera = /World/cameras/iso\n")
        all_targets += [str(su), str(sp)]

    header = f"""# generated by `scad-city plan`: do not edit
ninja_required_version = 1.7
pool gpu
  depth = 1
width = 1200
rule asset
  command = {CMD} asset $in -o $usda
  description = ASSET $usda
rule batch
  command = {CMD} asset $in --outdir $outdir
  description = ASSETS $outdir ($in)
rule library
  command = {CMD} asset $in -o $usda
  description = LIBRARY $usda
rule tile
  command = {CMD} tile $in -o $out
  description = TILE $out
rule scene
  command = {CMD} scene $in -o $out
  description = SCENE $out
rule sheet
  command = {CMD} sheet $type -n 12 --seed 0 -o $out
  description = SHEET $out
rule render
  command = {CMD} render $in -o $out --camera $camera -w $width
  description = RENDER $out
  pool = gpu
rule selview
  command = {CMD} selection-view $in -o $out
  description = SELECTION VIEW $out
rule render_proxy
  command = {CMD} render $in -o $out --camera $camera -w $width --proxy
  description = RENDER (proxy) $out
  pool = gpu
rule render_guides
  command = {CMD} render $in -o $out --camera $camera -w $width --guides
  description = RENDER (guides) $out
  pool = gpu
rule sun
  command = {CMD} sun --area $area --scene $in -o $sun_file
  description = SUN $sun_file
rule sun_strip
  command = {CMD} sun-strip $in -o $out --camera $camera
  description = SUN STRIP $out
  pool = gpu
rule sun_gif
  command = {CMD} sun-preview $in -o $out --camera $camera
  description = SUN GIF $out
  pool = gpu
rule stats
  command = {CMD} stats $in > $out
  description = STATS $out
"""
    footer = f"build all: phony {' '.join(all_targets)}\n"
    showcase = sorted(full) if full is not None else None
    if showcase is None:
        footer += "default all\n"
    else:  # an island: the hierarchy (all tile layers = proxies), the proxy overview and the showcase tiles. The full build is opt-in.
        footer += f"build showcase: phony {' '.join('tile_' + t for t in showcase)}\n"
        footer += f"default {scene} island showcase\n"
    write_if_changed(out_ninja, header + "".join(edges) + footer)

    if depfile:
        pkg = Path(__file__).parent
        files = sorted(str(p.relative_to(Path.cwd())) if p.is_relative_to(Path.cwd()) else str(p)
                       for p in pkg.rglob("*.py"))
        dem = f" {terrain_mod.DEFAULT_PATH}" if terr is not None else ""
        extra = [str(Path(scene_path).with_name("showcase.txt"))] if full is not None else []
        write_if_changed(depfile, f"{out_ninja}: " + " ".join(_rel(f) for f in [*data.layer_files, *data.tile_files.values(), *extra])
                         + " " + " ".join(files) + dem + "\n")
    return counts
