"""Reading and writing USD layers (pxr API only). Z-up, meters.

Layout (see docs/DESIGN.md): asset interface layer with a `variant` variant set whose
variants payload a `.vN.usdc` geometry layer; one scene layer per tile referencing assets; a scene
root sublayering all tile layers.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, Vt

from .mesh import Mesh

META_KEY = "scad_city"


def new_stage(path: str | Path, default_prim: str | None = None) -> Usd.Stage:
    """Create a Z-up, meters stage (usda or usdc by extension)."""
    path = str(path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(path) if not os.path.exists(path) else _recreate(path)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    return stage


def _recreate(path: str) -> Usd.Stage:
    os.remove(path)
    return Usd.Stage.CreateNew(path)


def set_layer_meta(stage_or_layer, meta: dict):
    """Store generation metadata (command, params, seed...) as layer customLayerData."""
    layer = stage_or_layer.GetRootLayer() if hasattr(stage_or_layer, "GetRootLayer") else stage_or_layer
    data = dict(layer.customLayerData)
    data[META_KEY] = _to_usd_dict(meta)
    layer.customLayerData = data


def get_layer_meta(path: str | Path) -> dict:
    layer = Sdf.Layer.FindOrOpen(str(path))
    if layer is None:
        raise FileNotFoundError(path)
    return _from_usd(layer.customLayerData.get(META_KEY, {}))


def _to_usd_dict(obj):
    """USD dictionaries accept str/int/float/bool/lists/dicts; JSON round trip normalizes."""
    obj = json.loads(json.dumps(obj, default=str))

    def conv(o):
        if isinstance(o, dict):
            return {str(k): conv(v) for k, v in o.items()}
        if isinstance(o, list):
            # lists in dictionaries are not reliably written by the usda writer: use JSON text
            return json.dumps(o)
        return o

    return conv(obj)


def _from_usd(o):
    if isinstance(o, dict):
        return {k: _from_usd(v) for k, v in o.items()}
    if isinstance(o, str) and o[:1] in "[{":
        try:
            return json.loads(o)
        except ValueError:
            return o
    if hasattr(o, "__iter__") and not isinstance(o, str):
        return [_from_usd(x) for x in o]
    return o


# ---- Sdf-level authoring helpers (keep `over` ancestors, fast for 20k prims) ------------------
def sdf_prim(layer: Sdf.Layer, path: str, type_name: str | None = None) -> Sdf.PrimSpec:
    """The prim spec at `path`; ancestors are created as `over`. With `type_name` the prim itself
    becomes a `def` of that type ("" = typeless def)."""
    spec = Sdf.CreatePrimInLayer(layer, path)
    if type_name is not None:
        spec.specifier = Sdf.SpecifierDef
        spec.typeName = type_name
    return spec


def sdf_attr(prim: Sdf.PrimSpec, name: str, type_name, value, custom=False, uniform=False,
             **info) -> Sdf.AttributeSpec:
    """Author attribute `name` (Sdf.ValueTypeNames.X) with a default value and optional metadata."""
    a = Sdf.AttributeSpec(prim, name, type_name,
                          Sdf.VariabilityUniform if uniform else Sdf.VariabilityVarying, custom)
    a.default = value
    for k, v in info.items():
        a.SetInfo(k, v)
    return a


def sdf_xform_ops(prim: Sdf.PrimSpec, translate=None, angle=0.0, scale=1.0):
    """translate / rotateZ (deg) / uniform scale, in that order (only the non-identity ones)."""
    ops = []
    if translate is not None and any(translate):
        sdf_attr(prim, "xformOp:translate", Sdf.ValueTypeNames.Double3, Gf.Vec3d(*map(float, translate)))
        ops.append("xformOp:translate")
    if angle:
        sdf_attr(prim, "xformOp:rotateZ", Sdf.ValueTypeNames.Double, float(angle))
        ops.append("xformOp:rotateZ")
    if scale and abs(scale - 1.0) > 1e-6:
        sdf_attr(prim, "xformOp:scale", Sdf.ValueTypeNames.Float3, Gf.Vec3f(scale, scale, scale))
        ops.append("xformOp:scale")
    if ops:
        sdf_attr(prim, "xformOpOrder", Sdf.ValueTypeNames.TokenArray, Vt.TokenArray(ops), uniform=True)


def define_mesh(stage: Usd.Stage, path: str, mesh: Mesh) -> UsdGeom.Mesh:
    """Author a triangle mesh with vertex normals and vertex displayColor."""
    m = UsdGeom.Mesh.Define(stage, path)
    n = mesh.triangle_count
    m.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(mesh.points.astype(np.float32)))
    m.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(np.full(n, 3, dtype=np.int32)))
    m.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(mesh.triangles.reshape(-1).astype(np.int32)))
    m.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(mesh.normals.astype(np.float32)))
    m.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    m.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    m.CreateDoubleSidedAttr(False)
    pv = UsdGeom.PrimvarsAPI(m).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray,
                                              UsdGeom.Tokens.vertex)
    # palette colors are sRGB; Storm treats displayColor as linear and encodes on output
    pv.Set(Vt.Vec3fArray.FromNumpy((mesh.colors ** 2.2).astype(np.float32)))
    if len(mesh.points):
        lo, hi = mesh.points.min(0), mesh.points.max(0)
        m.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, lo)), Gf.Vec3f(*map(float, hi))]))
    return m


LIT_EMISSIVE = (1.0, 0.75, 0.35)


def define_lit_windows(stage: Usd.Stage, mesh: Mesh):
    """`/geo/lit_windows`: emissive panes (their vertex color, warm for windows and lamps, red for a sign, purple for the
    Mont-Royal cross...), invisible by default (scene.usda looks as without them); the sun animation (sun.py)
    switches `visibility` on at dusk and dawn."""
    import dataclasses

    lit = dataclasses.replace(mesh, colors=np.power(mesh.colors, 1 / 2.2))  # define_mesh stores color ** 2.2: emissive reads it back as is
    m = define_mesh(stage, "/geo/lit_windows", lit)
    m.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
    mat = UsdShade.Material.Define(stage, "/geo/lit_window_mat")
    sh = UsdShade.Shader.Define(stage, "/geo/lit_window_mat/surface")
    sh.CreateIdAttr("UsdPreviewSurface")
    rd = UsdShade.Shader.Define(stage, "/geo/lit_window_mat/color")  # the displayColor primvar drives the emission
    rd.CreateIdAttr("UsdPrimvarReader_float3")
    rd.CreateInput("varname", Sdf.ValueTypeNames.String).Set("displayColor")
    rd.CreateInput("fallback", Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*LIT_EMISSIVE))
    rd_out = rd.CreateOutput("result", Sdf.ValueTypeNames.Float3)
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(rd_out)
    sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(rd_out)
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1.0)
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)


def write_geometry_layer(path: str | Path, mesh: Mesh):
    """`<key>.vN.usdc`: a default prim `geo` holding one merged mesh."""
    stage = new_stage(path)
    geo = UsdGeom.Xform.Define(stage, "/geo")
    stage.SetDefaultPrim(geo.GetPrim())
    define_mesh(stage, "/geo/mesh", mesh)
    if mesh.lit is not None and mesh.lit.triangle_count:
        define_lit_windows(stage, mesh.lit)
    stage.GetRootLayer().Save()


def write_asset(usda_path: str | Path, key: str, meshes: list[Mesh], meta: dict,
                variant_meta: list[dict] | None = None, names: list[str] | None = None):
    """Write `<key>.usda` (variant interface) and `<key>.v<i>.usdc` for each mesh. The USD
    variants are called `names[i]` (human-readable; default `v<i>`), the files keep the index."""
    usda_path = Path(usda_path)
    stem = usda_path.with_suffix("")
    stage = new_stage(usda_path)
    root = UsdGeom.Xform.Define(stage, f"/{key}")
    stage.SetDefaultPrim(root.GetPrim())
    Usd.ModelAPI(root).SetKind("component")
    names = names or [f"v{i}" for i in range(len(meshes))]
    vset = root.GetPrim().GetVariantSets().AddVariantSet("variant")
    for i, (name, mesh) in enumerate(zip(names, meshes)):
        usdc = f"{stem.name}.v{i}.usdc"
        write_geometry_layer(usda_path.parent / usdc, mesh)
        vset.AddVariant(name)
        vset.SetVariantSelection(name)
        with vset.GetVariantEditContext():
            geo = UsdGeom.Xform.Define(stage, f"/{key}/geo")
            geo.GetPrim().GetPayloads().AddPayload(f"./{usdc}")
            if variant_meta:
                geo.GetPrim().SetCustomDataByKey(META_KEY, _to_usd_dict({"index": i, "name": name, **variant_meta[i]}))
    vset.SetVariantSelection(names[0])
    root.GetPrim().SetCustomDataByKey(META_KEY, _to_usd_dict(meta))
    set_layer_meta(stage, meta)
    stage.GetRootLayer().Save()


def rel(from_file: str | Path, target: str | Path) -> str:
    """Asset path of `target` relative to the layer `from_file`."""
    r = os.path.relpath(target, Path(from_file).resolve().parent)
    return r if r.startswith(".") else "./" + r


def point_id(shape_id: str) -> int:
    """Stable integer `ids` entry of a point: the OSM node id (`node/123` -> 123), else 2^50 + a hash of the
    generated id (`gen/...`, `way/5#1`...), which cannot collide with OSM node ids (< 2^40)."""
    import re

    m = re.fullmatch(r"node/(\d+)", shape_id)
    if m:
        return int(m[1])
    from .util import short_hash

    return (1 << 50) + int(short_hash(shape_id, 12), 16)


def _has_lit(asset: str, variant_index: int) -> bool:
    """Does variant geometry layer `<asset stem>.v<i>.usdc` hold night-lit meshes (`/geo/lit_windows`)?"""
    lay = Sdf.Layer.FindOrOpen(str(Path(asset).with_suffix("")) + f".v{variant_index}.usdc")
    return bool(lay and lay.GetPrimAtPath("/geo/lit_windows"))


def _author_instancer(lay: Sdf.Layer, path: Sdf.Path, tile_path: str, inst: dict):
    """One PointInstancer (`/World/tiles/<tile>/<layer>/<type>_instancer`) holding every point of a type in a tile:
    `prototypes/<variant>` reference the library asset (payload inside), `protoIndices` pick the variant, `ids` are
    stable integers (`point_id`), so `invisibleIds` / `inactiveIds` in the selection layer address single points."""
    A = Sdf.ValueTypeNames
    spec = sdf_prim(lay, str(path), "PointInstancer")
    protos = Sdf.Path(f"{path}/prototypes")
    sdf_prim(lay, str(protos), "Scope")
    targets = []
    for name, vi in zip(inst["variants"], inst["variant_indices"]):
        pp = sdf_prim(lay, f"{protos}/{name}", "Xform")
        pp.referenceList.Add(Sdf.Reference(rel(Path(lay.realPath), inst["asset"])))
        pp.variantSelections["variant"] = name
        if not _has_lit(inst["asset"], vi):  # a lit prototype must stay editable: sun.py animates its lit mesh
            pp.SetInfo("instanceable", True)
        targets.append(pp.path)
    Sdf.RelationshipSpec(spec, "prototypes").targetPathList.explicitItems = targets
    n = len(inst["ids"])
    pos = np.asarray(inst["positions"], dtype=np.float32).reshape(n, 3)
    ang = np.radians(np.asarray(inst["angles"], dtype=np.float64)) / 2
    sc = np.asarray(inst["scales"], dtype=np.float32)
    sdf_attr(spec, "positions", A.Point3fArray, Vt.Vec3fArray.FromNumpy(pos))
    sdf_attr(spec, "orientations", A.QuathArray,
             Vt.QuathArray([Gf.Quath(float(np.cos(a)), 0.0, 0.0, float(np.sin(a))) for a in ang]))
    if np.any(np.abs(sc - 1.0) > 1e-6):
        sdf_attr(spec, "scales", A.Float3Array, Vt.Vec3fArray.FromNumpy(np.repeat(sc[:, None], 3, axis=1)))
    sdf_attr(spec, "protoIndices", A.IntArray, Vt.IntArray(inst["proto"]))
    sdf_attr(spec, "ids", A.Int64Array, Vt.Int64Array(inst["ids"]))
    sdf_attr(spec, "city:osmIds", A.StringArray, Vt.StringArray(inst["osm_ids"]), custom=True)
    sdf_attr(spec, "city:asset", A.Token, inst["type"], custom=True)


def write_tile_layer(path: str | Path, tile: str, items: list[dict], proxy: dict | None, meta: dict,
                     instancers: list[dict] | None = None) -> int:
    """Generated layer of one tile: the tile prim, its layer prims and a `render` prim per item on the SAME paths
    as the OSM prims (`/World/tiles/<tile>/<layer>/<name>/render`), plus the tile `proxy`.

    item = {layer, path, asset, variant (name), position (tile-local), angle, scale, instanceable, meta}
    Every layer prim gets `purpose = render` (the `render` children inherit it, the OSM `guide` meshes keep
    theirs) and a `proxyPrim` relationship to `<tile>/proxy`: usdview shows the proxy and hides the render
    geometry by default (Display > Show Render), and `UsdGeomImageable.ComputeProxyPrim` finds the proxy.
    Returns the proxy triangle count."""
    from . import grid, proxy as proxymod, tiles

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    lay = Sdf.Layer.CreateNew(str(path))
    lay.defaultPrim = "World"
    lay.pseudoRoot.SetInfo("upAxis", "Z")
    lay.pseudoRoot.SetInfo("metersPerUnit", 1.0)
    tile_path = grid.tile_prim_path(tile)
    proxy_path = Sdf.Path(f"{tile_path}/proxy")
    tris = 0
    with Sdf.ChangeBlock():
        tiles.define_tile(lay, tile)
        instancers = instancers or []
        for name in dict.fromkeys(it["layer"] for it in [*items, *instancers]):
            spec = tiles.define_layer_prim(lay, tile, name)
            sdf_attr(spec, "purpose", Sdf.ValueTypeNames.Token, "render", uniform=True)
            rel_ = Sdf.RelationshipSpec(spec, "proxyPrim")
            rel_.targetPathList.explicitItems = [proxy_path]
        for it in items:
            prim = sdf_prim(lay, it["path"], "Xform")
            par = prim.nameParent  # an island scene has no OSM layer to define the prim a `render` hangs under: an `over` ancestor hides the subtree
            while par and par.specifier == Sdf.SpecifierOver:
                par.specifier, par.typeName = Sdf.SpecifierDef, "Xform"
                par = par.nameParent
            prim.referenceList.Add(Sdf.Reference(rel(path, it["asset"])))
            sdf_xform_ops(prim, it.get("position"), it.get("angle", 0.0), it.get("scale", 1.0))
            if it.get("variant"):
                prim.variantSelections["variant"] = it["variant"]
            if it.get("instanceable"):
                prim.SetInfo("instanceable", True)
            if it.get("meta"):
                prim.customData = {META_KEY: _to_usd_dict(it["meta"])}
        for inst in instancers:
            _author_instancer(lay, Sdf.Path(f"{tile_path}/{inst['layer']}/{inst['name']}"), tile_path, inst)
        if proxy is not None:
            tris = proxymod.write_proxy(lay, tile_path, proxy)
    set_layer_meta(lay, {**meta, "proxy_triangles": tris})
    lay.Save()
    return tris


def add_lights(stage: Usd.Stage, root="/World"):
    """Moodboard lighting (docs/MOODBOARD.md 4.10): warm key sun (#FFE2B0, 45-55 deg elevation, from the
    camera-side south-west so shadows fall to the north-east) + strong cool sky dome (#A8CCF5).
    Prim names are stable (/World/lights/sun, /World/lights/sky): the animated sun layer overrides them."""
    sun = UsdLux.DistantLight.Define(stage, f"{root}/lights/sun")
    sun.CreateIntensityAttr(3.2)
    sun.CreateColorAttr(Gf.Vec3f(1.0, 0.886, 0.69))
    sun.CreateAngleAttr(1.2)
    shadow = UsdLux.ShadowAPI.Apply(sun.GetPrim())
    shadow.CreateShadowEnableAttr(True)
    xf = UsdGeom.Xformable(sun)
    xf.AddRotateXYZOp().Set(Gf.Vec3f(50, 0, -30))  # lights along -Z of its frame
    dome = UsdLux.DomeLight.Define(stage, f"{root}/lights/sky")
    dome.CreateIntensityAttr(1.3)
    dome.CreateColorAttr(Gf.Vec3f(0.66, 0.80, 0.96))


def add_camera(stage: Usd.Stage, path: str, center, radius: float, elevation=50.0,
               azimuth=0.0, focal=70.0, aspect=16 / 9):
    """Look at `center` from `elevation` degrees above the horizon, azimuth degrees
    counter-clockwise from the south (0 = camera south of the target looking north)."""
    cam = UsdGeom.Camera.Define(stage, path)
    cam.CreateFocalLengthAttr(focal)
    cam.CreateHorizontalApertureAttr(36.0)
    cam.CreateVerticalApertureAttr(36.0 / aspect)
    fov_v = 2 * math.atan((36.0 / aspect) / (2 * focal))
    fov_h = 2 * math.atan(36.0 / (2 * focal))
    dist = radius / math.sin(min(fov_v, fov_h) / 2)
    cam.CreateClippingRangeAttr(Gf.Vec2f(max(1.0, dist - 2 * radius), dist + 12 * radius))
    el, az = math.radians(elevation), math.radians(azimuth)
    # camera looks down its -Z; rotate X by (90 - el) to tilt down, then Z by azimuth
    pos = Gf.Vec3d(center[0] + dist * math.cos(el) * math.sin(az),
                   center[1] - dist * math.cos(el) * math.cos(az), (center[2] if len(center) > 2 else 0.0) + dist * math.sin(el))
    xf = UsdGeom.Xformable(cam)
    xf.AddTranslateOp().Set(pos)
    xf.AddRotateZOp().Set(az * 180 / math.pi)
    xf.AddRotateXOp().Set(90 - elevation)
    return cam


def add_camera_spec(stage: Usd.Stage, path: str, spec: dict, aspect=16 / 9):
    """A camera from `cameras.plan_cameras`: eye, target (local meters), focal length, clipping range."""
    cam = UsdGeom.Camera.Define(stage, path)
    cam.CreateFocalLengthAttr(spec["focal"])
    cam.CreateHorizontalApertureAttr(36.0)
    cam.CreateVerticalApertureAttr(36.0 / aspect)
    cam.CreateClippingRangeAttr(Gf.Vec2f(spec["near"], spec["far"]))
    ex, ey, ez = spec["eye"]
    dx, dy, dz = (spec["target"][i] - spec["eye"][i] for i in range(3))
    az = math.degrees(math.atan2(-dx, dy))  # camera at target + (sin az, -cos az) * d
    down = math.degrees(math.atan2(-dz, math.hypot(dx, dy)))  # degrees below the horizon
    xf = UsdGeom.Xformable(cam)
    xf.AddTranslateOp().Set(Gf.Vec3d(ex, ey, ez))
    xf.AddRotateZOp().Set(az)
    xf.AddRotateXOp().Set(90 - down)
    return cam


def add_backdrop(stage: Usd.Stage, center, radius: float, z: float, color="#bcd3e8"):
    """A big pastel 'table' under the diorama (Storm has no clear-color option, and this
    keeps the background from rendering transparent/black)."""
    from .palette import hex_color

    r = radius * 8
    cx, cy = center[0], center[1]
    pts = np.array([(cx - r, cy - r, z), (cx + r, cy - r, z), (cx + r, cy + r, z), (cx - r, cy + r, z)],
                   dtype=np.float32)
    mesh = Mesh(pts, np.array([(0, 1, 2), (0, 2, 3)], dtype=np.int32),
                np.tile([0, 0, 1], (4, 1)).astype(np.float32),
                np.tile(np.array(hex_color(color), dtype=np.float32), (4, 1)))
    UsdGeom.Xform.Define(stage, "/World/backdrop")
    define_mesh(stage, "/World/backdrop/mesh", mesh)
    # a sky wall around the table with the same flat +Z normals: low cameras see no white void at the horizon
    h = r * 1.5
    corners = [(cx - r, cy - r), (cx + r, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    wp, wt = [], []
    for i in range(4):
        (xa, ya), (xb, yb) = corners[i], corners[(i + 1) % 4]
        k = len(wp)
        wp += [(xa, ya, z), (xb, yb, z), (xb, yb, z + h), (xa, ya, z + h)]
        wt += [(k, k + 1, k + 2), (k, k + 2, k + 3), (k, k + 2, k + 1), (k, k + 3, k + 2)]
    wall = Mesh(np.array(wp, dtype=np.float32), np.array(wt, dtype=np.int32),
                np.tile([0, 0, 1], (len(wp), 1)).astype(np.float32),
                np.tile(np.array(hex_color(color), dtype=np.float32), (len(wp), 1)))
    define_mesh(stage, "/World/backdrop/wall", wall)


def _fit_radius(a: float, b: float, focal: float, aspect: float = 16 / 9) -> float:
    """Radius that makes add_camera frame an a x b rectangle (a along the image width)."""
    fov_v = 2 * math.atan((36.0 / aspect) / (2 * focal))
    fov_h = 2 * math.atan(36.0 / (2 * focal))
    return 1.06 * max(b, a * math.sin(fov_v / 2) / math.sin(fov_h / 2))


def add_cameras(stage: Usd.Stage, center, radius: float, focus=None, rect=None, street=None, cams=None, ground=None):
    """`iso`: 3/4 diorama view (50 deg down, long lens, from the south-west); `top`: map view.
    `cams` ({name: spec} from `cameras.plan_cameras`) replaces the framing of those and adds the beauty cameras."""
    UsdGeom.Scope.Define(stage, "/World/cameras")
    g = ground or (lambda x, y: 0.0)  # terrain height under a point (local meters)
    center = (center[0], center[1], g(center[0], center[1]))
    for name, spec in (cams or {}).items():
        add_camera_spec(stage, f"/World/cameras/{name}", spec)
    if cams and "iso" in cams:
        pass
    elif rect and rect[0] > 1.6 * rect[1]:
        # elongated area: turn the cameras so the long axis runs along the image width
        a, b, ang = rect
        az = ang - 180 if ang > 90 else ang
        add_camera(stage, "/World/cameras/iso", center, _fit_radius(a, b * 1.25, 85), elevation=48, azimuth=az, focal=85)
        add_camera(stage, "/World/cameras/top", center, _fit_radius(a, b, 70), elevation=89.9, azimuth=az, focal=70)
    else:
        add_camera(stage, "/World/cameras/iso", center, radius, elevation=48, azimuth=-12, focal=85)
        add_camera(stage, "/World/cameras/top", center, radius * 1.15, elevation=89.9, azimuth=0, aspect=16 / 9)
    if focus:  # `close`: ~100 m from the point of interest (churches/park), 35 deg down
        add_camera(stage, "/World/cameras/close", (focus[0], focus[1], g(focus[0], focus[1])), 26.0, elevation=36, azimuth=-15, focal=50)
    if street:  # `close_street`: eye level-ish view across a street with poles and wires: (x, y, azimuth)
        add_camera(stage, "/World/cameras/close_street", (street[0], street[1], g(street[0], street[1])), 14.0, elevation=13,
                   azimuth=street[2], focal=40)


def write_scene(path: str | Path, layer_paths: list[str], selection: str | Path, center, radius: float,
                meta: dict, focus=None, rect=None, street=None, cams=None, ground=None, placements=None):
    """Scene root: sublayers (generated layers, then the selection layer, which in turn sublayers
    osm.usda), cameras, lights. Only this root layer is strongest, so cameras etc. live here."""
    stage = new_stage(path)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    root = stage.GetRootLayer()
    # one assignment: appending one by one recomposes the stage (and opens every layer) each time, 600 times on an island
    root.subLayerPaths[:] = [rel(path, lp) for lp in [*([placements] if placements else []), *layer_paths,
                                                      *([selection] if selection else [])]]  # first = strongest
    add_cameras(stage, center, radius, focus, rect, street, cams, ground)
    add_lights(stage)
    add_backdrop(stage, center, radius, -8.0 - 0.02)
    set_layer_meta(stage, meta)
    root.Save()


def _mesh_triangles(prim: Usd.Prim) -> int:
    """Triangles of the render geometry (default or render purpose; not guide, not proxy) at/under `prim`."""
    total = 0
    for p in Usd.PrimRange(prim, Usd.TraverseInstanceProxies()):
        if p.IsA(UsdGeom.Mesh) and UsdGeom.Imageable(p).ComputePurpose() in (UsdGeom.Tokens.default_, UsdGeom.Tokens.render):
            fvc = UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get()
            total += int((np.asarray(fvc) - 2).sum())
    return total


def _render_triangles(prim: Usd.Prim) -> int:
    """Render triangles under `prim`; a PointInstancer counts prototype triangles x active instances."""
    total = 0
    it = iter(Usd.PrimRange(prim, Usd.TraverseInstanceProxies()))
    for p in it:
        if p.IsA(UsdGeom.PointInstancer):
            it.PruneChildren()
            pi = UsdGeom.PointInstancer(p)
            idx = pi.GetProtoIndicesAttr().Get()
            targets = pi.GetPrototypesRel().GetTargets()
            if idx is None or not len(targets):
                continue
            idx = np.asarray(idx)
            mask = pi.ComputeMaskAtTime(Usd.TimeCode.Default())
            if mask:
                idx = idx[np.asarray(mask, dtype=bool)]
            counts = np.bincount(idx, minlength=len(targets))
            for t, c in zip(targets, counts):
                pp = p.GetStage().GetPrimAtPath(t)
                total += int(c) * (_mesh_triangles(pp) if pp else 0)
        elif p.IsA(UsdGeom.Mesh):
            total += _mesh_triangles(p)
    return total


def triangle_counts(path: str | Path, stage: Usd.Stage | None = None) -> dict:
    """{layer: triangles} for a stage, summed over all tiles: only render/default-purpose meshes of active prims,
    instances counted (the OSM `guide` meshes and the tile `proxy` are not geometry of the scene)."""
    stage = stage or Usd.Stage.Open(str(path))
    counts: dict[str, int] = {}
    tiles_root = stage.GetPrimAtPath("/World/tiles")
    for tile in (tiles_root.GetChildren() if tiles_root else []):
        for layer_prim in tile.GetChildren():
            if layer_prim.GetName() == "proxy":
                continue
            counts[layer_prim.GetName()] = counts.get(layer_prim.GetName(), 0) + _render_triangles(layer_prim)
    return counts


def proxy_triangles(stage: Usd.Stage) -> int:
    """Triangles of all the tile proxies."""
    total = 0
    tiles_root = stage.GetPrimAtPath("/World/tiles")
    for tile in (tiles_root.GetChildren() if tiles_root else []):
        px = tile.GetChild("proxy")
        for p in (Usd.PrimRange(px) if px else []):
            if p.IsA(UsdGeom.Mesh):
                total += int((np.asarray(UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get()) - 2).sum())
    return total
