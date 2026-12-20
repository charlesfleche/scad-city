"""The OSM layer (`scenes/<area>/osm.usda`): one flat-polygon *guide* prim per OSM element.

Layout (Z-up, meters; x = east, y = north around a local origin stored in the layer metadata):

    /World/<layer>/<name>            Xform   custom token  city:asset      = "building_residential"
                                             custom string city:osmId      = "way/123"
                                             custom <type> city:<param>    one per param OSM knows
                                             custom point3f[] city:outline / city:centerline / ...
                                             customData = {scad_city = {tags = {...}}}
    /World/<layer>/<name>/guide      Mesh    purpose = "guide": flat triangulated polygon / ribbon / disc

`<name>` is `way_123`, `node_45`, `rel_9` (OSM) or `gen_<asset>_<hash>` (elements invented at
fetch time: scattered trees, street lamps...). `read_scene()` is the inverse: it reads the
*composed* stage (osm.usda + selection layer) back into `Shape`s for `plan`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from pxr import Gf, Sdf, Usd, UsdGeom, Vt
from shapely.geometry import LineString, Point, Polygon

from . import registry, usdio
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
    x = usdio.sdf_prim(layer, path, "Xform")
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
    define_guide_mesh(layer, f"{path}/guide", pts, tris, z, color)


def write_osm_layer(path: str | Path, shapes: dict[str, list[Shape]], meta: dict) -> dict[str, int]:
    """Write osm.usda from `{asset: [Shape]}`. `meta` goes to customLayerData["scad_city"]
    (origin, area, bbox, seed, command...). Returns the number of prims per asset."""
    from .assets.ground import PRIORITY

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    layer = Sdf.Layer.CreateNew(str(path))
    layer.defaultPrim = "World"
    layer.pseudoRoot.SetInfo("upAxis", "Z")
    layer.pseudoRoot.SetInfo("metersPerUnit", 1.0)
    usdio.sdf_prim(layer, "/World", "Xform")
    types = registry.all_types()
    counts: dict[str, int] = {}
    for lname in registry.layers():
        usdio.sdf_prim(layer, f"/World/{lname}", "Xform")
    with Sdf.ChangeBlock():  # batch the notices: one per spec made authoring 160k prims several times slower
        for asset, items in shapes.items():
            t = types[asset]
            counts[asset] = len(items)
            used: set[str] = set()
            for s in items:
                name = prim_name(s)
                while name in used:
                    name += "_"
                used.add(name)
                z = GUIDE_Z.get(t.layer, DEFAULT_GUIDE_Z)
                if asset == "ground":
                    z += 0.02 * PRIORITY.get(s.params.get("landuse"), 2)
                write_shape(layer, s, f"/World/{t.layer}", name, z, t.shape_color(s), t.guide_radius)
    usdio.set_layer_meta(layer, meta)
    layer.Save()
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


def osm_meta(stage: Usd.Stage) -> dict:
    """The `scad_city` layer metadata of the OSM layer (the one with an `origin`) in the stage."""
    for layer in stage.GetLayerStack():
        meta = usdio._from_usd(layer.customLayerData.get(usdio.META_KEY, {}))
        if "origin" in meta and "bbox" in meta:
            return meta
    raise ValueError("no OSM layer (customLayerData scad_city.origin) in the sublayers: run `scad-city import`")


def _ring(attr) -> list[tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in (attr.Get() or [])]


def read_scene(path: str | Path, geometry_only: bool = False) -> SceneData:
    """Compose `path` (a selection layer, or osm.usda itself) and read every active prim that has
    a `city:asset` into a Shape; inactive prims (and their children) are skipped by USD itself.
    Polygon and line prims are read in world coordinates (their Xform must stay identity: edit the
    outline); a point's position is its Xform translation, so moving it in usdview works."""
    stage = Usd.Stage.Open(str(path))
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
            data.boundary = _ring(prim.GetAttribute("city:outline"))
            continue
        if asset not in types:
            print(f"warning: unknown asset type {asset!r} on {prim.GetPath()}, ignored")
            continue
        geometry = types[asset].geometry
        rings: list[list[tuple[float, float]]] = []
        if geometry == "polygon":
            attr = prim.GetAttribute("city:outline")
            if attr and attr.Get():
                rings = [_ring(attr)]
                hc, hp = prim.GetAttribute("city:holeCounts"), prim.GetAttribute("city:holes")
                if hc and hp and hc.Get():
                    flat, i = _ring(hp), 0
                    for n in hc.Get():
                        rings.append(flat[i:i + n])
                        i += n
            else:  # hand-drawn: use the points of the `guide` mesh as the outline
                m = prim.GetChild("guide")
                pts = UsdGeom.Mesh(m).GetPointsAttr().Get() if m else None
                if not pts:
                    continue
                rings = [[(float(p[0]), float(p[1])) for p in pts]]
            if len(rings[0]) < 3:
                continue
            kind = "polygon"
        elif geometry == "line":
            attr = prim.GetAttribute("city:centerline")
            rings = [_ring(attr)] if attr and attr.Get() else []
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
