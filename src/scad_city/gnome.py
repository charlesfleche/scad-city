"""The giant garden gnome: a third-party .obj composed into the scene without any conversion.

`third-party/garden_gnome_4k.obj` (CC0, Bhargav Kubal / Poly Haven) is referenced by USD itself through the usdObj
file-format plugin of the user's USD build (see render.py: PXR_PLUGINPATH_NAME). The library layer written here is

    garden_gnome.usda      /garden_gnome (component) with the variant set `variant = classic`, payload ./garden_gnome.v0.usdc
    garden_gnome.v0.usdc   /geo: an `over` that references @../../../../third-party/garden_gnome_4k.obj@</default_mesh_0>
                           and only authors displayColor (one color per vertex, from its height and distance to the axis)

The pip `usd-core` used by the Python steps cannot read .obj files: the reference stays unresolved there (a warning); plan,
stats and the cameras never need the mesh itself."""

from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, Vt

from . import usdio
from .util import project_root

OBJ = "third-party/garden_gnome_4k.obj"
PRIM = "/default_mesh_0"
HEIGHT = 30.0  # the OBJ is 30 units tall (z up)


def obj_points(path: Path) -> np.ndarray:
    pts = []
    with open(path) as f:
        for line in f:
            if line.startswith("v "):
                pts.append([float(v) for v in line.split()[1:4]])
    return np.array(pts, dtype=np.float32)


def hexc(h: str):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


# (z0, z1) bands of the gnome in obj units: boots, trousers/coat, belt, beard, face, hat
def vertex_colors(p: np.ndarray) -> np.ndarray:
    """Toy colors from the shape: red pointed hat, skin face, white beard, blue coat, brown boots, in sRGB."""
    z = p[:, 2]
    r = np.hypot(p[:, 0], p[:, 1])
    col = np.tile(hexc("#2f6fd0"), (len(p), 1))  # blue coat
    col[z < 4.0] = hexc("#6b4226")  # boots
    col[(z >= 4.0) & (z < 11.0)] = hexc("#3f5fa8")  # trousers
    front = p[:, 0] < 0  # the face looks toward -X in the OBJ (checked on a render)
    col[(z >= 16.0) & (z < 22.0) & front] = hexc("#f4f1e8")  # white beard on the chest
    col[(z >= 22.0) & (z < 25.0) & front] = hexc("#f1b98d")  # face
    col[(z >= 24.0)] = hexc("#e0262b")  # pointed red hat
    return col


def write_library(out: Path, spec: dict, command: list[str]):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stem = out.with_suffix("")
    root = project_root()
    obj = root / OBJ
    pts = obj_points(obj)
    cols = vertex_colors(pts) ** 2.2  # displayColor is linear for Storm
    layer_path = Path(f"{stem}.v0.usdc")
    layer_path.unlink(missing_ok=True)
    lay = Sdf.Layer.CreateNew(str(layer_path))
    ref = os.path.relpath(obj, layer_path.parent.resolve())
    geo = Sdf.CreatePrimInLayer(lay, "/geo")
    geo.specifier = Sdf.SpecifierOver
    geo.referenceList.Add(Sdf.Reference(ref, PRIM))
    A = Sdf.ValueTypeNames
    a = Sdf.AttributeSpec(geo, "primvars:displayColor", A.Color3fArray)
    a.default = Vt.Vec3fArray.FromNumpy(cols.astype(np.float32))
    a.SetInfo("interpolation", "vertex")
    ss = Sdf.AttributeSpec(geo, "subdivisionScheme", A.Token, Sdf.VariabilityUniform)
    ss.default = "none"  # the 4k mesh is dense enough; no subdivision so that Storm shades it with smooth vertex normals
    # the gnome looks toward -X in the OBJ: turn it so that its front is +Y like every other landmark
    ro = Sdf.AttributeSpec(geo, "xformOp:rotateZ", A.Double)
    ro.default = -90.0
    oo = Sdf.AttributeSpec(geo, "xformOpOrder", A.TokenArray, Sdf.VariabilityUniform)
    oo.default = Vt.TokenArray(["xformOp:rotateZ"])
    lay.defaultPrim = "geo"
    lay.pseudoRoot.SetInfo("upAxis", "Z")
    lay.pseudoRoot.SetInfo("metersPerUnit", 1.0)
    lay.documentation = (f"The CC0 garden gnome of Poly Haven, referenced as an .obj ({OBJ}): only the colors are authored here.")
    lay.Save()
    # the interface layer: the same `variant` variant set as every other asset, a payload on /garden_gnome/geo
    stage = usdio.new_stage(out)
    top = UsdGeom.Xform.Define(stage, "/garden_gnome")
    stage.SetDefaultPrim(top.GetPrim())
    Usd.ModelAPI(top).SetKind("component")
    vset = top.GetPrim().GetVariantSets().AddVariantSet("variant")
    vset.AddVariant("classic")
    vset.SetVariantSelection("classic")
    with vset.GetVariantEditContext():
        g = stage.OverridePrim("/garden_gnome/geo")
        g.GetPayloads().AddPayload(Sdf.Payload(f"./{layer_path.name}"))
    top.GetPrim().SetCustomDataByKey(usdio.META_KEY, usdio._to_usd_dict(
        {"command": command, "type": "garden_gnome", "kind": "instanced", "source": OBJ, "credit": "Bhargav Kubal, CC0, polyhaven.com"}))
    usdio.set_layer_meta(stage, {"command": command, "type": "garden_gnome", "key": spec["key"], "seed": spec["seed"],
                                 "kind": "instanced", "params": {}})
    stage.GetRootLayer().Save()
