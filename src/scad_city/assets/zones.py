"""Neighbourhood zones for the Montreal critters: polygons and anchor points from `data/montreal_zones.json`
(hand-drawn lat/lon, documented there), converted to island meters, plus scatter helpers shared by the
critter generators (cyclists, buskers, Hasidic families, Plateau French, hippies and punks, tourists).
Every helper is deterministic given the rng."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from .. import grid
from .life_util import LifeContext

DATA = Path(__file__).resolve().parent.parent / "data" / "montreal_zones.json"


@lru_cache(maxsize=1)
def _raw() -> dict:
    return json.loads(DATA.read_text())


@lru_cache(maxsize=None)
def zone(name: str) -> Polygon:
    """Zone polygon in island meters."""
    p = grid.projection()
    z = _raw()["zones"][name]
    if "circle" in z:
        lat, lon, r = z["circle"]
        x, y = p.to_local(lat, lon)
        return Point(x, y).buffer(r, quad_segs=12)
    return Polygon([p.to_local(la, lo) for la, lo in z["poly"]])


@lru_cache(maxsize=None)
def anchor(name: str) -> tuple[float, float]:
    """Anchor point in island meters."""
    la, lo = _raw()["anchors"][name]["latlon"]
    return grid.projection().to_local(la, lo)


def water_union(by_asset: dict):
    polys = []
    for s in by_asset.get("water", []):
        if s.kind == "polygon" and len(s.rings[0]) > 2:
            try:
                polys.append(Polygon(s.rings[0], s.rings[1:]).buffer(0.5))
            except Exception:
                pass
    return unary_union(polys) if polys else Polygon()


class Free:
    """Where a person may stand on open ground: not in a building, not on a carriageway, not in water."""

    def __init__(self, ctx: LifeContext, by_asset: dict):
        self.ctx = ctx
        bad = [ctx.building_union.buffer(0.6), ctx.road_union, water_union(by_asset)]
        self.bad = unary_union([b for b in bad if not b.is_empty]) if any(not b.is_empty for b in bad) else Polygon()
        self.ok = self.bad.is_empty

    def __call__(self, x: float, y: float) -> bool:
        if self.ok:
            return True
        return not self.bad.contains(Point(x, y))


def scatter(poly: Polygon, free, rng, n: int, tries: int = 40, min_dist: float = 0.0, taken=None):
    """Up to n random free points inside `poly` (and at least `min_dist` from `taken`)."""
    out = []
    if poly.is_empty:
        return out
    x0, y0, x1, y1 = poly.bounds
    taken = taken if taken is not None else []
    for _ in range(n):
        for _ in range(tries):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if poly.contains(Point(x, y)) and free(x, y) and all(math.hypot(x - a, y - b) >= min_dist for a, b in taken + out):
                out.append((x, y))
                break
    return out


def facing(dx: float, dy: float) -> float:
    return round(math.degrees(math.atan2(-dx, dy)) % 360, 1)
