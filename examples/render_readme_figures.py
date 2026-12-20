"""Render the README illustrations of the two key USD ideas, inside the real built scene.

    uv run --no-sync python examples/render_readme_figures.py psc [variants-church variants-residential override-nordelec]

Needs the built scene (`uvx ninja` -> build/<area>/scene/scene.usda) and a configured USD root (render.py).
Nothing in build/ or scenes/ is edited: every figure is rendered from a throwaway root layer in
build/readme_figures/<area>/ that sublayers scene.usda and adds a camera plus its opinions on top.

  variants-church.png       one church, same camera, each value of the `render` prim's "variant" variantSet
  variants-residential.png  the same for a residential triplex
  override-nordelec.png     Nordelec before (OSM params: 4 levels, 12.8 m) / after (the selection layer's 8 levels, 33.6 m)
  royal-mountain.png        (area royal) Mont-Royal seen from downtown: the city placed on the terrain

The "before" asset is a real build of the building from its OSM params (`scad-city asset`) in a scratch
directory; the temp layer then re-points the `render` prim's reference at it. Everything else is identical.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from scad_city import cameras  # noqa: E402
from scad_city.render import render  # noqa: E402

OUT = ROOT / "docs" / "images"

# Camera choices per figure: azimuth offset from the building's front direction (deg), elevation, focal (mm),
# zmax (box top, m), fill (fraction of the frame the building box covers). Tuned by eye on the psc scene.
CHURCH = dict(key="way_122146521", layer="civic", az=40, el=20, focal=45, fill=0.85, zmax=36)
RESIDENTIAL = dict(key="way_347946823", layer="residential", az=45, el=22, focal=50, fill=0.8)
NORDELEC = dict(key="rel_5182708", layer="industrial", az=45, el=22, focal=40, fill=0.9, zmax=33.6)
TILE = (480, 360)


AREA = "psc"


def ground_at(x: float, y: float) -> float:
    """Terrain height of the area being shot (0 when the scene is flat)."""
    f = ROOT / "build" / AREA / "terrain.npy"
    if not f.exists():
        return 0.0
    from scad_city.terrain import Terrain
    return float(Terrain.load(f).height(x, y))


def spec_of(area: str, type_name: str, key: str) -> dict:
    """The param spec of one building (they live in per-tile folders: params/<type>/<tile>/<key>.json)."""
    path = next((ROOT / "build" / area / "params" / type_name).glob(f"*/{key}.json"))
    return json.loads(path.read_text())


def variant_names(usda: Path) -> list[str]:
    """Variant names of an asset, in file order (the `variantSet "variant"` block's children)."""
    text = usda.read_text()
    block = text[text.index('variantSet "variant"'):]
    return re.findall(r'^        "(\w+)" \{', block, re.M)


def frame(spec: dict, cam: dict, height: float | None = None, aspect: float = 4 / 3) -> tuple[list, list, float]:
    """eye, target (world meters) of a 3/4 camera on the building: front direction turned by cam['az']."""
    p = spec["params"]
    ox, oy = spec["origin"]
    fp = np.array(p["footprint"][0], float)
    fx, fy = np.array(p["front_pt"], float) - fp.mean(0)
    az = math.degrees(math.atan2(fx, -fy)) + cam["az"]  # camera at target + (sin az, -cos az) * d
    h = height or cam.get("zmax") or p["height"]  # zmax: tallest variant (spires), p['height'] is only the walls
    zb = ground_at(ox, oy)  # the building stands on the terrain
    pts = [(x + ox, y + oy, zb + z) for x, y in fp for z in (0.0, h)]
    old, cameras.ASPECT = cameras.ASPECT, aspect
    try:
        eye, target = cameras.fit_view(pts, az, cam["el"], cam["focal"], cam["fill"])
    finally:
        cameras.ASPECT = old
    return list(eye), list(target), cam["focal"]


def camera_usda(eye, target, focal, aspect=4 / 3, near=1.0, far=40000.0) -> str:
    """A `fig_cam` Camera def (to sit under /World) looking from `eye` at `target`."""
    dx, dy, dz = (t - e for t, e in zip(target, eye))
    az = math.degrees(math.atan2(-dx, dy))
    down = math.degrees(math.atan2(-dz, math.hypot(dx, dy)))
    return f'''    def Camera "fig_cam"
    {{
        float2 clippingRange = ({near}, {far})
        float focalLength = {focal}
        float horizontalAperture = 36
        float verticalAperture = {36 / aspect}
        float xformOp:rotateX = {90 - down}
        float xformOp:rotateZ = {az}
        double3 xformOp:translate = ({eye[0]}, {eye[1]}, {eye[2]})
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateZ", "xformOp:rotateX"]
    }}
'''


def write_layer(path: Path, scene: Path, cam: str, prim_path: str = "", prim_body: str = "") -> Path:
    """A root layer on top of `scene` with a camera and (optionally) one `over` under /World, e.g.
    prim_path "civic/way_1" and a body like 'over "render" (...) {}'."""
    names = prim_path.strip("/").split("/") if prim_path else []
    ind = lambda i, t: "".join("    " * i + ln + "\n" for ln in t.splitlines())  # noqa: E731
    opened = "".join(ind(i + 1, f'over "{n}"\n{{') for i, n in enumerate(names))
    closed = "".join(ind(i + 1, "}") for i in reversed(range(len(names))))
    body = ind(len(names) + 1, prim_body) if prim_body else ""
    path.write_text(f'#usda 1.0\n(\n    defaultPrim = "World"\n    subLayers = [@{scene}@]\n    upAxis = "Z"\n)\n\n'
                    f'over "World"\n{{\n{cam}{opened}{body}{closed}}}\n')
    return path


def shoot(layer: Path, out: Path, width: int) -> Image.Image:
    for _ in range(6):  # Storm sometimes drops tiles (pure black blocks) when the GPU is busy: retry
        render(str(layer), str(out), "/World/fig_cam", width)
        img = Image.open(out).convert("RGB")
        if (np.asarray(img).max(axis=2) == 0).mean() < 0.0005:
            break
    return img


def labelled(tiles: list[tuple[Image.Image, str]], cols: int, pad=8, bar=34, title: str | None = None) -> Image.Image:
    w, h = tiles[0][0].size
    rows = math.ceil(len(tiles) / cols)
    top = bar if title else 0
    img = Image.new("RGB", (cols * (w + pad) + pad, top + rows * (h + bar + pad) + pad), "#f4f1ea")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSansMono.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    if title:
        d.text((pad + 4, 8), title, fill="#222", font=font)
    for i, (t, label) in enumerate(tiles):
        x, y = pad + (i % cols) * (w + pad), top + pad + (i // cols) * (h + bar + pad)
        img.paste(t, (x, y))
        d.text((x + w / 2, y + h + bar / 2), label, fill="#222", font=font, anchor="mm")
    return img


def save(img: Image.Image, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    img.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG).save(p, optimize=True)
    print(f"{p.relative_to(ROOT)}: {p.stat().st_size / 1024:.0f} KB")


def variants_figure(area: str, cfg: dict, type_name: str, name: str, work: Path, scene: Path) -> None:
    spec = spec_of(area, type_name, cfg["key"])
    names = variant_names(ROOT / "build" / area / "assets" / type_name / spec["tile"] / f"{cfg['key']}.usda")
    cam = camera_usda(*frame(spec, cfg))
    tiles = []
    for v in names:
        # the selection is authored on the `render` prim that the layer files already define
        prim = f'over "render" (\n    variants = {{\n        string variant = "{v}"\n    }}\n)\n{{\n}}'
        layer = write_layer(work / f"{name}_{v}.usda", scene, cam, f"tiles/{spec['tile']}/{cfg['layer']}/{cfg['key']}", prim)
        tiles.append((shoot(layer, work / f"{name}_{v}.png", TILE[0]), v))
    save(labelled(tiles, 3), f"{name}.png")


def nordelec_figure(area: str, cfg: dict, work: Path, scene: Path) -> None:
    key = cfg["key"]
    spec = spec_of(area, "building_industrial", key)
    after_h = spec["params"]["height"]
    eye, target, focal = frame(spec, cfg, aspect=16 / 9)
    cam = camera_usda(eye, target, focal, aspect=16 / 9)
    # the OSM-only build: same spec with the tags' own levels / height, built into a scratch dir
    osm = json.loads(json.dumps(spec))
    osm["params"].update(levels=4, height=12.8)
    scratch = ROOT / "build" / "readme_figures" / area / "nordelec_osm"
    scratch.mkdir(parents=True, exist_ok=True)
    spec_path = scratch / f"{key}.json"
    spec_path.write_text(json.dumps(osm))
    asset = scratch / f"{key}.usda"
    subprocess.run(["uv", "run", "--no-sync", "scad-city", "asset", str(spec_path), "-o", str(asset)], cwd=ROOT, check=True)
    prim = f'over "render" (\n    references = @{asset}@\n)\n{{\n}}'
    before_l, after_l = work / "nordelec_before.usda", work / "nordelec_after.usda"
    write_layer(before_l, scene, cam, f"tiles/{spec['tile']}/{cfg['layer']}/{key}", prim)
    write_layer(after_l, scene, cam, f"tiles/{spec['tile']}/{cfg['layer']}/{key}", "")
    before = shoot(before_l, work / "nordelec_before.png", 800)
    after = shoot(after_l, work / "nordelec_after.png", 800)
    save(labelled([(before, "OSM tags: 4 levels, 12.8 m (base layer)"),
                   (after, f"selection layer override: 8 levels, {after_h} m")], 2), "override-nordelec.png")


def royal_figure(work: Path, scene: Path) -> None:
    """Mont-Royal from the east (downtown in front, the mountain park behind): the point of the terrain work."""
    az, el, focal, dist = 78.0, 27.0, 38.0, 1900.0
    f, _, _ = cameras._basis(az, el)
    target = np.array([-120.0, 170.0, ground_at(-120.0, 170.0) - 30.0])
    eye = target - dist * f
    cam = camera_usda(list(eye), list(target), focal, aspect=16 / 9, near=300.0, far=12000.0)  # a far near plane: the 2 cm decals would z-fight
    layer = write_layer(work / "royal_mountain.usda", scene, cam)
    save(shoot(layer, work / "royal_mountain.png", 1600), "royal-mountain.png")


def main(argv: list[str]) -> None:
    global AREA
    if not argv:
        sys.exit(__doc__)
    area, which = argv[0], argv[1:] or ["variants-church", "variants-residential", "override-nordelec"]
    AREA = area
    scene = (ROOT / "build" / area / "scene" / "scene.usda").resolve()
    if not scene.exists():
        sys.exit(f"{scene} is missing: run `uvx ninja` first")
    work = ROOT / "build" / "readme_figures" / area
    work.mkdir(parents=True, exist_ok=True)
    if "royal-mountain" in which:
        royal_figure(work, scene)
    if "variants-church" in which:
        variants_figure(area, CHURCH, "building_civic", "variants-church", work, scene)
    if "variants-residential" in which:
        variants_figure(area, RESIDENTIAL, "building_residential", "variants-residential", work, scene)
    if "override-nordelec" in which:
        nordelec_figure(area, NORDELEC, work, scene)


if __name__ == "__main__":
    main(sys.argv[1:])
