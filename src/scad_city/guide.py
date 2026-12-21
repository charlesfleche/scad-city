"""The OSM layers (`scenes/<area>/osm.usda` + `osm/<tile>.usdc`): one flat-polygon *guide* prim per OSM element.

Layout (Z-up, meters; x = east, y = north around the island origin `grid.py`, stored in the layer metadata;
the geometry of a tile is local to the tile's south-west corner, which the tile Xform translates):

    /World/tiles/<tile>/<layer>/<name>  Xform   custom token  city:asset      = "building_residential"
                                             custom string city:osmId      = "way/123"
                                             custom <type> city:<param>    one per param OSM knows
                                             custom point3f[] city:outline / city:centerline / ...
                                             customData = {scad_city = {tags = {...}}}
    .../<name>/guide                 Mesh    purpose = "guide": flat triangulated polygon / ribbon (points are ONE
                                             Sphere prim, purpose guide, instead of an Xform + guide disc)

`<name>` is `way_123`, `node_45`, `rel_9` (OSM) or `gen_<asset>_<hash>` (elements invented at
fetch time: scattered trees, street lamps...). `read_scene()` is the inverse: it reads the
*composed* stage (osm.usda + selection layer) back into `Shape`s for `plan`.
"""

from __future__ import annotations

import math
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from pxr import Gf, Sdf, Usd, UsdGeom, Vt
from shapely.geometry import LineString, Point, Polygon

from . import grid, registry, tiles, usdio
from .assets.base import Shape
from .palette import hex_color
from .util import short_hash

# `city:` attributes that are not params
RESERVED = {"asset", "osmId", "outline", "holes", "holeCounts", "centerline", "variant"}
GUIDE_Z = {"ground": 0.0, "water": 0.08, "railway": 0.1, "roads": 0.12}  # guide heights per layer (m)
DEFAULT_GUIDE_Z = 0.16
OSM_PREFIX = {"node": "node", "way": "way", "relation": "rel"}
_TYPE = {float: Sdf.ValueTypeNames.Double, int: Sdf.ValueTypeNames.Int,
         bool: Sdf.ValueTypeNames.Bool, str: Sdf.ValueTypeNames.String}


def prim_name(shape: Shape) -> str:
    """`way_123` for OSM elements (`way/123#1` -> `way_123_1`), `gen_<asset>_<hash>` otherwise."""
    m = re.fullmatch(r"(node|way|relation)/(\d+)(?:#(\d+))?", shape.id)
    if m:
        return f"{OSM_PREFIX[m[1]]}_{m[2]}" + (f"_{m[3]}" if m[3] else "")
    return f"gen_{shape.asset}_{short_hash(shape.id)}"


def _param_type(asset: str, name: str, value):
    try:
        for p in registry.get(asset).params:
            if p.name == name:
                return p.type
    except KeyError:
        pass
    return type(value) if type(value) in _TYPE else str


def triangulate(rings) -> tuple[list[tuple[float, float]], list[tuple[int, int, int]]]:
    """Counter-clockwise triangles of a polygon (holes are cut out, no extra vertices)."""
    poly = Polygon(rings[0], rings[1:])
    if not poly.is_valid:
        poly = poly.buffer(0)
    pts: list[tuple[float, float]] = []
    index: dict[tuple[float, float], int] = {}
    tris = []
    try:
        tri_geoms = list(shapely.constrained_delaunay_triangles(poly).geoms)
    except Exception:  # degenerate input: fan of the outer ring
        tri_geoms = []
        c = list(Polygon(rings[0]).exterior.coords)[:-1]
        tri_geoms = [Polygon([c[0], c[i], c[i + 1]]) for i in range(1, len(c) - 1)]
    for t in tri_geoms:
        ids = []
        for x, y in list(t.exterior.coords)[:3]:
            k = (round(x, 4), round(y, 4))
            if k not in index:
                index[k] = len(pts)
                pts.append(k)
            ids.append(index[k])
        (ax, ay), (bx, by), (cx, cy) = (pts[i] for i in ids)
        area2 = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        if abs(area2) < 1e-9:
            continue
        tris.append((ids[0], ids[1], ids[2]) if area2 > 0 else (ids[0], ids[2], ids[1]))
    return pts, tris


def _guide_geometry(shape: Shape, radius: float):
    """(points xy, triangles) of the flat guide, in the prim's local frame."""
    if shape.kind == "polygon":
        return triangulate(shape.rings)
    if shape.kind == "polyline":
        w = float(shape.params.get("width", 2.0) or 2.0)
        ribbon = LineString(shape.rings[0]).buffer(w / 2, cap_style=2, join_style=2, mitre_limit=2)
        if ribbon.geom_type != "Polygon" or ribbon.is_empty:
            return [], []
        return triangulate([list(ribbon.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in ribbon.interiors])
    n = 8
    ring = [(radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return ring, [(0, i, i + 1) for i in range(1, n - 1)]


def define_guide_mesh(layer: Sdf.Layer, path: str, pts_xy, tris, z: float, color_hex: str, purpose="guide"):
    """A flat triangle mesh at height `z`: purpose `guide` (default) or `guide`."""
    m = usdio.sdf_prim(layer, path, "Mesh")
    pts = np.round(np.array([(x, y, z) for x, y in pts_xy], dtype=np.float64), 3).astype(np.float32).reshape(-1, 3)
    tri = np.array(tris, dtype=np.int32).reshape(-1, 3)
    A = Sdf.ValueTypeNames
    usdio.sdf_attr(m, "points", A.Point3fArray, Vt.Vec3fArray.FromNumpy(pts))
    usdio.sdf_attr(m, "faceVertexCounts", A.IntArray, Vt.IntArray.FromNumpy(np.full(len(tri), 3, dtype=np.int32)))
    usdio.sdf_attr(m, "faceVertexIndices", A.IntArray, Vt.IntArray.FromNumpy(tri.reshape(-1)))
    if len(pts):
        usdio.sdf_attr(m, "extent", A.Float3Array, Vt.Vec3fArray([Gf.Vec3f(*map(float, pts.min(0))),
                                                                   Gf.Vec3f(*map(float, pts.max(0)))]))
    usdio.sdf_attr(m, "doubleSided", A.Bool, True, uniform=True)
    usdio.sdf_attr(m, "subdivisionScheme", A.Token, "none", uniform=True)
    usdio.sdf_attr(m, "purpose", A.Token, purpose, uniform=True)
    c = tuple(v ** 2.2 for v in hex_color(color_hex))  # displayColor is linear; palette hex is sRGB
    usdio.sdf_attr(m, "primvars:displayColor", A.Color3fArray, Vt.Vec3fArray([Gf.Vec3f(*c)]),
                   interpolation="constant")
    return m


def _points(ring):
    return Vt.Vec3fArray([Gf.Vec3f(round(float(x), 3), round(float(y), 3), 0.0) for x, y in ring])


def write_shape(layer: Sdf.Layer, shape: Shape, parent: str, name: str, z: float, color: str, radius: float):
    """Author one element: the Xform with its `city:` attributes and its `guide` child."""
    A = Sdf.ValueTypeNames
    path = f"{parent}/{name}"
    # a point is ONE prim (a small guide sphere carrying the city: data): millions of trees must stay cheap to traverse
    x = usdio.sdf_prim(layer, path, "Sphere" if shape.kind == "point" else "Xform")
    x.kind = "group"  # keeps the model hierarchy unbroken down to the `render` component below it
    usdio.sdf_attr(x, "city:asset", A.Token, shape.asset, custom=True)
    usdio.sdf_attr(x, "city:osmId", A.String, shape.id, custom=True)
    for k, v in sorted(shape.params.items()):
        typ = _param_type(shape.asset, k, v)
        usdio.sdf_attr(x, f"city:{k}", _TYPE[typ], typ(v), custom=True)
    if shape.kind == "polygon":
        usdio.sdf_attr(x, "city:outline", A.Point3fArray, _points(shape.rings[0]), custom=True)
        if len(shape.rings) > 1:
            usdio.sdf_attr(x, "city:holeCounts", A.IntArray, Vt.IntArray([len(r) for r in shape.rings[1:]]), custom=True)
            usdio.sdf_attr(x, "city:holes", A.Point3fArray, _points([p for r in shape.rings[1:] for p in r]), custom=True)
        pts, tris = _guide_geometry(shape, radius)
    elif shape.kind == "polyline":
        usdio.sdf_attr(x, "city:centerline", A.Point3fArray, _points(shape.rings[0]), custom=True)
        pts, tris = _guide_geometry(shape, radius)
    else:
        px, py = shape.rings[0][0]
        usdio.sdf_xform_ops(x, (round(px, 3), round(py, 3), 0.0))
        pts, tris = _guide_geometry(shape, radius)
    if shape.tags:
        x.customData = {usdio.META_KEY: {"tags": {str(k): str(v) for k, v in shape.tags.items()}}}
    if shape.kind == "point":
        usdio.sdf_attr(x, "radius", A.Double, float(radius))
        usdio.sdf_attr(x, "extent", A.Float3Array, Vt.Vec3fArray([Gf.Vec3f(-radius, -radius, -radius), Gf.Vec3f(radius, radius, radius)]))
        usdio.sdf_attr(x, "purpose", A.Token, "guide", uniform=True)
        c = tuple(v ** 2.2 for v in hex_color(color))
        usdio.sdf_attr(x, "primvars:displayColor", A.Color3fArray, Vt.Vec3fArray([Gf.Vec3f(*c)]), interpolation="constant")
        return
    define_guide_mesh(layer, f"{path}/guide", pts, tris, z, color)


def owner_tile(shape: Shape) -> str:
    """The tile that owns a shape: the one holding its centroid (a feature is never duplicated)."""
    ring = shape.rings[0]
    if shape.kind == "point":
        cx, cy = ring[0]
    else:
        try:
            g = Polygon(ring, shape.rings[1:]) if shape.kind == "polygon" else LineString(ring)
            c = g.centroid
            cx, cy = (c.x, c.y) if not c.is_empty else ring[0]
        except Exception:
            cx = sum(p[0] for p in ring) / len(ring)
            cy = sum(p[1] for p in ring) / len(ring)
    i, j = grid.tile_of(cx, cy)
    if shape.kind != "point" and (i, j) not in _island_tiles():
        # a huge shape (the St Lawrence polygon) whose centroid is off the island grid would own a tile that has no
        # file: give it to the tile of the outline point nearest to the island box (that tile holds its member ways)
        from shapely.ops import nearest_points

        s, w, n, e = grid.ISLAND_BBOX
        (x0, y0), (x1, y1) = grid.projection().to_local(s, w), grid.projection().to_local(n, e)
        from shapely.geometry import box

        line = Polygon(ring).exterior if shape.kind == "polygon" else LineString(ring)
        inside = line.intersection(box(x0, y0, x1, y1))
        if not inside.is_empty:  # shapes wholly off the island (tests, other cities) keep their centroid tile
            p = nearest_points(inside, Point(min(max(cx, x0), x1), min(max(cy, y0), y1)))[0]
            return grid.tile_name_of(p.x, p.y)
    return grid.tile_name(i, j)


_ISLAND_TILES: set | None = None


def _island_tiles() -> set:
    global _ISLAND_TILES
    if _ISLAND_TILES is None:
        _ISLAND_TILES = set(grid.tiles_in_bbox(grid.ISLAND_BBOX))
    return _ISLAND_TILES


def localized(shape: Shape, ox: float, oy: float) -> Shape:
    """The same shape in the local frame of a tile whose south-west corner is (ox, oy)."""
    rings = [[(x - ox, y - oy) for x, y in r] for r in shape.rings]
    return Shape(shape.kind, rings, shape.params, shape.id, shape.asset, shape.tags, shape.prim)


def by_tile(shapes: dict[str, list[Shape]]) -> dict[str, dict[str, list[Shape]]]:
    """{asset: [Shape]} (island coordinates) -> {tile: {asset: [Shape]}} by centroid ownership."""
    out: dict[str, dict[str, list[Shape]]] = {}
    for asset, items in shapes.items():
        for s in items:
            out.setdefault(owner_tile(s), {}).setdefault(asset, []).append(s)
    return out


def write_tile_layer(path: str | Path, tile: str, shapes: dict[str, list[Shape]], meta: dict | None = None
                     ) -> dict[str, int]:
    """Write one tile's OSM layer `<path>` from `{asset: [Shape]}` in island coordinates (stored tile-local).
    Returns the number of prims per asset."""
    from .assets.ground import PRIORITY

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    layer = Sdf.Layer.CreateNew(str(path))
    layer.defaultPrim = "World"
    layer.pseudoRoot.SetInfo("upAxis", "Z")
    layer.pseudoRoot.SetInfo("metersPerUnit", 1.0)
    types = registry.all_types()
    ox, oy = grid.origin_of_name(tile)
    counts: dict[str, int] = {}
    used: dict[str, set[str]] = {}
    with Sdf.ChangeBlock():  # batch the notices: one per spec made authoring 160k prims several times slower
        tiles.define_tile(layer, tile)
        for asset, items in shapes.items():
            t = types[asset]
            counts[asset] = len(items)
            if items and t.layer not in used:
                used[t.layer] = set()
                tiles.define_layer_prim(layer, tile, t.layer)
            for s in items:
                name = prim_name(s)
                while name in used[t.layer]:
                    name += "_"
                used[t.layer].add(name)
                z = GUIDE_Z.get(t.layer, DEFAULT_GUIDE_Z)
                if asset == "ground":
                    z += 0.02 * PRIORITY.get(s.params.get("landuse"), 2)
                write_shape(layer, localized(s, ox, oy), f"{grid.tile_prim_path(tile)}/{t.layer}", name, z,
                            t.shape_color(s), t.guide_radius)
    usdio.set_layer_meta(layer, {"kind": "osm-tile", "tile": tile, **(meta or {})})
    layer.Save()
    return counts


def hand_shape_path(shape: Shape, name: str) -> str:
    """Where `add_hand_shape` puts a shape: /World/tiles/<tile>/<layer>/<name>."""
    return f"{grid.tile_prim_path(owner_tile(shape))}/{registry.get(shape.asset).layer}/{name}"


def add_hand_shape(layer: Sdf.Layer, shape: Shape, name: str, z: float = DEFAULT_GUIDE_Z) -> str:
    """Hand-add a shape (island coordinates) to a layer, normally the selection layer: it is authored under the
    tile that owns it, in tile-local coordinates, like the imported ones. Returns the prim path."""
    t = registry.get(shape.asset)
    tile = owner_tile(shape)
    ox, oy = grid.origin_of_name(tile)
    tiles.define_tile(layer, tile)
    tiles.define_layer_prim(layer, tile, t.layer)
    parent = f"{grid.tile_prim_path(tile)}/{t.layer}"
    write_shape(layer, localized(shape, ox, oy), parent, name, z, t.shape_color(shape), t.guide_radius)
    return f"{parent}/{name}"


def write_osm_root(folder: str | Path, tile_files: list[Path], meta: dict) -> Path:
    """`<folder>/osm.usda`: sublayers every tile layer (`osm/<tile>.usd[ac]`) and carries the metadata
    (origin, area, bbox, seed, command). Small: the geometry is in the tile layers."""
    folder = Path(folder)
    out = folder / "osm.usda"
    out.unlink(missing_ok=True)
    layer = Sdf.Layer.CreateNew(str(out))
    layer.defaultPrim = "World"
    layer.pseudoRoot.SetInfo("upAxis", "Z")
    layer.pseudoRoot.SetInfo("metersPerUnit", 1.0)
    for f in sorted(tile_files, key=lambda f: f.name):
        layer.subLayerPaths.append(usdio.rel(out, f))
    usdio.sdf_prim(layer, "/World", "Xform").kind = "group"
    usdio.set_layer_meta(layer, meta)
    layer.Save()
    return out


def write_osm_layer(folder: str | Path, shapes: dict[str, list[Shape]], meta: dict, fmt: str = "usdc"
                    ) -> dict[str, int]:
    """Write `<folder>/osm.usda` and one `<folder>/osm/<tile>.<fmt>` per tile holding shapes, from
    `{asset: [Shape]}` in island coordinates. Returns the number of prims per asset."""
    folder = Path(folder)
    shutil.rmtree(folder / "osm", ignore_errors=True)
    counts: dict[str, int] = {n: 0 for n in shapes}
    files = []
    for tile, per_asset in sorted(by_tile(shapes).items()):
        f = folder / "osm" / f"{tile}.{fmt}"
        for n, c in write_tile_layer(f, tile, per_asset).items():
            counts[n] += c
        files.append(f)
    write_osm_root(folder, files, meta)
    return counts


# ---- reading ---------------------------------------------------------------------------------
@dataclass
class SceneData:
    origin: tuple[float, float]
    seed: int = 0
    area: str = "area"
    bbox: list[float] | None = None
    boundary: list[tuple[float, float]] | None = None  # ring, local meters
    layer_files: list[str] = field(default_factory=list)  # every layer of the composed stage
    shapes: list[Shape] = field(default_factory=list)
    tile_files: dict[str, str] = field(default_factory=dict)  # island: every tile layer of the OSM layer (a plan dependency)


def osm_meta(stage: Usd.Stage) -> dict:
    """The `scad_city` layer metadata of the OSM layer (the one with an `origin`) in the stage."""
    for layer in stage.GetLayerStack():
        meta = usdio._from_usd(layer.customLayerData.get(usdio.META_KEY, {}))
        if "origin" in meta and "bbox" in meta:
            return meta
    raise ValueError("no OSM layer (customLayerData scad_city.origin) in the sublayers: run `scad-city import`")


def _ring(attr, origin=(0.0, 0.0)) -> list[tuple[float, float]]:
    """Points of a point3f[] attribute, shifted by `origin` (the tile's corner: tile-local -> island meters)."""
    return [(float(p[0]) + origin[0], float(p[1]) + origin[1]) for p in (attr.Get() or [])]


def tile_origin_of_prim(prim: Usd.Prim) -> tuple[float, float]:
    """South-west corner of the tile a prim lives in (0, 0 for prims outside /World/tiles)."""
    t = grid.tile_in_path(str(prim.GetPath()))
    return grid.origin_of_name(t) if t else (0.0, 0.0)


def layer_prims(stage: Usd.Stage, layer_name: str):
    """Every prim of a scene layer (`utilities`...), across all tiles: (prim, tile origin)."""
    tiles_root = stage.GetPrimAtPath(grid.TILES_ROOT)
    for t in (tiles_root.GetChildren() if tiles_root else []):
        grp = t.GetChild(layer_name)
        if grp:
            origin = tile_origin_of_prim(grp)
            for p in grp.GetChildren():
                yield p, origin


def osm_tile_files(path: str | Path) -> dict[str, str]:
    """{tile: tile layer file} of the OSM layer (`osm.usda`) under the selection layer `path`, read without composing."""
    root = Sdf.Layer.FindOrOpen(str(path))
    base = Path(root.realPath).parent
    for p_ in root.subLayerPaths:
        osm = Sdf.Layer.FindOrOpen(str(base / p_))
        if osm and "origin" in usdio._from_usd(osm.customLayerData.get(usdio.META_KEY, {})):
            sub = Path(osm.realPath).parent
            return {Path(q).stem: str((sub / q).resolve()) for q in osm.subLayerPaths}
    return {}


def _tiles_stage(root: Sdf.Layer, sess, tiles: list[str], scopes: list[str] | None) -> Usd.Stage:
    """A stage over the selection layer's own opinions and only these tile layers (not the other ~1,400 of an island: opening
    them all takes 30 GB and minutes). `scopes`: also compose only these layer scopes (`roads`, `residential`...) of the tiles."""
    base = Path(root.realPath).parent
    files = osm_tile_files(root.realPath)
    osm_files, meta_layer = set(), Sdf.Layer.CreateAnonymous("osm-meta")  # (the OSM layer's metadata, without its 1,400 sublayers)
    for p_ in root.subLayerPaths:
        l = Sdf.Layer.FindOrOpen(str(base / p_))
        if l and "origin" in usdio._from_usd(l.customLayerData.get(usdio.META_KEY, {})):
            osm_files.add(str((base / p_).resolve()))
            meta_layer.customLayerData = l.customLayerData
    lay = Sdf.Layer.CreateAnonymous()
    lay.TransferContent(root)
    if (w := lay.GetPrimAtPath("/World")) and w.specifier != Sdf.SpecifierDef:
        w.specifier = Sdf.SpecifierDef  # (the tile layers define it; with none, `/World/boundary` would not be traversed)
    subs = [str((base / p_).resolve()) for p_ in root.subLayerPaths]
    lay.subLayerPaths[:] = [f for f in subs if f not in osm_files] + [files[t] for t in tiles] + [meta_layer.identifier]  # the selection stays stronger than the OSM
    mask = Usd.StagePopulationMask()
    mask.Add("/World/boundary")
    for t in tiles:
        for sc in ([*scopes, "landmarks"] if scopes else [None]):
            mask.Add(f"/World/tiles/{t}" + (f"/{sc}" if sc else ""))
    return Usd.Stage.OpenMasked(lay, sess, mask) if sess else Usd.Stage.OpenMasked(lay, mask)


def read_scene(path: str | Path, geometry_only: bool = False, tiles: list[str] | None = None,
               scopes: list[str] | None = None) -> SceneData:
    """Compose `path` (a selection layer, or osm.usda itself) and read every active prim that has
    a `city:asset` into a Shape (island meters); inactive prims (and their children) are skipped by USD itself.
    `tiles` (and `scopes`, the layer scopes wanted in them): compose only those, selection included: an island does not fit in memory.
    Polygon and line prims store tile-local coordinates (their own Xform must stay identity: edit the
    outline); a point's position is its composed Xform translation, so moving it in usdview works."""
    from . import placements

    sess = placements.session_layer_for(path)  # scenes/placements.usda (manual layer) is the strongest opinion
    root = Sdf.Layer.FindOrOpen(str(path))
    if tiles is not None:
        stage = _tiles_stage(root, sess, tiles, scopes)
    else:
        stage = Usd.Stage.Open(root, sess) if sess else Usd.Stage.Open(str(path))
    meta = osm_meta(stage)
    data = SceneData(tuple(meta["origin"]), int(meta.get("seed", 0)), meta.get("area", "area"), meta.get("bbox"))
    data.layer_files = [l.realPath for l in stage.GetLayerStack() if l.realPath]
    types = registry.all_types()
    cache = UsdGeom.XformCache()  # only point positions use the prim transform (see below)
    for prim in stage.Traverse():
        a = prim.GetAttribute("city:asset")
        if not a:
            continue
        asset = a.Get()
        if asset == "boundary":
            data.boundary = _ring(prim.GetAttribute("city:outline"))  # island meters (/World/boundary)
            continue
        if asset not in types:
            print(f"warning: unknown asset type {asset!r} on {prim.GetPath()}, ignored")
            continue
        geometry = types[asset].geometry
        origin = tile_origin_of_prim(prim)
        rings: list[list[tuple[float, float]]] = []
        if geometry == "polygon":
            attr = prim.GetAttribute("city:outline")
            if attr and attr.Get():
                rings = [_ring(attr, origin)]
                hc, hp = prim.GetAttribute("city:holeCounts"), prim.GetAttribute("city:holes")
                if hc and hp and hc.Get():
                    flat, i = _ring(hp, origin), 0
                    for n in hc.Get():
                        rings.append(flat[i:i + n])
                        i += n
            else:  # hand-drawn: use the points of the `guide` mesh as the outline
                m = prim.GetChild("guide")
                pts = UsdGeom.Mesh(m).GetPointsAttr().Get() if m else None
                if not pts:
                    continue
                rings = [[(float(p[0]) + origin[0], float(p[1]) + origin[1]) for p in pts]]
            if len(rings[0]) < 3:
                continue
            kind = "polygon"
        elif geometry == "line":
            attr = prim.GetAttribute("city:centerline")
            rings = [_ring(attr, origin)] if attr and attr.Get() else []
            if not rings or len(rings[0]) < 2:
                continue
            kind = "polyline"
        else:
            p = cache.GetLocalToWorldTransform(prim).ExtractTranslation()
            rings, kind = [[(float(p[0]), float(p[1]))]], "point"
        params, tags, ident = {}, {}, ""
        if not geometry_only:
            for prop in prim.GetAuthoredPropertiesInNamespace("city"):
                n = prop.GetName().split(":", 1)[1]
                if n not in RESERVED or n == "variant":
                    params[n] = prop.Get()
            oid = prim.GetAttribute("city:osmId")
            ident = oid.Get() if oid and oid.Get() else f"hand/{prim.GetName()}"
            tags = (prim.GetCustomDataByKey("scad_city:tags") or {})
        data.shapes.append(Shape(kind, rings, params, ident, asset, dict(tags), str(prim.GetPath())))
    return data
