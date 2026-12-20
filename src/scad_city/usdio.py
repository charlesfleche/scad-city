"""Reading and writing USD layers (pxr API only). Z-up, meters.

Layout (see docs/DESIGN.md): asset interface layer with a `variant` variant set whose
variants payload a `.vN.usdc` geometry layer; scene layers referencing assets; a scene
root sublayering all layers.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, Vt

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


def write_geometry_layer(path: str | Path, mesh: Mesh):
    """`<key>.vN.usdc`: a default prim `geo` holding one merged mesh."""
    stage = new_stage(path)
    geo = UsdGeom.Xform.Define(stage, "/geo")
    stage.SetDefaultPrim(geo.GetPrim())
    define_mesh(stage, "/geo/mesh", mesh)
    stage.GetRootLayer().Save()


def write_asset(usda_path: str | Path, key: str, meshes: list[Mesh], meta: dict,
                variant_meta: list[dict] | None = None):
    """Write `<key>.usda` (variant interface) and `<key>.v<i>.usdc` for each mesh."""
    usda_path = Path(usda_path)
    stem = usda_path.with_suffix("")
    stage = new_stage(usda_path)
    root = UsdGeom.Xform.Define(stage, f"/{key}")
    stage.SetDefaultPrim(root.GetPrim())
    Usd.ModelAPI(root).SetKind("component")
    names = [f"v{i}" for i in range(len(meshes))]
    vset = root.GetPrim().GetVariantSets().AddVariantSet("variant")
    for i, (name, mesh) in enumerate(zip(names, meshes)):
        usdc = f"{stem.name}.{name}.usdc"
        write_geometry_layer(usda_path.parent / usdc, mesh)
        vset.AddVariant(name)
        vset.SetVariantSelection(name)
        with vset.GetVariantEditContext():
            geo = UsdGeom.Xform.Define(stage, f"/{key}/geo")
            geo.GetPrim().GetPayloads().AddPayload(f"./{usdc}")
            if variant_meta:
                geo.GetPrim().SetCustomDataByKey(META_KEY, _to_usd_dict(variant_meta[i]))
    vset.SetVariantSelection(names[0])
    root.GetPrim().SetCustomDataByKey(META_KEY, _to_usd_dict(meta))
    set_layer_meta(stage, meta)
    stage.GetRootLayer().Save()


def rel(from_file: str | Path, target: str | Path) -> str:
    """Asset path of `target` relative to the layer `from_file`."""
    r = os.path.relpath(target, Path(from_file).resolve().parent)
    return r if r.startswith(".") else "./" + r


def write_layer(path: str | Path, layer: str, items: list[dict], meta: dict):
    """Scene layer: /World/<layer>/<name> prims referencing assets.

    item = {name, asset, position, angle, variant, instanceable, type}
    """
    stage = new_stage(path)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    root = UsdGeom.Xform.Define(stage, f"/World/{layer}")
    for it in items:
        prim_path = f"/World/{layer}/{it['name']}"
        xf = UsdGeom.Xform.Define(stage, prim_path)
        prim = xf.GetPrim()
        prim.GetReferences().AddReference(rel(path, it["asset"]))
        x, y, z = it.get("position", (0, 0, 0))
        if x or y or z:
            xf.AddTranslateOp().Set(Gf.Vec3d(x, y, z))
        if it.get("angle"):
            xf.AddRotateZOp().Set(float(it["angle"]))
        sc = it.get("scale", 1.0)
        if sc and abs(sc - 1.0) > 1e-6:
            xf.AddScaleOp().Set(Gf.Vec3f(sc, sc, sc))
        if it.get("variant"):
            prim.GetVariantSets().GetVariantSet("variant").SetVariantSelection(it["variant"])
        if it.get("instanceable"):
            prim.SetInstanceable(True)
        if it.get("meta"):
            prim.SetCustomDataByKey(META_KEY, _to_usd_dict(it["meta"]))
    del root
    set_layer_meta(stage, meta)
    stage.GetRootLayer().Save()


def add_lights(stage: Usd.Stage, root="/World"):
    """Warm sun from the south-west (camera side, shadows fall to the north-east) + cool sky dome."""
    sun = UsdLux.DistantLight.Define(stage, f"{root}/lights/sun")
    sun.CreateIntensityAttr(2.4)
    sun.CreateColorAttr(Gf.Vec3f(1.0, 0.92, 0.80))
    sun.CreateAngleAttr(1.0)
    shadow = UsdLux.ShadowAPI.Apply(sun.GetPrim())
    shadow.CreateShadowEnableAttr(True)
    xf = UsdGeom.Xformable(sun)
    xf.AddRotateXYZOp().Set(Gf.Vec3f(50, 0, -30))  # lights along -Z of its frame
    dome = UsdLux.DomeLight.Define(stage, f"{root}/lights/sky")
    dome.CreateIntensityAttr(1.1)
    dome.CreateColorAttr(Gf.Vec3f(0.70, 0.82, 1.0))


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
                   center[1] - dist * math.cos(el) * math.cos(az), dist * math.sin(el))
    xf = UsdGeom.Xformable(cam)
    xf.AddTranslateOp().Set(pos)
    xf.AddRotateZOp().Set(az * 180 / math.pi)
    xf.AddRotateXOp().Set(90 - elevation)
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


def _fit_radius(a: float, b: float, focal: float, aspect: float = 16 / 9) -> float:
    """Radius that makes add_camera frame an a x b rectangle (a along the image width)."""
    fov_v = 2 * math.atan((36.0 / aspect) / (2 * focal))
    fov_h = 2 * math.atan(36.0 / (2 * focal))
    return 1.06 * max(b, a * math.sin(fov_v / 2) / math.sin(fov_h / 2))


def add_cameras(stage: Usd.Stage, center, radius: float, focus=None, rect=None):
    """`iso`: 3/4 diorama view (50 deg down, long lens, from the south-west); `top`: map view."""
    UsdGeom.Scope.Define(stage, "/World/cameras")
    if rect and rect[0] > 1.6 * rect[1]:
        # elongated area: turn the cameras so the long axis runs along the image width
        a, b, ang = rect
        az = ang - 180 if ang > 90 else ang
        add_camera(stage, "/World/cameras/iso", center, _fit_radius(a, b * 1.25, 85), elevation=48, azimuth=az, focal=85)
        add_camera(stage, "/World/cameras/top", center, _fit_radius(a, b, 70), elevation=89.9, azimuth=az, focal=70)
    else:
        add_camera(stage, "/World/cameras/iso", center, radius, elevation=48, azimuth=-12, focal=85)
        add_camera(stage, "/World/cameras/top", center, radius * 1.15, elevation=89.9, azimuth=0, aspect=16 / 9)
    if focus:  # `close`: ~100 m from the point of interest (churches/park), 35 deg down
        add_camera(stage, "/World/cameras/close", (focus[0], focus[1], 0), 26.0, elevation=36, azimuth=-15, focal=50)


def write_scene(path: str | Path, layer_paths: list[str], center, radius: float, meta: dict, focus=None, rect=None):
    """Scene root: sublayers + cameras + lights."""
    stage = new_stage(path)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    root = stage.GetRootLayer()
    for lp in layer_paths:
        root.subLayerPaths.append(rel(path, lp))
    add_cameras(stage, center, radius, focus, rect)
    add_lights(stage)
    add_backdrop(stage, center, radius, -8.0 - 0.02)
    set_layer_meta(stage, meta)
    root.Save()


def triangle_counts(path: str | Path) -> dict:
    """{layer: triangles} for a stage, counting instances (children of /World)."""
    stage = Usd.Stage.Open(str(path))
    counts: dict[str, int] = {}
    world = stage.GetPrimAtPath("/World")
    for layer_prim in world.GetChildren():
        if layer_prim.GetName() in ("cameras", "lights", "backdrop"):
            continue
        total = 0
        for p in Usd.PrimRange(layer_prim, Usd.TraverseInstanceProxies()):
            if p.IsA(UsdGeom.Mesh):
                fvc = UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get()
                total += int((np.asarray(fvc) - 2).sum())
        counts[layer_prim.GetName()] = total
    return counts
