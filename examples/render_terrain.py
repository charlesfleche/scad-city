"""Render the island terrain around Mont-Royal and Pointe-Saint-Charles, colored by height.

    uv run scad-city dem
    uv run python examples/render_terrain.py [out_dir]   # default build/terrain
    uv run scad-city render build/terrain/terrain.usda -o build/terrain/mont_royal.png --camera /World/cameras/royal
"""

import sys
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, UsdGeom, Vt

from scad_city import grid, usdio
from scad_city.terrain import Terrain

# (low, high) color stops by height above datum
RAMP = [(0, (0.35, 0.55, 0.30)), (30, (0.55, 0.70, 0.35)), (80, (0.80, 0.78, 0.40)),
        (150, (0.75, 0.50, 0.30)), (235, (0.95, 0.93, 0.90))]


def colors(z):
    zs = [r[0] for r in RAMP]
    return np.stack([np.interp(z, zs, [r[1][c] for r in RAMP]) for c in range(3)], axis=-1)


def add_tiles(stage, terrain, group, tiles, step):
    UsdGeom.Xform.Define(stage, f"/World/{group}")
    for i, j in tiles:
        xf = UsdGeom.Xform.Define(stage, f"/World/{group}/{grid.tile_name(i, j)}")
        xf.AddTranslateOp().Set(Gf.Vec3d(*grid.tile_origin(i, j), 0))
        pts, counts, idx = terrain.tile_heightfield(i, j, step)
        m = UsdGeom.Mesh.Define(stage, f"{xf.GetPath()}/terrain")
        m.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
        m.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(counts))
        m.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(idx))
        m.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        # vertex normals from the height field gradient, so the relief is shaded
        n = round(grid.SIZE / step) + 1
        zz = pts[:, 2].reshape(n, n)
        gy, gx = np.gradient(zz, grid.SIZE / (n - 1))
        nrm = np.stack([-gx, -gy, np.ones_like(zz)], axis=-1).reshape(-1, 3)
        m.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy((nrm / np.linalg.norm(nrm, axis=1, keepdims=True)).astype(np.float32)))
        m.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
        pv = UsdGeom.PrimvarsAPI(m).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex)
        pv.Set(Vt.Vec3fArray.FromNumpy((colors(pts[:, 2]) ** 2.2).astype(np.float32)))


def main(out_dir="build/terrain"):
    t = Terrain.load()
    stage = usdio.new_stage(Path(out_dir) / "terrain.usda", "World")
    UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(stage.GetPrimAtPath("/World"))
    p = grid.projection()
    sx, sy = grid.tile_of(0, 0)  # the summit is the origin
    px, py = grid.tile_of(*p.to_local(45.4875, -73.5620))
    psc = [(i, j) for j in range(py - 1, py + 2) for i in range(px - 1, px + 2)]
    # 5x5 tiles around the summit (Westmount .. Outremont), minus the PSC ones (drawn in 10 m)
    royal = [(i, j) for j in range(sy - 3, sy + 2) for i in range(sx - 3, sx + 2) if (i, j) not in psc]
    add_tiles(stage, t, "royal", royal, 20)
    add_tiles(stage, t, "psc", psc, 10)
    usdio.add_lights(stage)
    UsdGeom.Scope.Define(stage, "/World/cameras")
    cx, cy = 0.0, 0.0
    cam = usdio.add_camera(stage, "/World/cameras/royal", (-500, -500, 80), 3600, elevation=38, azimuth=-20, focal=60)
    cam.GetClippingRangeAttr().Set(Gf.Vec2f(500, 60000))
    qx, qy = grid.tile_origin(px, py)
    cam = usdio.add_camera(stage, "/World/cameras/psc", (qx + 500, qy + 500, 5), 1800, elevation=40, azimuth=-20, focal=60)
    cam.GetClippingRangeAttr().Set(Gf.Vec2f(100, 30000))
    usdio.add_backdrop(stage, (0, 0), 3000, -20)
    stage.GetRootLayer().Save()
    print(Path(out_dir) / "terrain.usda", "royal tiles", royal[0], "..", royal[-1], "psc tile", (px, py))


if __name__ == "__main__":
    main(*sys.argv[1:])
