"""Render a block of tiles of a built island as a diorama: the block cut out of the island, soil skirt visible, 3/4 view from above.

    uv run python scripts/diorama.py oldmtl                       # a block of scripts/diorama.py BLOCKS
    uv run python scripts/diorama.py --list
    uv run python scripts/diorama.py --tiles t_ep03_nm02,t_ep04_nm02 --name mine --az -25 --el 38 -w 2000

Needs `uvx ninja -f montreal.ninja tile_<name> ...` for every tile of the block (BLOCKS lists them; `--build` prints the command).
Reads build/montreal/scene/scene.usda, deactivates the other tiles in a throw-away root layer
(build/montreal/dioramas/<name>.usda) and renders it to build/montreal/dioramas/<name>.png.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from pxr import Sdf, Usd

from scad_city import cameras, grid, usdio
from scad_city.render import render
from scad_city.terrain import Terrain

# name -> (tiles, az, el, focal, fill, extra height m, (dx, dy) shift of the aim in m, title)
# az: 0 = camera south of the block looking north, counter-clockwise positive (-30 = camera south-east)
BLOCKS: dict[str, dict] = {}


def tiles_around(i0: int, j0: int, w: int, h: int) -> list[str]:
    return [grid.tile_name(i, j) for i in range(i0, i0 + w) for j in range(j0, j0 + h)]


def load_blocks() -> dict[str, dict]:
    f = Path(__file__).with_name("diorama_blocks.json")
    return json.loads(f.read_text()) if f.exists() else {}


def build_stage(root: Path, scene: Path, keep: list[str], all_tiles: list[str], cam: dict, name: str) -> Path:
    out = root / f"{name}.usda"
    layer = Sdf.Layer.CreateNew(str(out))
    layer.subLayerPaths.append(str(scene))
    stage = Usd.Stage.Open(layer)
    stage.SetEditTarget(layer)
    ks = set(keep)
    for t in all_tiles:
        if t not in ks:
            stage.OverridePrim(f"/World/tiles/{t}").SetActive(False)
    usdio.add_camera_spec(stage, "/World/cameras/diorama", cam)
    stage.GetRootLayer().Save()
    return out


def crop_to_content(png: Path, pad: int = 40, tol: int = 8):
    """Crop the sky around the block: the box of the pixels that differ from the corner (sky) color, plus `pad` pixels."""
    from PIL import Image, ImageChops

    im = Image.open(png).convert("RGB")
    box = ImageChops.difference(im, Image.new("RGB", im.size, im.getpixel((2, 2)))).point(lambda v: 255 if v > tol else 0).getbbox()
    if box:
        im.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))).save(png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("block", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--tiles", help="comma separated tile names (instead of a named block)")
    ap.add_argument("--name")
    ap.add_argument("--az", type=float)
    ap.add_argument("--el", type=float)
    ap.add_argument("--focal", type=float)
    ap.add_argument("--fill", type=float)
    ap.add_argument("--top", type=float, help="extra height above the ground to keep in frame (m)")
    ap.add_argument("--shift", help="dx,dy: move the aim point (m)")
    ap.add_argument("--build", action="store_true", help="print the ninja command and exit")
    ap.add_argument("-w", "--width", type=int, default=2000)
    ap.add_argument("--area", default="montreal")
    a = ap.parse_args()
    blocks = load_blocks()
    if a.list:
        for k, v in blocks.items():
            print(k, v["tiles"])
        return
    b = dict(blocks.get(a.block or "", {}))
    if a.tiles:
        b["tiles"] = a.tiles.split(",")
    if "tiles" not in b:
        sys.exit("give a block name (--list) or --tiles")
    name = a.name or a.block or "block"
    az, el, focal = (a.az if a.az is not None else b.get("az", -25.0), a.el if a.el is not None else b.get("el", 38.0),
                     a.focal if a.focal is not None else b.get("focal", 60.0))
    fill = a.fill if a.fill is not None else b.get("fill", 0.9)
    top = a.top if a.top is not None else b.get("top", 60.0)
    shift = [float(v) for v in a.shift.split(",")] if a.shift else b.get("shift", [0.0, 0.0])
    tiles = b["tiles"]
    if a.build:
        print(f"uvx ninja -f {a.area}.ninja -j 12 " + " ".join(f"tile_{t}" for t in tiles))
        return
    build = Path(f"build/{a.area}")
    scene = (build / "scene" / "scene.usda").resolve()
    sj = json.loads((build / "params" / "scene.json").read_text())
    terr = Terrain.load(build / "terrain.npy") if (build / "terrain.npy").exists() else None
    # points of the block: the 4 corners of every tile at the ground level, and `top` m above it
    pts = []
    for t in tiles:
        x0, y0, x1, y1 = grid.tile_bounds(*grid.parse_tile_name(t))
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2)):
            g = float(terr.height(x, y)) if terr else 0.0
            pts += [(x, y, g - 8.0), (x, y, g + top)]
    pts = np.array(pts) + np.array([shift[0], shift[1], 0.0]) * 0
    eye, target = cameras.fit_view(pts, az, el, focal, fill)
    eye, target = np.array(eye), np.array(target)
    eye[:2] += shift
    target[:2] += shift
    cam = {"eye": [float(v) for v in eye], "target": [float(v) for v in target], "focal": focal, "near": 10.0, "far": 40000.0}
    root = build / "dioramas"
    root.mkdir(parents=True, exist_ok=True)
    stage_file = build_stage(root, scene, tiles, sj["tiles"], cam, name)
    png = root / f"{name}.png"
    render(str(stage_file), str(png), "/World/cameras/diorama", a.width)
    crop_to_content(png)
    print(png)


if __name__ == "__main__":
    main()
