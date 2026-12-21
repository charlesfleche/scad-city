"""The selection layer `scenes/<area>/scene.usda` and `scad-city select`.

The selection layer sublayers `./osm.usda` (which sublayers one OSM layer per tile) and only holds
*opinions about it*:

    over "World" { over "tiles" { over "t_ep02_nm03" { over "residential" {
        over "way_123" (active = false) {} } } } }                                           deselected
    over "rel_5182708" { custom int city:levels = 8 }                                       override (same path)
    def Xform "boundary" { city:asset = "boundary", city:outline, mesh `guide` (guide) }  slab/clip

Everything `select` authors goes through the layer's own specs, so opinions it does not own
(hand-written overrides, hand-added prims, comments-free formatting aside) are preserved.
Deactivations authored by `--keep-polygon` carry `customData = {selectedBy = "keep-polygon"}`;
running it again with another polygon replaces exactly those. `--deactivate` / `--activate`
are manual decisions (`selectedBy = "manual"`) that the polygon never overrides.
"""

from __future__ import annotations

from pathlib import Path

import shapely
import shapely.prepared
from pxr import Gf, Sdf, Usd, UsdGeom, Vt
from shapely.geometry import LineString, Point, Polygon

from . import grid, guide, registry, usdio
from .geo import Projection

POLYGON, MANUAL = "keep-polygon", "manual"
POLYGON_LAYER = "keep-polygon.usdc"  # generated sublayer next to scene.usda: every deactivation `--keep-polygon` authors
BOUNDARY = "/World/boundary"
TILE_REACH = 300.0  # m: features of a tile (footprints, props) stay within this of its square, except the water polygons
FOOTPRINT_TOLERANCE = 0.3  # m: a footprint must lie inside the polygon within this margin


def parse_polygon(text: str, proj: Projection) -> list[tuple[float, float]]:
    """'lat,lon lat,lon ...' -> ring in local meters."""
    ring = []
    for tok in text.split():
        lat, lon = (float(v) for v in tok.split(","))
        ring.append(proj.to_local(lat, lon))
    if len(ring) < 3:
        raise ValueError("a polygon needs at least 3 points")
    return ring


def _ensure(path: Path):
    """Create the selection layer (sublayering ./osm.usda) if it is missing."""
    if not path.exists():
        from .fetchbuild import existing_osm_layer

        osm = existing_osm_layer(path.parent)
        if osm is None:
            raise ValueError(f"{path.parent}/osm.usda not found: run `scad-city import --area {path.parent.name} --bbox ...` first")
        layer = Sdf.Layer.CreateNew(str(path))  # no Usd.Stage here: opening one would compose every prim of an island
        layer.pseudoRoot.SetInfo("upAxis", "Z")
        layer.pseudoRoot.SetInfo("metersPerUnit", 1.0)
        layer.subLayerPaths.append(f"./{osm.name}")
        layer.defaultPrim = "World"
        layer.comment = "Selection layer: opinions about osm.usda (active=false, city:<param> overrides, hand-added prims)."
        layer.Save()


def _stage(path: Path) -> Usd.Stage:
    """Open the selection layer for editing (created, sublayering ./osm.usda, if missing)."""
    _ensure(path)
    stage = Usd.Stage.Open(str(path))
    stage.SetEditTarget(stage.GetRootLayer())
    return stage


def _spec(layer: Sdf.Layer, path) -> Sdf.PrimSpec | None:
    return layer.GetPrimAtPath(Sdf.Path(str(path)))


def _is_empty_over(spec: Sdf.PrimSpec) -> bool:
    return (spec.specifier == Sdf.SpecifierOver and not spec.nameChildren and not spec.properties
            and not spec.hasReferences and not len(spec.variantSelections) and not len(spec.customData)
            and "active" not in spec.ListInfoKeys())


def _prune(layer: Sdf.Layer, path: Sdf.Path):
    """Remove `path`'s spec if it became an empty over, then its empty over ancestors."""
    while path != Sdf.Path.absoluteRootPath:
        spec = layer.GetPrimAtPath(path)
        if spec is None or not _is_empty_over(spec):
            return
        parent = layer.GetPrimAtPath(path.GetParentPath())
        del (parent.nameChildren if parent else layer.rootPrims)[spec.name]
        path = path.GetParentPath()


def _owner(spec: Sdf.PrimSpec | None) -> str | None:
    return (spec.customData or {}).get("selectedBy") if spec else None


def _set_active(stage, path: Sdf.Path, active: bool | None, owner: str | None):
    """Author (active=False/True) or clear (None) the opinion on `path` in the root layer.
    `stage` may be a Usd.Stage or the Sdf.Layer itself."""
    layer = stage if isinstance(stage, Sdf.Layer) else stage.GetRootLayer()
    if active is None:
        spec = layer.GetPrimAtPath(path)
        if spec:
            spec.ClearInfo("active")
            spec.ClearInfo("customData")
            _prune(layer, path)
        return
    spec = Sdf.CreatePrimInLayer(layer, path)  # missing prims (and ancestors) become overs; no stage recomposition
    spec.active = active
    spec.customData = {"selectedBy": owner}


def _iter_specs(spec: Sdf.PrimSpec):
    for child in spec.nameChildren:
        yield child
        yield from _iter_specs(child)


def clear_polygon_deactivations(stage) -> int:
    """Remove every opinion previously authored by `--keep-polygon` (not manual ones)."""
    layer = stage if isinstance(stage, Sdf.Layer) else stage.GetRootLayer()
    paths = [s.path for r in layer.rootPrims for s in [r, *_iter_specs(r)] if _owner(s) == POLYGON]
    with Sdf.ChangeBlock():
        for p in paths:
            _set_active(layer, p, None, None)
    for p in paths:  # prune once the block closed (inside it the specs still report their old info)
        _prune(layer, p)
    return len(paths)


def _inside(shape, region: Polygon, prepared=None, grown=None) -> bool:
    """Keep rule of `--keep-polygon`, per asset kind: footprints must be fully inside (0.3 m
    tolerance), points are tested by position, aggregates (lines, landuse/water) by intersection."""
    t = registry.all_types()[shape.asset]
    prepared = prepared or shapely.prepared.prep(region)  # prepared geometries: fast repeated tests
    grown = grown or shapely.prepared.prep(region.buffer(FOOTPRINT_TOLERANCE))
    if shape.kind == "point":
        return prepared.contains(Point(*shape.rings[0][0]))
    if shape.kind == "polygon":
        poly = Polygon(shape.rings[0], shape.rings[1:])
        poly = poly if poly.is_valid else poly.buffer(0)
        return grown.contains(poly) if t.kind == "footprint" else prepared.intersects(poly)
    line = LineString(shape.rings[0])
    if shape.asset == "power_line":  # a span is kept only when both of its poles are
        return prepared.contains(line)
    if shape.asset == "service_drop":  # pole end and house end (house kept within the footprint tolerance)
        return grown.contains(line)
    return prepared.intersects(line)


class OsmTiles:
    """The per-tile OSM layers behind `osm.usda`, opened one by one (never composed into a stage)."""

    def __init__(self, base: Sdf.Layer):
        root = Path(base.realPath).parent
        self.files = {Path(p).stem: str(root / p) for p in base.subLayerPaths}
        self.layers: dict[str, Sdf.Layer | None] = {}

    def layer_of(self, path) -> Sdf.Layer | None:
        t = grid.tile_in_path(str(path))
        if t not in self.files:
            return None
        if t not in self.layers:
            self.layers[t] = Sdf.Layer.FindOrOpen(self.files[t])
        return self.layers[t]

    def attr(self, path: Sdf.Path, name: str):
        lay = self.layer_of(path)
        return lay.GetAttributeAtPath(path.AppendProperty(name)) if lay else None


def _osm_layer(layer: Sdf.Layer) -> tuple[Sdf.Layer, dict]:
    """The OSM sublayer of the selection layer and its metadata, without composing a stage."""
    base = Path(layer.realPath).parent
    for sub in layer.subLayerPaths:
        sl = Sdf.Layer.FindOrOpen(str(base / sub))
        meta = usdio._from_usd(sl.customLayerData.get(usdio.META_KEY, {})) if sl else {}
        if "origin" in meta and "bbox" in meta:
            return sl, meta
    raise ValueError("no OSM layer (customLayerData scad_city.origin) in the sublayers: run `scad-city import`")


def keep_polygon(layer: Sdf.Layer, text: str) -> list[str]:
    """Edits `layer` directly (no Usd.Stage is alive meanwhile: every authored change would
    recompose it); `guide.read_scene` composes its own temporary stage to list the shapes."""
    stage = layer
    path = layer.realPath
    meta = _osm_layer(layer)[1]
    proj = Projection(*meta["origin"])
    ring = parse_polygon(text, proj)
    region = Polygon(ring)
    if not region.is_valid:
        raise ValueError("the polygon is self-intersecting")
    cleared = clear_polygon_deactivations(stage)  # (older scenes kept the polygon's overs in this very layer)
    poly = _polygon_layer(layer)
    poly.Clear()
    # re-read after clearing so every prim not manually deactivated is considered
    prepared = shapely.prepared.prep(region)
    grown = shapely.prepared.prep(region.buffer(FOOTPRINT_TOLERANCE))
    # An island does not fit in memory: tiles wholly inside the polygon are kept and tiles wholly outside are dropped
    # without reading them; only the tiles the outline crosses (and the ones with manual opinions) are read shape by shape.
    kept, outside, drop_tiles, read, n_shapes = [], [], [], [], 0
    osm_layer = _osm_layer(layer)[0]
    manual_tiles = {grid.tile_in_path(str(r.path)) for r in (layer.GetPrimAtPath("/World/tiles").nameChildren
                                                              if layer.GetPrimAtPath("/World/tiles") else [])}
    for sub in osm_layer.subLayerPaths:
        t = Path(sub).stem
        x0, y0, x1, y1 = grid.tile_bounds(*grid.parse_tile_name(t))
        near = shapely.geometry.box(x0, y0, x1, y1).buffer(TILE_REACH)
        if t in manual_tiles or not prepared.contains(near) and prepared.intersects(near):
            read.append(t)
        elif not prepared.intersects(near):
            lay = Sdf.Layer.FindOrOpen(str(Path(osm_layer.realPath).parent / sub))
            tp = lay.GetPrimAtPath(f"/World/tiles/{t}") if lay else None
            if tp and "water" in tp.nameChildren and len(tp.nameChildren["water"].nameChildren):
                read.append(t)  # it may own a huge water polygon (the river) that reaches into the area
            else:
                drop_tiles.append(f"/World/tiles/{t}")
    for i in range(0, len(read), 8):  # a few tiles at a time
        shapes = guide.read_scene(path, geometry_only=True, tiles=read[i:i + 8]).shapes
        n_shapes += len(shapes)
        for s in shapes:
            spec = _spec(layer, s.prim)
            manual = spec is not None and ("active" in spec.ListInfoKeys() or spec.specifier == Sdf.SpecifierDef)
            # manual decisions and hand-added prims (defined in this layer) are never removed by the polygon
            (kept if manual or _inside(s, region, prepared, grown) else outside).append(s.prim)
    out_n = _deactivate_coarsest(poly, kept, outside, drop_tiles)
    poly.Save()
    write_boundary(layer, ring)
    usdio.set_layer_meta(layer, {"keep_polygon": text})
    layer.Save()
    return [f"{path}: kept {len(kept)} of {n_shapes} features read in {len(read)} tiles ({len(drop_tiles)} tiles dropped unread), {out_n} deactivation opinions (replaced {cleared} earlier polygon deactivations)"]


def _deactivate_coarsest(layer: Sdf.Layer, kept: list[str], outside: list[str], drop_tiles: list[str] = ()) -> int:
    """Deactivate each outside feature at the coarsest prim holding no kept feature: its whole tile
    (/World/tiles/<tile>), else its layer scope (/World/tiles/<tile>/<layer>), else the feature itself.
    Returns the number of opinions authored."""
    def key(p: str, n: int) -> str:  # the ancestor with n path elements (3: tile, 4: scope), else p itself
        return "/".join(p.split("/")[:n + 1]) if grid.tile_in_path(p) and p.count("/") > n else p

    keep_tiles = {key(p, 3) for p in kept}
    keep_scopes = {key(p, 4) for p in kept}
    todo = set(drop_tiles)
    for p in outside:
        t, sc = key(p, 3), key(p, 4)
        todo.add(t if t not in keep_tiles else sc if sc not in keep_scopes else p)
    with Sdf.ChangeBlock():
        for p in todo:
            _set_active(layer, Sdf.Path(p), False, POLYGON)
    return len(todo)


def _polygon_layer(sel: Sdf.Layer) -> Sdf.Layer:
    """The generated layer holding the `--keep-polygon` deactivations (binary: 90k overs stay small),
    created and sublayered by the selection layer (weaker than it, so hand edits win) if missing."""
    path = Path(sel.realPath).parent / POLYGON_LAYER
    lay = Sdf.Layer.FindOrOpen(str(path)) or Sdf.Layer.CreateNew(str(path))
    ref = f"./{POLYGON_LAYER}"
    if ref not in sel.subLayerPaths:
        sel.subLayerPaths.insert(0, ref)
    lay.comment = "Generated by `scad-city select --keep-polygon`: do not edit (hand edits go in scene.usda, which wins)."
    return lay


def _selection_layers(sel: Sdf.Layer) -> list[Sdf.Layer]:
    """The selection layer and its generated polygon layer (if any)."""
    base = Path(sel.realPath).parent
    return [sel] + [l for l in [Sdf.Layer.FindOrOpen(str(base / p)) for p in sel.subLayerPaths
                                if Path(p).name == POLYGON_LAYER] if l]


def write_boundary(layer: Sdf.Layer, ring):
    """/World/boundary: the polygon the diorama slab follows and aggregates are clipped to."""
    old = layer.GetPrimAtPath(BOUNDARY)
    if old:
        del old.nameParent.nameChildren[old.name]
    b = usdio.sdf_prim(layer, BOUNDARY, "Xform")
    A = Sdf.ValueTypeNames
    usdio.sdf_attr(b, "city:asset", A.Token, "boundary", custom=True)
    usdio.sdf_attr(b, "city:outline", A.Point3fArray, guide._points(ring), custom=True)
    band = Polygon(ring).exterior.buffer(1.5, join_style=2)  # an outline, so the map stays visible
    pts, tris = guide.triangulate([list(band.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in band.interiors])
    guide.define_guide_mesh(layer, f"{BOUNDARY}/guide", pts, tris, 0.3, "#ff3b30", purpose="guide")


def resolve(stage: Usd.Stage, ref: str) -> Sdf.Path:
    """A prim path, a prim name (`way_123`) or an OSM id (`way/123`) -> prim path."""
    if ref.startswith("/"):
        if not stage.GetPrimAtPath(ref):
            raise ValueError(f"no prim {ref}")
        return Sdf.Path(ref)
    hits = []
    for prim in Usd.PrimRange.Stage(stage, Usd.PrimIsDefined):  # includes inactive prims
        if prim.GetName() == ref:
            hits.append(prim)
        elif prim.GetAttribute("city:osmId") and prim.GetAttribute("city:osmId").Get() == ref:
            hits.append(prim)
    if not hits:
        raise ValueError(f"no prim named or identified {ref!r}")
    if len(hits) > 1:
        raise ValueError(f"{ref!r} is ambiguous: " + ", ".join(str(h.GetPath()) for h in hits))
    return hits[0].GetPath()


def set_param(stage: Usd.Stage, ref: str, assignment: str) -> str:
    path = resolve(stage, ref)
    prim = stage.GetPrimAtPath(path)
    name, _, raw = assignment.partition("=")
    name, note = name.strip(), ""
    asset = prim.GetAttribute("city:asset").Get()
    A = Sdf.ValueTypeNames
    if name == "variant":
        typ = str
        names = registry.get(asset).get_variant_names()
        if raw.strip() not in names:
            raise ValueError(f"unknown variant {raw!r} for {asset}: {', '.join(names)}")
    else:
        params = {p.name: p for p in registry.get(asset).params}
        existing = prim.GetAttribute(f"city:{name}")
        if name in params:
            typ = params[name].type
        elif existing and existing.IsValid():
            typ = type(existing.Get())
        else:  # not declared (yet): store it anyway, typed from the text, and say so
            typ = next(t for t in (int, float, str) if _parses(t, raw))
            note = f" (warning: {asset} declares no param {name!r}, known: {', '.join(params) or 'none'})"
        if typ is bool:
            raw = raw.strip().lower() in ("1", "true", "yes")
    value = typ(raw.strip()) if typ is not bool else raw
    stage.OverridePrim(path)
    attr = stage.GetPrimAtPath(path).CreateAttribute(f"city:{name}", {float: A.Double, int: A.Int, bool: A.Bool,
                                                                       str: A.String}[typ], custom=True)
    attr.Set(value)
    return f"{path}: city:{name} = {value!r}{note}"


def _spans_of_pole(stage: Usd.Stage, pole: Sdf.Path) -> list[Sdf.Path]:
    """Power-line spans (`city:pole_a/pole_b` = the pole prim name) that attach to `pole`."""
    prim = stage.GetPrimAtPath(pole)
    a = prim.GetAttribute("city:asset") if prim else None
    if not a or a.Get() != "utility_pole":
        return []
    out = []
    for q in Usd.PrimRange.Stage(stage, Usd.PrimIsDefined):
        for attr in ("city:pole_a", "city:pole_b"):
            at = q.GetAttribute(attr)
            if at and at.Get() == pole.name:
                out.append(q.GetPath())
                break
    return out


def _parses(typ, text: str) -> bool:
    try:
        typ(text.strip())
        return True
    except ValueError:
        return False


def run(path: Path, polygon: str | None, deactivate, activate, sets) -> list[str]:
    """Apply `select` options to the layer at `path`; returns report lines."""
    _ensure(path)
    lines = []
    if polygon:
        layer = Sdf.Layer.FindOrOpen(str(path))
        lines += keep_polygon(layer, polygon)
        layer.Save()
        if not (deactivate or activate or sets):
            return lines
    stage = _stage(path)
    layer = stage.GetRootLayer()
    for ref in deactivate:
        p = resolve(stage, ref)
        _set_active(stage, p, False, MANUAL)
        lines.append(f"{p}: deactivated")
        for q in _spans_of_pole(stage, p):  # wires of a removed pole would end in mid-air
            _set_active(stage, q, False, MANUAL)
            lines.append(f"{q}: deactivated (span of {p.name})")
    for ref in activate:
        p = resolve(stage, ref)
        by_polygon = _owner(layer.GetPrimAtPath(p)) == POLYGON
        _set_active(stage, p, None, None)
        if by_polygon or not stage.GetPrimAtPath(p).IsActive():
            # an explicit "on" the polygon will not override (or: osm.usda itself says inactive)
            _set_active(stage, p, True, MANUAL)
        lines.append(f"{p}: activated")
    for ref, assignment in sets:
        lines.append(set_param(stage, ref, assignment))
    layer.Save()
    return lines or ["nothing to do"]


# ---- review image of the selection --------------------------------------------------------
def _faded(color) -> tuple[float, float, float]:
    """Desaturated, lightened displayColor for deactivated guides."""
    lum = 0.3 * color[0] + 0.59 * color[1] + 0.11 * color[2]
    g = [0.25 * c + 0.75 * lum for c in color]
    return tuple(0.35 * v + 0.65 * 0.86 for v in g)


def write_view(out: Path, selection: Path, margin: float = 1.25):
    """A stage over the selection layer for `render --guides`: active guides in full color, deactivated
    ones re-activated but faded/greyed, a top camera framed on /World/boundary with a margin."""
    from . import usdio as u

    # No composed Usd.Stage of the 160k-prim scene: the deactivations live in the selection layer
    # (Sdf specs) and the colors in the OSM layer.
    sel = Sdf.Layer.FindOrOpen(str(selection))
    base, meta = _osm_layer(sel)
    osm_tiles = OsmTiles(base)
    def features(path: Sdf.Path):
        """The feature prims (with a city:asset) at or under a deactivated tile / layer scope / feature."""
        if path.pathElementCount >= 5 or not grid.tile_in_path(str(path)):
            if osm_tiles.attr(path, "city:asset") or sel.GetAttributeAtPath(path.AppendProperty("city:asset")):
                yield path
            return
        lay = osm_tiles.layer_of(path)
        root = lay.GetPrimAtPath(path) if lay else None
        for q in ([root, *_iter_specs(root)] if root else []):
            if "city:asset" in q.properties:
                yield q.path

    coarse, off = [], []  # coarse: tile / scope prims to switch back on for the view
    for r in (r for lay in _selection_layers(sel) for r in lay.rootPrims):
        for s in [r, *_iter_specs(r)]:
            if "active" in s.ListInfoKeys() and s.active is False:
                if grid.tile_in_path(str(s.path)) and s.path.pathElementCount < 5:
                    coarse.append(s.path)
                off += features(s.path)
    stage = u.new_stage(out)
    stage.SetEditTarget(stage.GetRootLayer())
    ring = None
    outline = sel.GetAttributeAtPath(Sdf.Path(BOUNDARY).AppendProperty("city:outline"))
    if outline and outline.default:
        ring = [(float(q[0]), float(q[1])) for q in outline.default]
    if ring is None:
        from .geo import Projection

        pr = Projection(*meta["origin"])
        (x0, y0), (x1, y1) = pr.to_local(*meta["bbox"][:2]), pr.to_local(*meta["bbox"][2:])
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    import math

    poly = Polygon(ring)
    mrr = list(poly.minimum_rotated_rectangle.exterior.coords)
    e = sorted([(math.dist(mrr[i], mrr[i + 1]), mrr[i], mrr[i + 1]) for i in range(2)], reverse=True)
    ang = math.degrees(math.atan2(e[0][2][1] - e[0][1][1], e[0][2][0] - e[0][1][0])) % 180
    c = poly.minimum_rotated_rectangle.centroid
    a, bb = e[0][0] / 2 * margin, e[1][0] / 2 * margin
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    UsdGeom.Scope.Define(stage, "/World/cameras")
    az = ang - 180 if ang > 90 else ang  # long axis along the image width
    u.add_camera(stage, "/World/cameras/top", (c.x, c.y), u._fit_radius(a, bb, 70), elevation=89.9, azimuth=az, focal=70)
    u.add_lights(stage)
    u.add_backdrop(stage, (c.x, c.y), max(a, bb), -8.02)
    u.set_layer_meta(stage, {"kind": "selection-view", "selection": str(selection)})
    stage.GetRootLayer().Save()
    del stage, world  # the overs below go straight into the layer: with a live stage each change recomposes it
    layer = Sdf.Layer.FindOrOpen(str(out))
    layer.subLayerPaths.append(u.rel(out, selection))  # last: composing the selection is the expensive part
    A = Sdf.ValueTypeNames
    with Sdf.ChangeBlock():
        for path in coarse:
            Sdf.CreatePrimInLayer(layer, path).active = True
        for path in dict.fromkeys(off):  # (a prim can be deactivated in both selection layers)
            Sdf.CreatePrimInLayer(layer, path).active = True
            attr = osm_tiles.attr(path.AppendChild("guide"), "primvars:displayColor")
            gpath = path.AppendChild("guide")
            if not attr:  # a point: the prim is its own guide
                attr, gpath = osm_tiles.attr(path, "primvars:displayColor"), path
            if attr and attr.default:
                g = Sdf.CreatePrimInLayer(layer, gpath)
                a = Sdf.AttributeSpec(g, "primvars:displayColor", A.Color3fArray)
                a.default = Vt.Vec3fArray([Gf.Vec3f(*_faded(tuple(attr.default[0])))])
    layer.Save()
