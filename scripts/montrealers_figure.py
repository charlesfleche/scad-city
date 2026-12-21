"""docs/images/montrealers-in-situ.png: close-ups of the Montreal critters in the showcase tiles of the built island.

    uv run python scripts/montrealers_figure.py            # renders the panels (scripts/shot.py) and the figure
    uv run python scripts/montrealers_figure.py --no-render  # only re-assemble from build/montreal/shots/mtl_*.png

Needs the showcase tiles of `montreal.ninja`. Panels: name -> (caption, eye x,y,dz, target x,y,dz, focal, tiles); island meters.
The figure is 2 x 3 panels, 1200 px wide, palette-quantized like the other README figures.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "build" / "montreal" / "shots"
OUT = ROOT / "docs" / "images" / "montrealers-in-situ.png"

PANELS = {
    "outremont": ("Outremont: Hasidic families on the sidewalk", (-1960, 2455, 6), (-1975, 2447, 1.5), 40, ["t_em02_np01", "t_em02_np02"]),
    "plateau": ("Plateau: marinière, beret and baguette", (104, 2597, 8), (85, 2608, 1.4), 40, ["t_ep00_np01", "t_ep00_np02"]),
    "tamtams": ("Tam-Tams: the drum circle at the foot of Mont-Royal", (155, 1018, 10), (129, 1040, 1), 45, ["t_ep00_np01"]),
    "oldmtl": ("Old Montreal: tourists and a calèche", (2622, 355, 8), (2597, 368, 1.5), 45, ["t_ep02_np00", "t_ep02_nm01"]),
    "b7": ("Bâtiment 7: hippies and punks", (2823, -2690, 4), (2812, -2674, 1.6), 40, ["t_ep02_nm03", "t_ep02_nm04"]),
    "bikes": ("Cyclists, an STM bus and a truck", (735, 1870, 14), (712, 1884, 1), 45, ["t_ep00_np01", "t_ep00_np02"]),
}
W, GAP, BAR = 1200, 8, 26


def render(name: str, spec) -> Path:
    _, eye, target, focal, tiles = spec
    sh = lambda p: ",".join(str(v) for v in p)  # noqa: E731
    subprocess.run([sys.executable, str(ROOT / "scripts" / "shot.py"), "montreal", f"mtl_{name}", f"--eye={sh(eye)}", f"--target={sh(target)}",
                    "--focal", str(focal), "-w", "1100", "--tiles", ",".join(tiles)], check=True, cwd=ROOT)
    return SHOTS / f"mtl_{name}.png"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--only", help="comma separated panel names to re-render")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else set(PANELS)
    pw = (W - GAP) // 2
    ph = round(pw * 9 / 16)
    cols, rows = 2, (len(PANELS) + 1) // 2
    img = Image.new("RGB", (W, rows * (ph + BAR + GAP)), "#ffffff")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    for i, (name, spec) in enumerate(PANELS.items()):
        png = SHOTS / f"mtl_{name}.png"
        if not a.no_render and name in only:
            png = render(name, spec)
        x, y = (i % cols) * (pw + GAP), (i // cols) * (ph + BAR + GAP)
        img.paste(Image.open(png).convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS), (x, y))
        d.text((x + pw / 2, y + ph + BAR / 2), spec[0], fill="#222", font=font, anchor="mm")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG).save(OUT, optimize=True)
    print(f"{OUT.relative_to(ROOT)}: {img.width}x{img.height}, {OUT.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
