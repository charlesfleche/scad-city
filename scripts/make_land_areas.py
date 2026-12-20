"""Create the land-use test areas (yul, golf, farm, port, shore) from the island tile files.

    uv run python scripts/make_land_areas.py [area ...]

Like `make_landmark_areas.py`: links the island tiles an area needs from build/osm/montreal/<tile>.json into build/osm/<area>/,
`scad-city import`s them and cuts the area out with a keep polygon. Then `uvx ninja -f <area>.ninja` builds it into build/<area>/.
  yul   YUL airport: the terminal apron, runway 06R/24L, hangars (4 tiles)
  golf  Elm Ridge Country Club, Ile Bizard: fairways, greens, bunkers (4 tiles)
  farm  Sainte-Anne-de-Bellevue: farmland, orchards, greenhouses (2 tiles)
  port  Port of Montreal, Viau / Racine terminals, tank farm, rail yard and the river (4 tiles + the tile owning the St Lawrence)
  shore Marinas and piers on the north-east shore (Pointe-aux-Trembles area): pontoons, moored boats, reeds
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from scad_city import grid

P = grid.projection()


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


AREAS = {  # area -> (polygon in island meters, extra tile names)
    "yul": (rect(-12990, -5490, -11010, -4010), []),
    "golf": (rect(-26600, -2600, -25400, -1400), []),
    "farm": (rect(-27900, -10900, -26100, -10100), []),
    "port": (rect(4300, 5000, 5500, 6500), ["t_ep08_np22"]),
    "shore": (rect(5100, 3250, 5900, 4150), ["t_ep08_np22"]),  # marinas, piers and pontoons with moored boats
}


def main(names):
    for name in names or AREAS:
        poly, extra = AREAS[name]
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        tiles = {(i, j) for i in range(grid.tile_of(min(xs), 0)[0], grid.tile_of(max(xs), 0)[0] + 1)
                 for j in range(grid.tile_of(0, min(ys))[1], grid.tile_of(0, max(ys))[1] + 1)}
        folder = Path(f"build/osm/{name}")
        folder.mkdir(parents=True, exist_ok=True)
        for f in folder.glob("t_*.json"):
            f.unlink()
        for t in [grid.tile_name(i, j) for i, j in sorted(tiles)] + extra:
            src = Path(f"build/osm/montreal/{t}.json").resolve()
            if src.exists():
                os.symlink(src, folder / src.name)
        subprocess.run(["uv", "run", "scad-city", "import", "--area", name], check=True)
        kp = " ".join(f"{la:.5f},{lo:.5f}" for la, lo in (P.to_latlon(x, y) for x, y in poly))
        subprocess.run(["uv", "run", "scad-city", "select", "--area", name, "--keep-polygon", kp], check=True)
        Path(f"{name}.ninja").write_text(f"# `uvx ninja -f {name}.ninja` builds the {name} land-use test area into build/{name}/ (see scripts/make_land_areas.py).\narea = {name}\ninclude area.ninja\n")


if __name__ == "__main__":
    main(sys.argv[1:])
