"""The island-wide tile grid: one projection and one 1 km grid shared by every area.

Every area (psc, psc-full, montreal) uses the same origin, so a tile has the same name and
the same coordinates whichever area it is built for. Tile (i, j) covers
x in [i*SIZE, (i+1)*SIZE) and y in [j*SIZE, (j+1)*SIZE), in meters east/north of ORIGIN.
A tile prim is an Xform translated to its south-west corner; its geometry is local to it.
"""

from __future__ import annotations

import math
import re

from .geo import Projection

# The island-wide origin, on Mont-Royal about 440 m south-south-east of the summit (kept: tile names depend on it).
ORIGIN_LAT = 45.5048
ORIGIN_LON = -73.5874
SIZE = 1000.0  # tile edge, meters

# Island of Montreal (south, west, north, east), with a margin.
ISLAND_BBOX = (45.40, -73.98, 45.71, -73.47)

_NAME_RE = re.compile(r"^t_e([pm])(\d+)_n([pm])(\d+)$")


def projection() -> Projection:
    return Projection(ORIGIN_LAT, ORIGIN_LON)


def tile_of(x: float, y: float) -> tuple[int, int]:
    """The tile index that contains local point (x, y)."""
    return (math.floor(x / SIZE), math.floor(y / SIZE))


def _signed(v: int) -> str:
    return f"{'p' if v >= 0 else 'm'}{abs(v):02d}"


def tile_name(i: int, j: int) -> str:
    """Prim-safe tile name: t_ep03_nm12 is 3 km east, 12 km south of the origin."""
    return f"t_e{_signed(i)}_n{_signed(j)}"


def parse_tile_name(name: str) -> tuple[int, int]:
    m = _NAME_RE.match(name)
    if not m:
        raise ValueError(f"not a tile name: {name!r}")
    i = int(m.group(2)) * (1 if m.group(1) == "p" else -1)
    j = int(m.group(4)) * (1 if m.group(3) == "p" else -1)
    return (i, j)


def tile_origin(i: int, j: int) -> tuple[float, float]:
    """South-west corner of a tile, in island meters (the tile Xform's translation)."""
    return (i * SIZE, j * SIZE)


def tile_bounds(i: int, j: int) -> tuple[float, float, float, float]:
    """(minx, miny, maxx, maxy) in island meters."""
    x0, y0 = tile_origin(i, j)
    return (x0, y0, x0 + SIZE, y0 + SIZE)


def tile_bbox_latlon(i: int, j: int, margin: float = 0.0) -> tuple[float, float, float, float]:
    """(south, west, north, east) of a tile, grown by `margin` meters."""
    p = projection()
    minx, miny, maxx, maxy = tile_bounds(i, j)
    s, w = p.to_latlon(minx - margin, miny - margin)
    n, e = p.to_latlon(maxx + margin, maxy + margin)
    return (s, w, n, e)


def tiles_in_bbox(bbox: tuple[float, float, float, float]) -> list[tuple[int, int]]:
    """Every tile that overlaps a (south, west, north, east) bbox."""
    p = projection()
    s, w, n, e = bbox
    x0, y0 = p.to_local(s, w)
    x1, y1 = p.to_local(n, e)
    i0, j0 = tile_of(x0, y0)
    i1, j1 = tile_of(x1, y1)
    return [(i, j) for j in range(j0, j1 + 1) for i in range(i0, i1 + 1)]


# ---- USD paths: /World/tiles/<tile>/<layer>/<osm id> ----------------------------------------------
TILES_ROOT = "/World/tiles"


def tile_prim_path(name: str) -> str:
    return f"{TILES_ROOT}/{name}"


def tile_in_path(path: str) -> str | None:
    """The tile name of a prim path under /World/tiles/<tile>/..., else None."""
    parts = str(path).split("/")
    if len(parts) >= 4 and parts[1] == "World" and parts[2] == "tiles" and _NAME_RE.match(parts[3]):
        return parts[3]
    return None


def origin_of_name(name: str) -> tuple[float, float]:
    return tile_origin(*parse_tile_name(name))


def tile_name_of(x: float, y: float) -> str:
    """Name of the tile that contains island point (x, y)."""
    return tile_name(*tile_of(x, y))
