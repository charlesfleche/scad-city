"""Contact sheets: many randomized samples of one asset type laid out in a grid."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from pxr import Gf, UsdGeom

from . import registry, usdio
from .assetgen import build_mesh, sample_footprints, sample_spec
from .mesh import Mesh
from .palette import hex_color
from .util import make_rng


def _quad(x0, y0, x1, y1, z, color) -> Mesh:
    pts = np.array([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], dtype=np.float32)
    tri = np.array([(0, 1, 2), (0, 2, 3)], dtype=np.int32)
    return Mesh(pts, tri, np.tile([0, 0, 1], (4, 1)).astype(np.float32),
                np.tile(np.array(color, dtype=np.float32), (4, 1)))


def make_sheet(type_name: str, n: int, seed: int, out: str | Path, overrides: dict | None,
               command: list[str]):
    """Write a sheet stage with `n` samples (all variants x several footprints for buildings)."""
    t = registry.get(type_name)
    overrides = overrides or {}
    items = []  # (label, mesh, spec/params meta)
    if t.kind == "aggregate":
        spec = sample_spec(t, seed, overrides)
        items.append(("sample", build_mesh(t, spec, 0), spec["params"]))
        cols = 1
    elif t.kind == "footprint":
        cols = t.variant_count
        rows = max(1, math.ceil(n / cols))
        for r in range(rows):
            spec = sample_spec(t, seed + r, overrides, index=r)
            for v in range(t.variant_count):
                items.append((f"r{r}_v{v}", build_mesh(t, spec, v),
                              {"variant": v, **{k: x for k, x in spec["params"].items() if k != "footprint"}}))
    else:
        cols = max(1, math.ceil(math.sqrt(n * 1.6)))
        for i in range(n):
            spec = sample_spec(t, seed * 1000 + i, overrides)
            spec["variant_params"] = [spec["variant_params"][i % t.variant_count]]
            spec["variants"] = 1
            spec["key"] = f"{t.name}_{i}"
            items.append((f"item{i}", build_mesh(t, spec, 0), {"variant": i % t.variant_count,
                                                              **spec["variant_params"][0]}))
    extents = [(m.points.max(0) - m.points.min(0)) if len(m.points) else np.zeros(3) for _, m, _ in items]
    cell = max(max(float(e[0]), float(e[1])) for e in extents) * 1.25 + 2
    rows = math.ceil(len(items) / cols)
    stage = usdio.new_stage(out)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    UsdGeom.Xform.Define(stage, "/World/items")
    for i, (label, mesh, meta) in enumerate(items):
        r, c = divmod(i, cols)
        cx, cy = c * cell, -r * cell
        xf = UsdGeom.Xform.Define(stage, f"/World/items/{label}")
        # center each item in its cell on x/y, keep z
        if len(mesh.points):
            lo, hi = mesh.points.min(0), mesh.points.max(0)
            ox, oy = -(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2
        else:
            ox = oy = 0
        xf.AddTranslateOp().Set(Gf.Vec3d(float(cx + ox), float(cy + oy), 0))
        usdio.define_mesh(stage, f"/World/items/{label}/mesh", mesh)
        xf.GetPrim().SetCustomDataByKey(usdio.META_KEY, usdio._to_usd_dict({"type": t.name, **meta}))
    gx0, gx1 = -cell / 2, (cols - 0.5) * cell
    gy0, gy1 = -(rows - 0.5) * cell, cell / 2
    pad = cell * 0.3
    plane = _quad(gx0 - pad, gy0 - pad, gx1 + pad, gy1 + pad, -0.02, hex_color("#cfc3a0"))
    UsdGeom.Xform.Define(stage, "/World/ground")
    usdio.define_mesh(stage, "/World/ground/mesh", plane)
    center = ((gx0 + gx1) / 2, (gy0 + gy1) / 2, 0)
    radius = max(gx1 - gx0, gy1 - gy0) / 2 * 1.2
    usdio.add_cameras(stage, center, radius)
    usdio.add_lights(stage)
    usdio.set_layer_meta(stage, {"command": command, "kind": "sheet", "type": t.name, "n": n,
                                 "seed": seed, "overrides": overrides})
    stage.GetRootLayer().Save()
    return sum(m.triangle_count for _, m, _ in items)
