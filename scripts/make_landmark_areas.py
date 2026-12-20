"""Create the small landmark test areas (oldport, village, mileend, parkave) from the island tile files.

    uv run python scripts/make_landmark_areas.py [area ...]

For each area: link the island tiles it needs from build/osm/montreal/<tile>.json into build/osm/<area>/, `scad-city import`
them (scenes/<area>/osm.usda + osm/<tile>.usdc) and cut the area out with a keep polygon in its selection layer. Then
`uvx ninja -f <area>.ninja` builds it into build/<area>/. The hand-placed landmarks (scenes/placements.usda) in its tiles come along."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

from scad_city import grid

P = grid.projection()
# area -> polygon in island meters
def rect(cx, cy, hx, hy):
    return [(cx - hx, cy - hy), (cx + hx, cy - hy), (cx + hx, cy + hy), (cx - hx, cy + hy)]


def strip(a, b, half, pad):
    """Rectangle around the segment a-b (half width `half`, `pad` beyond the ends)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    d, n = (dx / L, dy / L), (-dy / L, dx / L)
    a2, b2 = (a[0] - d[0] * pad, a[1] - d[1] * pad), (b[0] + d[0] * pad, b[1] + d[1] * pad)
    return [(a2[0] + n[0] * half, a2[1] + n[1] * half), (a2[0] - n[0] * half, a2[1] - n[1] * half),
            (b2[0] - n[0] * half, b2[1] - n[1] * half), (b2[0] + n[0] * half, b2[1] + n[1] * half)]


AREAS = {
    "oldport": rect(2760, -1330, 480, 420),                      # Five Roses + the Lachine Canal mouth + Old Port edge
    "village": strip((2160, 1095), (2730, 1975), 190, 60),       # Sainte-Catherine Est, Berri -> Papineau
    "mileend": rect(-849, 2370, 320, 320),                       # the Peck building, boulevard Saint-Laurent
    "parkave": rect(203, 1101, 330, 330),                        # Cartier monument, Jeanne-Mance park, Tam-Tams
}


def main(names):
    for name in names or AREAS:
        poly = AREAS[name]
        ll = [P.to_latlon(x, y) for x, y in poly]
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        tiles = grid.tiles_in_bbox((min(P.to_latlon(min(xs), min(ys))[0], P.to_latlon(max(xs), max(ys))[0]),
                                    min(P.to_latlon(min(xs), min(ys))[1], P.to_latlon(max(xs), max(ys))[1]),
                                    max(P.to_latlon(min(xs), min(ys))[0], P.to_latlon(max(xs), max(ys))[0]),
                                    max(P.to_latlon(min(xs), min(ys))[1], P.to_latlon(max(xs), max(ys))[1])))
        folder = Path(f"build/osm/{name}")
        folder.mkdir(parents=True, exist_ok=True)
        for f in folder.glob("t_*.json"):
            f.unlink()
        for i, j in tiles:
            src = Path(f"build/osm/montreal/{grid.tile_name(i, j)}.json").resolve()
            if src.exists():
                os.symlink(src, folder / src.name)
        subprocess.run(["uv", "run", "scad-city", "import", "--area", name], check=True)
        kp = " ".join(f"{la:.5f},{lo:.5f}" for la, lo in ll)
        subprocess.run(["uv", "run", "scad-city", "select", "--area", name, "--keep-polygon", kp], check=True)
        Path(f"{name}.ninja").write_text(f"# `uvx ninja -f {name}.ninja` builds the {name} landmark area into build/{name}/.\narea = {name}\ninclude area.ninja\n")


if __name__ == "__main__":
    main(sys.argv[1:])
