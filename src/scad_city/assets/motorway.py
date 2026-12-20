"""Motorways and trunk roads at grade (called by `road.Road`): asphalt on a lighter shoulder, lane dashes, edge lines,
a Jersey barrier along the left edge of every one-way carriageway (the median OSM does not draw) and a concrete
retaining parapet where the road runs in a cutting. Everything is flat or low, so the parts are draped like roads.
Elevated carriageways are `bridge.py`.
"""

from __future__ import annotations

import shapely
from shapely.geometry import LineString
from shapely.ops import substring, unary_union

from ..mesh import flat_parts
from ..palette import hex_color
from ..trim import extrude_geom_nb
from .base import Part

CLASSES = {"motorway", "trunk", "motorway_link", "trunk_link"}
LANE = 3.6
SHOULDER_L, SHOULDER_R = 1.0, 2.8  # left (median side) and right shoulder of a one-way carriageway
ASPHALT = "#5f6168"
SHOULDER = "#8e9096"
CONCRETE = "#c4c2ba"
WHITE = "#f6f4ea"
YELLOW = "#e9c63e"
Z_SHOULDER, Z_ASPHALT, Z_MARK = 0.06, 0.10, 0.12
DASH, GAP = 3.0, 9.0


def lanes_of(tags) -> int:
    """Lanes of one carriageway (OSM `lanes` is the total for a two-way road)."""
    n = int(tags["lanes"]) if str(tags.get("lanes", "")).isdigit() else 0
    oneway = tags.get("oneway") in ("yes", "true", "1", "-1")
    link = str(tags.get("highway", "")).endswith("_link")
    if n == 0:
        return 1 if link else (2 if oneway else 4)
    return n if oneway or link else max(1, n)


def width_of(tags) -> float:
    """Total width: lanes + both shoulders."""
    return lanes_of(tags) * LANE + SHOULDER_L + SHOULDER_R


def edge_line(line, off: float):
    """The line shifted `off` m to its left (negative: right); None if degenerate."""
    try:
        o = line.offset_curve(off)
    except Exception:
        return None
    if o.is_empty:
        return None
    if o.geom_type == "MultiLineString":
        o = max(o.geoms, key=lambda g: g.length)
    return o if o.geom_type == "LineString" and o.length > 0.5 else None


def dashes(curve, on: float = DASH, off: float = GAP, w: float = 0.16):
    """Dash polygons along a curve."""
    out, t = [], on / 2
    while t + on < curve.length:
        seg = substring(curve, t, t + on)
        if seg.geom_type == "LineString" and seg.length > 0.5:
            out.append(seg.buffer(w / 2, cap_style=2, quad_segs=1))
        t += on + off
    return out


def stripe(curve, w: float = 0.2):
    return curve.buffer(w / 2, cap_style=2, quad_segs=1, join_style=2)


def build(items, ext, terrain: bool, field=None):
    """`items`: [(LineString (tile-local), width, lanes, oneway, cut, link)]. Returns draped parts (field None) or
    parts in final coordinates on a deck `field` (see bridge.py: `markings`)."""
    asphalt, shoulders, white, yellow, barriers, walls = [], [], [], [], [], []
    for line, w, lanes, oneway, cut, link in items:
        asphalt_w = lanes * LANE if oneway or link else w - 2.0
        shoulders.append(line.buffer(w / 2, cap_style=2, join_style=1, quad_segs=2))
        asphalt.append(line.buffer(asphalt_w / 2, cap_style=2, join_style=1, quad_segs=2))
        half = asphalt_w / 2
        for sgn in (1, -1):  # edge lines
            c = edge_line(line, sgn * (half - 0.35))
            if c is not None:
                (yellow if (sgn > 0 and oneway and not link) else white).append(stripe(c, 0.2))
        for k in range(1, max(lanes, 1)):
            off = -half + asphalt_w * k / lanes
            if not (oneway or link) and k == lanes // 2:
                yellow.append(stripe(line, 0.2))
                continue
            c = edge_line(line, off) if abs(off) > 0.01 else line
            if c is not None:
                white.extend(dashes(c))
        if oneway and not link:  # Jersey barrier on the median side
            c = edge_line(line, half + 0.45)
            if c is not None:
                barriers.append(c.buffer(0.3, cap_style=2, quad_segs=1, join_style=2))
        elif not oneway and not link:
            barriers.append(line.buffer(0.3, cap_style=2, quad_segs=1, join_style=2))
        if cut:  # retaining parapets of a trench
            for sgn in (1, -1):
                c = edge_line(line, sgn * (w / 2 + 0.15))
                if c is not None:
                    walls.append(c.buffer(0.3, cap_style=2, quad_segs=1, join_style=2))
    return geometry_parts(shoulders, asphalt, white, yellow, barriers, walls, ext, terrain)


def _prep(geom, ext, terrain):
    if geom is None or geom.is_empty:
        return None
    geom = geom.intersection(ext).buffer(0).simplify(0.06)
    if geom.is_empty:
        return None
    return shapely.segmentize(geom, 6.0) if terrain else geom


def geometry_parts(shoulders, asphalt, white, yellow, barriers, walls, ext, terrain) -> list[Part]:
    parts: list[Part] = []
    sh = unary_union(shoulders) if shoulders else None
    asp = unary_union(asphalt) if asphalt else None
    if sh is None:
        return parts
    mk = unary_union(white) if white else None
    ye = unary_union(yellow) if yellow else None
    bar = unary_union(barriers) if barriers else None
    wal = unary_union(walls) if walls else None
    for geom, z, col in ((sh, Z_SHOULDER, SHOULDER), (asp, Z_ASPHALT, ASPHALT), (mk, Z_MARK, WHITE), (ye, Z_MARK, YELLOW)):
        g = _prep(geom, ext, terrain)
        if g is not None:
            parts += flat_parts(g, z, hex_color(col))
    for geom, h in ((bar, 0.85), (wal, 0.9)):
        g = _prep(geom, ext, terrain)
        if g is not None:
            parts += [Part(s, hex_color(CONCRETE)) for s in extrude_geom_nb(g, Z_ASPHALT, Z_ASPHALT + h)]
    return parts
