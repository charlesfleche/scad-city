"""The whole island from the tile proxies (no assets needed): a 3/4 view with the relief exaggerated, so Mont-Royal shows.

    uv run python scripts/overview.py island-proxy --az 0 --el 33 --exag 4 [--focal 50] [-w 2400]

Reads build/montreal/scene/scene.usda, writes build/montreal/renders/<name>.png (a throw-away root layer scales /World/tiles in Z).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom

from scad_city import cameras, guide, usdio
from scad_city.render import render


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--az", type=float, default=37.0)
    ap.add_argument("--el", type=float, default=33.0)
    ap.add_argument("--exag", type=float, default=4.0)
    ap.add_argument("--focal", type=float, default=50.0)
    ap.add_argument("--fill", type=float, default=0.92)
    ap.add_argument("-w", "--width", type=int, default=2400)
    a = ap.parse_args()
    build = Path("build/montreal")
    sj = json.loads((build / "params" / "scene.json").read_text())
    scene = (build / "scene" / "scene.usda").resolve()
    # the island outline (the scene's boundary polygon) and the relief (about 0..233 m, x exag)
    ring = guide.read_scene("scenes/montreal/scene.usda", tiles=[]).boundary
    pts = [(x, y, z) for x, y in ring[::4] for z in (-8.0, 250.0 * a.exag)]
    eye, target = cameras.fit_view(np.array(pts), a.az, a.el, a.focal, a.fill)
    cam = {"eye": [float(x) for x in eye], "target": [float(x) for x in target], "focal": a.focal, "near": 1000.0, "far": 400000.0}
    out = build / "renders" / f"{a.name}.usda"
    lay = Sdf.Layer.CreateNew(str(out))
    lay.subLayerPaths.append(str(scene))
    stage = Usd.Stage.Open(lay)
    stage.SetEditTarget(lay)
    xf = UsdGeom.Xformable(stage.OverridePrim("/World/tiles"))
    xf.AddScaleOp().Set(Gf.Vec3f(1, 1, a.exag))
    usdio.add_camera_spec(stage, "/World/cameras/overview", cam)
    stage.GetRootLayer().Save()
    png = build / "renders" / f"{a.name}.png"
    render(str(out), str(png), "/World/cameras/overview", a.width, proxy=True)
    from diorama import crop_to_content

    crop_to_content(png, pad=60)
    print(png)


if __name__ == "__main__":
    main()
