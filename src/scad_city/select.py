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
            raise ValueError(f"{path.parent}/osm.usda not found: run `scad-city import --area {path.parent.name} --bbox ...` first")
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
    line = LineString(shape.rings[0])
    if shape.asset == "power_line":  # a span is kept only when both of its poles are
        return region.contains(line)
    return region.intersects(line)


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
        if spec is not None and spec.specifier == Sdf.SpecifierDef:
            continue  # hand-added prim (defined in this layer): the polygon never removes it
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
    stage = _stage(path)
    lines = []
    layer = stage.GetRootLayer()
    if polygon:
        lines += keep_polygon(stage, polygon)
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

    sel = Usd.Stage.Open(str(selection))
    meta = guide.osm_meta(sel)
    off = [p for p in Usd.PrimRange.Stage(sel, Usd.PrimIsDefined) if not p.IsActive() and p.GetAttribute("city:asset")]
    base = Usd.Stage.Open([l.realPath for l in sel.GetLayerStack() if "origin" in (l.customLayerData.get(u.META_KEY) or {})][0])
    colors = {}
    for p in off:
        g = base.GetPrimAtPath(p.GetPath().AppendChild("guide"))
        attr = g.GetAttribute("primvars:displayColor") if g else None
        if attr and attr.Get():
            colors[p.GetPath()] = _faded(tuple(attr.Get()[0]))
    stage = u.new_stage(out)
    stage.GetRootLayer().subLayerPaths.append(u.rel(out, selection))
    stage.SetEditTarget(stage.GetRootLayer())
    for p in off:
        stage.OverridePrim(p.GetPath()).SetActive(True)
    for path, c in colors.items():
        g = stage.GetPrimAtPath(path.AppendChild("guide"))
        if g:
            UsdGeom.PrimvarsAPI(g).GetPrimvar("displayColor").Set(Vt.Vec3fArray([Gf.Vec3f(*c)]))
    ring = None
    b = sel.GetPrimAtPath(BOUNDARY)
    if b and b.GetAttribute("city:outline").Get():
        ring = [(float(q[0]), float(q[1])) for q in b.GetAttribute("city:outline").Get()]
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
