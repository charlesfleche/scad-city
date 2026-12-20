"""Contact sheets: many randomized samples of one asset type laid out in a grid."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from pxr import Gf, UsdGeom

from . import registry, usdio
from .assetgen import build_mesh, load_spec, sample_footprints, sample_spec
from .mesh import Mesh
from .palette import hex_color
from .util import make_rng


def _quad(x0, y0, x1, y1, z, color) -> Mesh:
    pts = np.array([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], dtype=np.float32)
    tri = np.array([(0, 1, 2), (0, 2, 3)], dtype=np.int32)
    return Mesh(pts, tri, np.tile([0, 0, 1], (4, 1)).astype(np.float32),
                np.tile(np.array(color, dtype=np.float32), (4, 1)))


def _empty() -> Mesh:
    z = np.zeros((0, 3))
    return Mesh(z.astype(np.float32), z.astype(np.int32), z.astype(np.float32), z.astype(np.float32))


def make_sheet(type_name: str, n: int, seed: int, out: str | Path, overrides: dict | None,
               command: list[str]):
    """Write a sheet stage with `n` samples (all variants x several footprints for buildings)."""
    t = registry.get(type_name)
    overrides = overrides or {}
    names = t.get_variant_names()
    items = []  # (label, mesh, spec/params meta)
    refs: dict[str, dict] = {}  # label -> {"asset", "variant"}: cells referencing the scene library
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
                items.append((f"r{r}_{names[v]}", build_mesh(t, spec, v),
                              {"variant": v, "variant_name": names[v], **{k: x for k, x in spec["params"].items() if k != "footprint"}}))
    else:
        cols = max(1, math.ceil(math.sqrt(n * 1.6)))
        # row 0: every variant of the library the scene uses (referenced, variant-switchable)
        bdir = Path(out).parent.parent  # build/<area>/sheets/x.usda -> build/<area>
        lib_json = bdir / "params" / t.name / f"{t.name}.json"
        lib_usda = bdir / "assets" / t.name / f"{t.name}.usda"
        if lib_json.exists() and lib_usda.exists():
            lib = load_spec(lib_json)
            cols = max(cols, t.variant_count)
            for v in range(t.variant_count):
                label = f"lib_{names[v]}"
                items.append((label, build_mesh(t, lib, v), {"variant": v, "variant_name": names[v], "library": str(lib_usda),
                                                             **lib["variant_params"][v]}))
                refs[label] = {"asset": lib_usda, "variant": names[v]}
            while len(items) % cols:  # pad the row so the randomized samples start on a new one
                items.append((f"pad{len(items)}", _empty(), {}))
        # then n randomized samples (new params per cell, one variant each)
        for i in range(n):
            spec = sample_spec(t, seed * 1000 + i, overrides)
            v = i % t.variant_count
            spec["key"] = f"{t.name}_{i}"
            items.append((f"item{i}_{names[v]}", build_mesh(t, spec, v),
                          {"variant": v, "variant_name": names[v], **spec["variant_params"][v]}))
    extents = [(m.points.max(0) - m.points.min(0)) if len(m.points) else np.zeros(3) for _, m, _ in items]
    cell = max(max(float(e[0]), float(e[1])) for e in extents) * 1.3 + 0.5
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
        if label in refs:  # reference the library asset and select its variant
            geo = UsdGeom.Xform.Define(stage, f"/World/items/{label}/asset")
            geo.GetPrim().GetReferences().AddReference(usdio.rel(out, refs[label]["asset"]))
            geo.GetPrim().GetVariantSets().GetVariantSet("variant").SetVariantSelection(refs[label]["variant"])
        elif len(mesh.points):
            usdio.define_mesh(stage, f"/World/items/{label}/mesh", mesh)
        xf.GetPrim().SetCustomDataByKey(usdio.META_KEY, usdio._to_usd_dict({"type": t.name, **meta}))
    gx0, gx1 = -cell / 2, (cols - 0.5) * cell
    gy0, gy1 = -(rows - 0.5) * cell, cell / 2
    center, fit_radius = _fit_geometry(items, cols, cell)
    if t.kind == "aggregate":
        floor = -8.0
        radius = fit_radius
        if t.name != "ground":  # the ground sample carries its own diorama slab
            _slab(stage, gx0, gy0, gx1, gy1, cell, 0, 0, gx0, gy1, ztop=-0.03)
    else:
        floor = -SLAB
        pad = cell * 0.12
        wet = getattr(t, "on_water", False)  # boats, ducks: the slab top is the water surface
        _slab(stage, gx0 - pad, gy0 - pad, gx1 + pad, gy1 + pad, cell, cols, rows, gx0, gy1,
              ztop=-1.3 if wet else 0.0, wet=wet)
        radius = fit_radius
    UsdGeom.Scope.Define(stage, "/World/labels")
    for i, (label, mesh, meta) in enumerate(items):
        r, c = divmod(i, cols)
        lp = UsdGeom.Xform.Define(stage, f"/World/labels/{label}")
        lp.AddTranslateOp().Set(Gf.Vec3d(float(c * cell), float(-r * cell - cell * 0.42), 0.05))
        lp.GetPrim().SetCustomDataByKey(usdio.META_KEY, usdio._to_usd_dict({"label": label, "type": t.name, **meta}))
    usdio.add_cameras(stage, center, radius)
    if center[2]:  # add_camera aims at z = 0: lift the iso camera so it aims at the geometry's mid height
        for name in ("iso", "top"):
            op = UsdGeom.Xformable(stage.GetPrimAtPath(f"/World/cameras/{name}")).GetOrderedXformOps()[0]
            p = op.Get()
            op.Set(Gf.Vec3d(p[0], p[1], p[2] + center[2]))
    usdio.add_lights(stage)
    usdio.add_backdrop(stage, center, radius, floor - 0.02)
    usdio.set_layer_meta(stage, {"command": command, "kind": "sheet", "type": t.name, "n": n,
                                 "seed": seed, "overrides": overrides})
    stage.GetRootLayer().Save()
    return sum(m.triangle_count for _, m, _ in items)


SLAB = 1.2
MIN_SPAN = (3.0, 3.0, 1.5)  # smallest framed x / y / z extent in meters (keeps tiny assets from filling the frame absurdly)


def _fit_geometry(items, cols, cell, elevation=48.0, azimuth=12.0, aspect=16 / 9):
    """Camera target and radius (see usdio.add_camera) framing the items' own geometry, ignoring the
    slab and backdrop helpers. Items are laid out on the grid exactly as in make_sheet."""
    lo = np.array([np.inf] * 3)
    hi = -lo
    for i, (_, mesh, _) in enumerate(items):
        if not len(mesh.points):
            continue
        r, c = divmod(i, cols)
        a, b = mesh.points.min(0), mesh.points.max(0)
        half = (b - a)[:2] / 2
        lo = np.minimum(lo, [c * cell - half[0], -r * cell - half[1], a[2]])
        hi = np.maximum(hi, [c * cell + half[0], -r * cell + half[1], b[2]])
    if not np.isfinite(lo).all():
        lo, hi = np.zeros(3), np.zeros(3)
    mid = (lo + hi) / 2
    span = np.maximum(hi - lo, MIN_SPAN)
    el, az = math.radians(elevation), math.radians(azimuth)
    # width seen by the (rotated) camera, and the height of the projected box
    w = span[0] * math.cos(az) + span[1] * math.sin(az)
    d = span[1] * math.cos(az) + span[0] * math.sin(az)
    h = d * math.sin(el) + span[2] * math.cos(el)
    radius = 1.12 * max(h / 2, w / 2 / aspect)
    return (float(mid[0]), float(mid[1]), float(mid[2])), radius


def _slab(stage, x0, y0, x1, y1, cell, cols, rows, gx0, gy1, ztop=0.0, wet=False):
    """Small diorama slab: earthy sides, light top with a checkerboard of cell tiles."""
    soil, top = np.array(hex_color("#7a5a3c"), dtype=np.float32), hex_color("#e6dcc0")
    tiles = [("#efe6cc", "#e1d6b6"), ]
    if wet:
        top, tiles = hex_color("#1f7fae"), [("#2a92c8", "")]
    pts, tri, nrm, col = [], [], [], []

    def quad(p, n, c):
        o = len(pts)
        pts.extend(p)
        nrm.extend([n] * 4)
        col.extend([c] * 4)
        tri.extend([(o, o + 1, o + 2), (o, o + 2, o + 3)])

    z0, z1 = ztop - SLAB, ztop
    quad([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1), top)
    quad([(x0, y0, z0), (x0, y0, z1), (x1, y0, z1), (x1, y0, z0)], (0, -1, 0), soil)
    quad([(x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0)], (1, 0, 0), soil)
    quad([(x1, y1, z0), (x1, y1, z1), (x0, y1, z1), (x0, y1, z0)], (0, 1, 0), soil)
    quad([(x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0)], (-1, 0, 0), soil)
    for r in range(rows):
        for c in range(cols):
            if (r + c) % 2:
                continue
            cx, cy = c * cell, -r * cell
            h = cell * 0.5
            quad([(cx - h, cy - h, ztop + 0.01), (cx + h, cy - h, ztop + 0.01), (cx + h, cy + h, ztop + 0.01), (cx - h, cy + h, ztop + 0.01)],
                 (0, 0, 1), hex_color(tiles[0][0]))
    del tiles, gx0, gy1
    mesh = Mesh(np.array(pts, dtype=np.float32), np.array(tri, dtype=np.int32),
                np.array(nrm, dtype=np.float32), np.array(col, dtype=np.float32))
    UsdGeom.Xform.Define(stage, "/World/ground")
    usdio.define_mesh(stage, "/World/ground/mesh", mesh)
