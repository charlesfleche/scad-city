"""The selection layer `scenes/<area>/scene.usda` and `scad-city select`.

The selection layer sublayers `./osm.usda` and only holds *opinions about it*:

    over "World" { over "residential" { over "way_123" (active = false) {} } }          deselected
    over "rel_5182708" { custom int city:levels = 8 }                                       override
    def Xform "boundary" { city:asset = "boundary", city:outline, mesh `guide` (guide) }  slab/clip

Everything `select` authors goes through the layer's own specs, so opinions it does not own
(hand-written overrides, hand-added prims, comments-free formatting aside) are preserved.
Deactivations authored by `--keep-polygon` carry `customData = {selectedBy = "keep-polygon"}`;
running it again with another polygon replaces exactly those. `--deactivate` / `--activate`
are manual decisions (`selectedBy = "manual"`) that the polygon never overrides.
"""

from __future__ import annotations

from pathlib import Path

from pxr import Gf, Sdf, Usd, UsdGeom, Vt
from shapely.geometry import LineString, Point, Polygon

from . import guide, registry, usdio
from .geo import Projection

POLYGON, MANUAL = "keep-polygon", "manual"
BOUNDARY = "/World/boundary"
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


def _stage(path: Path) -> Usd.Stage:
    """Open the selection layer for editing (created, sublayering ./osm.usda, if missing)."""
    if not path.exists():
        from .fetchbuild import existing_osm_layer

        osm = existing_osm_layer(path.parent)
        if osm is None:
            raise ValueError(f"{path.parent}/osm.usda not found: run `scad-city fetch --area {path.parent.name} ...` first")
        stage = Usd.Stage.CreateNew(str(path))
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(stage, 1.0)
        layer = stage.GetRootLayer()
        layer.subLayerPaths.append(f"./{osm.name}")
        layer.defaultPrim = "World"
        layer.comment = "Selection layer: opinions about osm.usda (active=false, city:<param> overrides, hand-added prims)."
        stage.GetRootLayer().Save()
    stage = Usd.Stage.Open(str(path))
    stage.SetEditTarget(stage.GetRootLayer())
    return stage


def _spec(layer: Sdf.Layer, path) -> Sdf.PrimSpec | None:
    return layer.GetPrimAtPath(Sdf.Path(str(path)))


def _is_empty_over(spec: Sdf.PrimSpec) -> bool:
    return (spec.specifier == Sdf.SpecifierOver and not spec.nameChildren and not spec.properties
            and not spec.hasReferences and not spec.variantSelections and not spec.customData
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


def _set_active(stage: Usd.Stage, path: Sdf.Path, active: bool | None, owner: str | None):
    """Author (active=False/True) or clear (None) the opinion on `path` in the root layer."""
    layer = stage.GetRootLayer()
    if active is None:
        spec = layer.GetPrimAtPath(path)
        if spec:
            spec.ClearInfo("active")
            spec.ClearInfo("customData")
            _prune(layer, path)
        return
    prim = stage.OverridePrim(path)
    prim.SetActive(active)
    spec = layer.GetPrimAtPath(path)
    spec.customData = {"selectedBy": owner}


def _iter_specs(spec: Sdf.PrimSpec):
    for child in spec.nameChildren:
        yield child
        yield from _iter_specs(child)


def clear_polygon_deactivations(stage: Usd.Stage) -> int:
    """Remove every opinion previously authored by `--keep-polygon` (not manual ones)."""
    layer = stage.GetRootLayer()
    paths = [s.path for r in layer.rootPrims for s in [r, *_iter_specs(r)] if _owner(s) == POLYGON]
    for p in paths:
        _set_active(stage, p, None, None)
    return len(paths)


def _inside(shape, region: Polygon) -> bool:
    """Keep rule of `--keep-polygon`, per asset kind: footprints must be fully inside (0.3 m
    tolerance), points are tested by position, aggregates (lines, landuse/water) by intersection."""
    t = registry.all_types()[shape.asset]
    if shape.kind == "point":
        return region.contains(Point(*shape.rings[0][0]))
    if shape.kind == "polygon":
        poly = Polygon(shape.rings[0], shape.rings[1:])
        poly = poly if poly.is_valid else poly.buffer(0)
        return region.buffer(FOOTPRINT_TOLERANCE).contains(poly) if t.kind == "footprint" else region.intersects(poly)
    return region.intersects(LineString(shape.rings[0]))


def keep_polygon(stage: Usd.Stage, text: str) -> list[str]:
    path = stage.GetRootLayer().realPath
    meta = guide.osm_meta(stage)
    proj = Projection(*meta["origin"])
    ring = parse_polygon(text, proj)
    region = Polygon(ring)
    if not region.is_valid:
        raise ValueError("the polygon is self-intersecting")
    cleared = clear_polygon_deactivations(stage)
    # re-read after clearing so every prim not manually deactivated is considered
    shapes = guide.read_scene(path).shapes
    layer = stage.GetRootLayer()
    out_n = 0
    for s in shapes:
        if _inside(s, region):
            continue
        spec = _spec(layer, s.prim)
        if spec is not None and "active" in spec.ListInfoKeys():
            continue  # manual decision: keep it
        _set_active(stage, Sdf.Path(s.prim), False, POLYGON)
        out_n += 1
    write_boundary(stage, ring)
    usdio.set_layer_meta(layer, {"keep_polygon": text})
    layer.Save()
    return [f"{path}: kept {len(shapes) - out_n}, deactivated {out_n} (replaced {cleared} earlier polygon deactivations)"]


def write_boundary(stage: Usd.Stage, ring):
    """/World/boundary: the polygon the diorama slab follows and aggregates are clipped to."""
    layer = stage.GetRootLayer()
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


def _parses(typ, text: str) -> bool:
    try:
        typ(text.strip())
        return True
    except ValueError:
        return False


def run(path: Path, polygon: str | None, deactivate, activate, sets) -> list[str]:
    """Apply `select` options to the layer at `path`; returns report lines."""
    stage = _stage(path)
    lines = []
    layer = stage.GetRootLayer()
    if polygon:
        lines += keep_polygon(stage, polygon)
    for ref in deactivate:
        p = resolve(stage, ref)
        _set_active(stage, p, False, MANUAL)
        lines.append(f"{p}: deactivated")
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
