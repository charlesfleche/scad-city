"""Render one close-up of a built area from a camera you place by island coordinates.

    uv run python scripts/shot.py royal forest --eye 100,-300,60 --target 100,0,10 [--focal 40] [-w 1600]

`--eye` / `--target` are `x,y,dz`: island meters east / north of the origin and a height ABOVE THE TERRAIN (m).
Reads build/<area>/scene/scene.usda and writes build/<area>/shots/<name>.usda + .png.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pxr import Sdf, Usd, UsdGeom

from scad_city import usdio
from scad_city.render import render
from scad_city.terrain import Terrain


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("area")
    ap.add_argument("name")
    ap.add_argument("--eye", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--focal", type=float, default=40.0)
    ap.add_argument("--tiles", help="comma separated tiles to keep (the others of an island are deactivated: much faster)")
    ap.add_argument("-w", "--width", type=int, default=1600)
    a = ap.parse_args()
    scene = Path(f"build/{a.area}/scene/scene.usda").resolve()
    out = Path(f"build/{a.area}/shots")
    out.mkdir(parents=True, exist_ok=True)
    terr = Terrain.load(f"build/{a.area}/terrain.npy") if Path(f"build/{a.area}/terrain.npy").exists() else None
    pt = []
    for s in (a.eye, a.target):
        x, y, dz = (float(v) for v in s.split(","))
        pt.append([x, y, float(terr.height(x, y)) + dz if terr else dz])
    layer = Sdf.Layer.CreateNew(str(out / f"{a.name}.usda"))
    layer.subLayerPaths.append(str(scene))
    stage = Usd.Stage.Open(layer)
    stage.SetEditTarget(layer)
    if a.tiles:
        import json

        keep = set(a.tiles.split(","))
        for t in json.loads(Path(f"build/{a.area}/params/scene.json").read_text())["tiles"]:
            if t not in keep:
                stage.OverridePrim(f"/World/tiles/{t}").SetActive(False)
    usdio.add_camera_spec(stage, "/World/cameras/shot", {"eye": pt[0], "target": pt[1], "focal": a.focal, "near": 1.0, "far": 40000.0})
    stage.GetRootLayer().Save()
    render(str(out / f"{a.name}.usda"), str(out / f"{a.name}.png"), "/World/cameras/shot", a.width)
    print(out / f"{a.name}.png")


if __name__ == "__main__":
    main()
