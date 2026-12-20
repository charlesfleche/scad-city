"""Helpers for generators that invent many props over land-use polygons (forest, farmland, golf, beach...).

`generate()` runs once per 1 km tile file at import time, and a tile only keeps the points it owns. So a generator
must not depend on the tile: positions come from a *global lattice* (cell index -> hashed jitter), which gives the
same points whichever tile file computed them, and `current_clip()` (set by `fetchbuild`) lets it skip the cells
of a huge polygon that lie outside the tile being written.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from .ground import CLEARINGS, rings_to_polygon
from .road import PATHS, WIDTHS

_clip: tuple[float, float, float, float] | None = None
_cache: dict = {}


def set_clip(clip) -> None:
    """(x0, y0, x1, y1) in island meters of the tile being imported, or None (whole data set)."""
    global _clip
    _clip = clip
    _cache.clear()


def current_clip():
    return _clip


def hash01(ci, cj, salt: int = 0):
    """Vectorized hash of integer cell indices -> floats in [0, 1)."""
    ci, cj = np.asarray(ci, dtype=np.int64), np.asarray(cj, dtype=np.int64)
    with np.errstate(over="ignore"):
        h = (ci * 73856093) ^ (cj * 19349663) ^ (np.int64(salt) * 83492791 + 1013904223)
        h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
        h = (h ^ (h >> 16)) * 2246822519 & 0xFFFFFFFF
    return ((h ^ (h >> 15)) & 0xFFFFFF) / float(0x1000000)


def vnoise_arr(x, y, scale: float, salt: int = 0):
    """Smooth value noise in 0..1 (bilinear on a hashed lattice), vectorized."""
    gx, gy = np.asarray(x) / scale, np.asarray(y) / scale
    ix, iy = np.floor(gx).astype(np.int64), np.floor(gy).astype(np.int64)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    v00, v10 = hash01(ix, iy, salt), hash01(ix + 1, iy, salt)
    v01, v11 = hash01(ix, iy + 1, salt), hash01(ix + 1, iy + 1, salt)
    return (v00 * (1 - fx) + v10 * fx) * (1 - fy) + (v01 * (1 - fx) + v11 * fx) * fy


def region(poly, margin: float = 0.0):
    """Bounds (x0, y0, x1, y1) of `poly` cut to the current clip; None when they do not meet."""
    x0, y0, x1, y1 = poly.bounds
    if _clip is not None:
        x0, y0, x1, y1 = max(x0, _clip[0] - margin), max(y0, _clip[1] - margin), min(x1, _clip[2] + margin), min(y1, _clip[3] + margin)
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def lattice(poly, step: float, salt: int = 0, jitter: float = 0.4, avoid=None, max_points: int = 400000):
    """Jittered global lattice points inside `poly` (and outside `avoid`), restricted to the current clip.
    Returns (xs, ys, ci, cj) with the integer cell of each point (for further per-cell hashes)."""
    r = region(poly)
    if r is None:
        return (np.zeros(0),) * 2 + (np.zeros(0, dtype=np.int64),) * 2
    x0, y0, x1, y1 = r
    i0, i1 = math.floor(x0 / step) - 1, math.ceil(x1 / step) + 1
    j0, j1 = math.floor(y0 / step) - 1, math.ceil(y1 / step) + 1
    if (i1 - i0) * (j1 - j0) > max_points:  # absurd step for the polygon: thin it out instead of freezing the import
        step *= math.sqrt((i1 - i0) * (j1 - j0) / max_points)
        i0, i1 = math.floor(x0 / step) - 1, math.ceil(x1 / step) + 1
        j0, j1 = math.floor(y0 / step) - 1, math.ceil(y1 / step) + 1
    ci, cj = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1))
    ci, cj = ci.ravel(), cj.ravel()
    xs = (ci + 0.5 + (hash01(ci, cj, salt) - 0.5) * 2 * jitter) * step
    ys = (cj + 0.5 + (hash01(ci, cj, salt + 1) - 0.5) * 2 * jitter) * step
    keep = (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)
    xs, ys, ci, cj = xs[keep], ys[keep], ci[keep], cj[keep]
    keep = shapely.contains_xy(poly, xs, ys)
    if avoid is not None:
        keep &= ~shapely.contains_xy(avoid, xs, ys)
    return xs[keep], ys[keep], ci[keep], cj[keep]


def ground_polys(shapes_by_asset, classes) -> list:
    """[(Shape, polygon)] of the ground polygons whose landuse is in `classes`, cut to the neighbourhood of the clip."""
    out = []
    for g in shapes_by_asset.get("ground", []):
        if g.kind != "polygon" or g.params.get("landuse") not in classes:
            continue
        poly = rings_to_polygon(g.rings)
        poly = poly if poly.is_valid else poly.buffer(0)
        if poly.is_empty or (_clip is not None and not poly.intersects(box(*_clip))):
            continue
        out.append((g, poly))
    return out


def _near(geom):
    return _clip is None or geom.intersects(box(_clip[0] - 80, _clip[1] - 80, _clip[2] + 80, _clip[3] + 80))


def avoid_geometry(shapes_by_asset, *, roads=True, road_pad=1.5, path_pad=None, buildings=True, building_pad=1.5, clearings=(),
                   water=False, water_pad=0.0, rail=False):
    """Union of what a scatter must keep off: street / path corridors, building footprints, the ground polygons of the
    `clearings` classes, water. None when there is nothing."""
    key = (id(shapes_by_asset), roads, road_pad, path_pad, buildings, building_pad, tuple(sorted(clearings)), water, water_pad, rail)
    if key in _cache:
        return _cache[key]
    geoms = []
    if roads:
        for r in shapes_by_asset.get("road", []):
            if r.kind != "polyline":
                continue
            hw = r.params.get("highway", "")
            w = float(r.params.get("width", WIDTHS.get(hw, PATHS.get(hw, 3.0))))
            try:
                g = LineString(r.rings[0]).buffer(w / 2 + (path_pad if path_pad is not None and hw in PATHS else road_pad))
            except Exception:
                continue
            if _near(g):
                geoms.append(g)
    if rail:
        for r in shapes_by_asset.get("railway", []):
            if r.kind == "polyline":
                try:
                    g = LineString(r.rings[0]).buffer(4.0)
                except Exception:
                    continue
                if _near(g):
                    geoms.append(g)
    if buildings:
        for a, shapes in shapes_by_asset.items():
            if a.startswith("building") or a in ("silo", "stadium", "olympic_tower", "air_building", "greenhouse", "bulk_tank"):
                for s in shapes:
                    if s.kind == "polygon":
                        g = rings_to_polygon(s.rings)
                        g = (g if g.is_valid else g.buffer(0)).buffer(building_pad)
                        if _near(g):
                            geoms.append(g)
    if clearings:
        geoms += [p for _, p in ground_polys(shapes_by_asset, set(clearings))]
    if water:
        for s in shapes_by_asset.get("water", []):
            if s.kind == "polygon":
                g = rings_to_polygon(s.rings)
                g = (g if g.is_valid else g.buffer(0)).buffer(water_pad)
                if _near(g):
                    geoms.append(g)
    out = unary_union(geoms) if geoms else None
    _cache[key] = out
    return out


def dist_to_edge(poly, xs, ys):
    """Distance of each point to the polygon outline (m)."""
    if not len(xs):
        return np.zeros(0)
    return shapely.distance(poly.boundary, shapely.points(xs, ys))


def long_axis_angle(poly) -> float:
    """Direction (degrees, 0..180) of the long side of the minimum rotated rectangle of `poly`."""
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return 0.0
    c = list(r.exterior.coords)
    e = max(((math.dist(c[i], c[i + 1]), c[i], c[i + 1]) for i in range(2)), key=lambda t: t[0])
    return math.degrees(math.atan2(e[2][1] - e[1][1], e[2][0] - e[1][0])) % 180


__all__ = ["set_clip", "current_clip", "lattice", "ground_polys", "avoid_geometry", "hash01", "vnoise_arr", "dist_to_edge",
           "long_axis_angle", "CLEARINGS"]
