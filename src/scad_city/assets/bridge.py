"""Elevated roads and rails: viaducts and river bridges (called by `road.Road` and `railway.Railway` on the terrain).

A deck is a slab whose height is a smooth *lift field* over the terrain: terrain (smoothed, and never below the shore
level over water) + `H` x smoothstep(distance to the nearest ground contact / ramp length). The ground contacts are the
ends of a chain of elevated ways that do not meet another elevated way, so a viaduct climbs from the street (4.5 % grade)
and stays level over the water; one field per chain makes the pieces meet. `prepare` computes that per chain from the
whole (unclipped) ways at plan time and stores it in the shape params (`path`, `H`, `grounds`, `wspans`, `piers`), so
every tile that clips a bridge builds the same deck, piers and trusses (members belong to the tile that holds their middle).

Structures (param `structure`): girder (default), box (a deeper box girder), truss, cantilever (a through truss that is
deepest over the piers: Jacques-Cartier), arch, cable (cable-stayed: Champlain). They apply to the part of the deck over
water; piers stand in the water on the river bed.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .. import ground_ctx
from ..mesh import Model, Raw, V3
from ..palette import hex_color
from . import motorway as mw
from .base import Part
from .ground import rings_to_polygon

SLOPE = 0.045  # ramp grade
DECK_TOP = 0.10
LIFT = ground_ctx.LIFT
CONCRETE = "#b9b5aa"
CONCRETE_DARK = "#9d998f"
WALK = "#d6cbb4"
ASPHALT = "#6e7078"
STEEL = "#97a3b2"
GREEN = "#4f8a5f"
RAIL_BED = "#9a9284"
RAIL = "#3b3b44"
RAILING = "#6d7076"
DECK_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "motorway_link", "trunk_link",
                "primary_link", "secondary_link", "tertiary_link"}
PATH_CLASSES = {"footway", "path", "pedestrian", "cycleway", "track", "steps"}
STRUCTURES = ["girder", "box", "truss", "cantilever", "arch", "cable"]
# name -> (structure, clearance over the water in m, hex color); matched on the lower-cased `name`
NAMED = {"jacques-cartier": ("cantilever", 34.0, GREEN), "champlain": ("cable", 30.0, "#e8ebee"),
         "honoré-mercier": ("arch", 26.0, "#8f9aa8"), "honore-mercier": ("arch", 26.0, "#8f9aa8"),
         "victoria": ("truss", 14.0, "#6f655d"), "concorde": ("arch", 14.0, "#c9c5ba"),
         "lafontaine": ("box", 20.0, CONCRETE)}
SPAN = {"girder": 34.0, "box": 46.0, "truss": 96.0, "cantilever": 120.0, "arch": 84.0, "cable": 130.0}


def named(name: str):
    n = (name or "").lower()
    return next((v for k, v in NAMED.items() if k in n), None)


def wants_deck(p: dict) -> bool:
    """Is this road shape drawn as an elevated deck (needs the terrain)?"""
    return bool(p.get("bridge")) and (p.get("highway") in DECK_CLASSES or p.get("highway") in PATH_CLASSES
                                      or p.get("highway") == "rail") and p.get("footway") != "crossing"


def elevated(tags) -> bool:
    layer = str(tags.get("layer", ""))
    return (tags.get("bridge") not in (None, "", "no") and tags.get("tunnel") in (None, "", "no")) or (
        layer.lstrip("+").isdigit() and int(layer) > 0 and tags.get("highway") in ("motorway", "trunk", "motorway_link", "trunk_link"))


def structure_of(tags) -> str:
    nm = named(tags.get("name", ""))
    if nm:
        return nm[0]
    return {"arch": "arch", "truss": "truss", "cable-stayed": "cable", "suspension": "cable", "box": "box",
            "cantilever": "cantilever"}.get(tags.get("bridge:structure", ""), "")


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---- plan time: chains, ground contacts, water spans ----------------------------------------------------------------
def prepare(shapes, water_shapes, rail: bool = False):
    """Fill the deck params of every deck shape (see the module doc). `shapes`: Shapes of the type (island meters)."""
    items = []
    for s in shapes:
        if s.kind == "polyline" and wants_deck(s.params) and len(s.rings[0]) > 1:
            line = LineString(s.rings[0])
            if line.length > 2.0:
                items.append((s, line))
    if not items:
        return
    polys = []
    for w in water_shapes:
        if w.kind == "polygon":
            g = rings_to_polygon(w.rings)
            polys.append(g if g.is_valid else g.buffer(0))
    water = unary_union(polys) if polys else None
    lines = [l for _, l in items]
    tree = STRtree(lines)
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ends: list[list] = [[] for _ in items]  # per item: (end index 0/1, point, is_ground)
    for i, l in enumerate(lines):
        for e, c in enumerate((l.coords[0], l.coords[-1])):
            p = Point(c)
            near = [j for j in tree.query(p.buffer(1.5)) if j != i and lines[j].distance(p) < 1.0]
            for j in near:
                parent[find(j)] = find(i)
            ends[i].append((e, c, not near))
    is_path = [it[0].params.get("highway") in PATH_CLASSES for it in items]
    for i, l in enumerate(lines):  # a footway / cycleway running along a road deck belongs to its chain
        if is_path[i]:
            for j in tree.query(l.buffer(10.0)):
                if not is_path[j] and l.distance(lines[j]) < 10.0:
                    parent[find(j)] = find(i)
    own_h, spans = [], []
    for (s, l) in items:
        p = s.params
        layer = int(p.get("layer") or 1) if str(p.get("layer", "")).lstrip("-").isdigit() else 1
        h = min(5.4 + 1.5 * max(0, layer - 1), 14.0)
        sp = []
        if water is not None and l.intersects(water):
            cut = l.intersection(water)
            for sub in getattr(cut, "geoms", [cut]):
                if sub.geom_type == "LineString" and sub.length > 3.0:
                    a, b = sorted((l.project(Point(sub.coords[0])), l.project(Point(sub.coords[-1]))))
                    sp.append([round(a, 1), round(b, 1)])
        if sp:
            h = max(h, min(16.0, 4.5 + 0.025 * max(b - a for a, b in sp)))
        nm = named(p.get("name", ""))
        if nm and sp:
            h = nm[1]
        own_h.append(h)
        spans.append(sp)
    chains: dict[int, list[int]] = {}
    for i in range(len(items)):
        chains.setdefault(find(i), []).append(i)
    claimed: set = set()
    for members in chains.values():
        h = max(own_h[i] for i in members)
        ramp = h / SLOPE
        roads = [i for i in members if not is_path[i]]
        grounds = [c for i in (roads or members) for e, c, g in ends[i] if g]
        for i in members:
            s, l = items[i]
            near = [[round(x, 1), round(y, 1)] for x, y in grounds if l.distance(Point(x, y)) < ramp + 40.0][:16]
            joint = []  # ends that join another elevated way: one pier there (claimed once per place)
            for e, c, g in ends[i]:
                key = (round(c[0] / 3.0), round(c[1] / 3.0))
                if not g and key not in claimed:
                    claimed.add(key)
                    joint.append(round(l.length if e else 0.0, 1))
            s.params.update(path=[[round(x, 1), round(y, 1)] for x, y in l.coords], H=round(h, 1), grounds=near,
                            wspans=spans[i], piers=joint, ground_ends=[g for _, _, g in ends[i]])


# ---- the lift field --------------------------------------------------------------------------------------------------
class Lift:
    """Deck height field of one chain (tile-local coordinates)."""

    def __init__(self, h: float, grounds, bodies):
        self.h, self.ramp = h, max(h / SLOPE, 1.0)
        self.grounds = np.asarray(grounds, float).reshape(-1, 2)
        self.bodies = bodies  # [(Polygon, shore level)]

    def base(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        r = 10.0
        acc = ground_ctx.height(x, y) * 1.0
        for dx, dy in ((r, 0), (-r, 0), (0, r), (0, -r), (r, r), (-r, -r), (r, -r), (-r, r)):
            acc = acc + ground_ctx.height(x + dx, y + dy)
        h = acc / 9.0
        for poly, lv in self.bodies:
            m = shapely.contains_xy(poly.buffer(2.0), x, y)
            if m.any():
                h = np.where(m, np.maximum(h, lv), h)
        return h

    def z(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        if len(self.grounds):
            d = np.min(np.hypot(x[..., None] - self.grounds[:, 0], y[..., None] - self.grounds[:, 1]), axis=-1)
        else:
            d = np.full(x.shape, 1e9)
        return self.base(x, y) + self.h * _smooth(d / self.ramp)

    def top(self, x, y, up: float = 0.0):
        return self.z(x, y) + up + LIFT


# ---- meshes in final coordinates ------------------------------------------------------------------------------------
def _tris(g):
    pts, tris = [], []
    for t in shapely.constrained_delaunay_triangles(g).geoms:
        c = list(t.exterior.coords)[:3]
        ar = (c[1][0] - c[0][0]) * (c[2][1] - c[0][1]) - (c[2][0] - c[0][0]) * (c[1][1] - c[0][1])
        if abs(ar) < 1e-6:
            continue
        if ar < 0:
            c = c[::-1]
        k = len(pts)
        pts += [(x, y, 0.0) for x, y in c]
        tris.append((k, k + 1, k + 2))
    return np.array(pts), np.array(tris, dtype=np.int64)


def _polys(geom):
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type == "Polygon" and not g.is_empty and g.area > 1e-3:
            yield orient(g, 1.0)


def slab(geom, field: Lift, z_top: float, thick: float, top_color, side_color, under: bool = True, edge: float = 8.0):
    """A deck slab of `geom`: top at field + z_top, `thick` thick, with edge walls and (coarse) underside."""
    top, side = Raw(), Raw()
    if geom is None or geom.is_empty:
        return []
    for g in _polys(geom):
        p, t = _tris(g)
        if not len(t):
            continue
        for fine, lim, out, zoff, flip in ((True, 12.0, top, 0.0, False), (under, 30.0, side, -thick, True)):
            if not fine:
                continue
            pp, tt = ground_ctx.refine(p, t, lim)
            pp = pp.copy()
            pp[:, 2] = field.z(pp[:, 0], pp[:, 1]) + z_top + zoff + LIFT
            o = len(out.v)
            out.v += [V3(*q) for q in pp]
            out.t += [(int(c) + o, int(b) + o, int(a) + o) if flip else (int(a) + o, int(b) + o, int(c) + o) for a, b, c in tt]
        for ring in [g.exterior, *g.interiors]:
            pts = np.asarray(ring.coords)
            for a, b in zip(pts[:-1], pts[1:]):
                n = max(1, int(math.ceil(math.dist(a, b) / edge)))
                xs, ys = np.linspace(a[0], b[0], n + 1), np.linspace(a[1], b[1], n + 1)
                zs = field.z(xs, ys) + z_top + LIFT
                for i in range(n):
                    side.poly([(xs[i], ys[i], zs[i] - thick), (xs[i + 1], ys[i + 1], zs[i + 1] - thick),
                               (xs[i + 1], ys[i + 1], zs[i + 1]), (xs[i], ys[i], zs[i])])
    out = []
    if top.t:
        out.append(Part(top, hex_color(top_color), fixed=True))
    if side.t:
        out.append(Part(side, hex_color(side_color), fixed=True))
    return out


def flat_on(geom, field: Lift, z: float, color):
    """Up-facing decal of `geom` at field + z."""
    r = Raw()
    if geom is None or geom.is_empty:
        return []
    for g in _polys(geom):
        p, t = _tris(g)
        if not len(t):
            continue
        pp, tt = ground_ctx.refine(p, t, 12.0)
        pp = pp.copy()
        pp[:, 2] = field.z(pp[:, 0], pp[:, 1]) + z + LIFT
        o = len(r.v)
        r.v += [V3(*q) for q in pp]
        r.t += [(int(a) + o, int(b) + o, int(c) + o) for a, b, c in tt]
    return [Part(r, hex_color(color), fixed=True)] if r.t else []


# ---- building one deck ------------------------------------------------------------------------------------------------
class Item:
    """A deck shape in tile-local coordinates."""

    def __init__(self, sh, ox, oy, bodies, rail=False):
        p = sh["params"]
        self.p, self.rail = p, rail
        ring = sh["rings"][0]
        self.line = LineString(ring)  # the clipped piece (what is drawn)
        if p.get("path"):
            self.path = LineString([(x - ox, y - oy) for x, y in p["path"]])
        else:
            self.path = self.line
        grounds = [(x - ox, y - oy) for x, y in p.get("grounds", [])]
        if "path" not in p:
            grounds = [self.line.coords[0], self.line.coords[-1]]
        self.field = Lift(float(p.get("H", 5.4)), grounds, bodies)
        self.spans = [tuple(s) for s in p.get("wspans", [])]
        hw = p.get("highway", "primary")
        self.motor = hw in mw.CLASSES
        self.is_path = hw in PATH_CLASSES
        self.w = float(p.get("width", 4.4 if rail else 8.0))
        self.walk = 0.0 if (rail or self.motor or self.is_path) else 1.9
        self.width = self.w + 2 * self.walk
        structure = p.get("structure") or ""
        nm = named(p.get("name", ""))
        self.color = nm[2] if nm else STEEL
        if not structure and self.spans and max(b - a for a, b in self.spans) > 260:
            structure = "box"
        self.structure = structure if structure in STRUCTURES else "girder"
        self.thick = (1.9 if self.structure == "box" else 1.5) if self.motor else (1.0 if rail else 0.5 if self.is_path else 0.9)

    def pt(self, s):
        c = self.path.interpolate(max(0.0, min(self.path.length, s)))
        a, b = self.path.interpolate(max(0.0, s - 0.5)), self.path.interpolate(min(self.path.length, s + 0.5))
        dx, dy = b.x - a.x, b.y - a.y
        ln = math.hypot(dx, dy) or 1.0
        return c.x, c.y, dx / ln, dy / ln


def stations(it: Item):
    """[(s, big)] along the whole path: where piers stand."""
    L = it.path.length
    out = []
    span_sp = SPAN[it.structure]
    sp = SPAN["box" if it.motor else "girder"] if not it.rail else 28.0
    covered = []
    for a, b in it.spans:
        if b - a > 60 and it.structure in ("truss", "cantilever", "arch", "cable"):
            n = max(1, round((b - a) / span_sp))
            out += [(a + (b - a) * k / n, True) for k in range(n + 1)]
            covered.append((a, b))
        elif b - a > 20:
            n = max(1, round((b - a) / sp))
            out += [(a + (b - a) * k / n, True) for k in range(n + 1)]
            covered.append((a, b))
    joints = list(it.p.get("piers", []))
    k = 1
    while k * sp < L:
        s = k * sp
        k += 1
        if any(a - 4 <= s <= b + 4 for a, b in covered) or any(abs(s - j) < sp * 0.5 for j in joints) \
                or s < sp * 0.5 or L - s < sp * 0.5:
            continue
        out.append((s, False))
    out += [(j, False) for j in joints]
    return out


def _obox(m, color, cx, cy, hx, hy, z0, z1, dx, dy, taper=1.0):
    """Box centred at (cx, cy), half-lengths hx along (dx, dy) and hy across, from z0 to z1."""
    nx, ny = -dy, dx
    lo = [(cx + dx * a * hx + nx * b * hy, cy + dy * a * hx + ny * b * hy, z0) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    hi = [(cx + dx * a * hx * taper + nx * b * hy * taper, cy + dy * a * hx * taper + ny * b * hy * taper, z1)
          for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    m.solid(color, lo + hi, [[4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])


def piers(it: Item, m: Model, ext):
    for s, big in stations(it):
        x, y, dx, dy = it.pt(s)
        if not ext.contains(Point(x, y)):
            continue
        base = float(it.field.base(x, y)) if not big else float(ground_ctx.height(x, y))
        zdeck = float(it.field.z(x, y)) + DECK_TOP + LIFT - it.thick
        floor = float(ground_ctx.height(x, y)) - 0.8
        if zdeck - floor < 2.2:
            continue
        if big:  # a massive pier standing in the river bed
            _obox(m, hex_color(CONCRETE_DARK), x, y, min(it.width * 0.42, 9.0), 2.0, floor, zdeck, -dy, dx, 0.8)
            continue
        W = it.width
        if W <= 12.5:
            m.cyl(hex_color(CONCRETE), x, y, 0.9, 0.75, floor, zdeck - 0.9, n=8)
            _obox(m, hex_color(CONCRETE), x, y, W * 0.38, 0.9, zdeck - 0.9, zdeck, -dy, dx)
        else:
            nx, ny = -dy, dx
            for sg in (-1, 1):
                m.cyl(hex_color(CONCRETE), x + nx * sg * W * 0.24, y + ny * sg * W * 0.24, 1.0, 0.85, floor, zdeck - 1.1, n=8)
            _obox(m, hex_color(CONCRETE), x, y, W * 0.45, 0.9, zdeck - 1.1, zdeck, -dy, dx)


# ---- structures over the water ---------------------------------------------------------------------------------------
def _members(it: Item, m: Model, ext):
    col = hex_color(it.color)
    structure = it.structure
    if structure in ("girder", "box"):
        return
    for a, b in it.spans:
        if b - a < 60:
            continue
        sts = sorted(s for s, big in stations(it) if big and a - 1 <= s <= b + 1) or [a, b]
        n = max(2, round((b - a) / 12.0))
        S = [a + (b - a) * i / n for i in range(n + 1)]
        side = it.width / 2 - 0.5

        def deck_pt(s, off, up=0.0):
            x, y, dx, dy = it.pt(s)
            x, y = x - dy * off, y + dx * off
            return (x, y, float(it.field.z(x, y)) + DECK_TOP + LIFT + up)

        def own(s0, s1):  # tile ownership: the member's middle point
            x, y, _, _ = it.pt((s0 + s1) / 2)
            return ext.contains(Point(x, y))

        def height(s):
            near = min(sts, key=lambda t: abs(t - s))
            half = max(1.0, (sts[1] - sts[0]) / 2 if len(sts) > 1 else (b - a) / 2)
            u = min(1.0, abs(s - near) / half)
            if structure == "truss":
                return 9.0
            if structure == "cantilever":
                return 7.0 + 21.0 * (1 - u) ** 1.6
            if structure == "arch":
                lo = max([t for t in sts if t <= s] or [a])
                hi = min([t for t in sts if t >= s] or [b])
                v = (s - lo) / max(hi - lo, 1e-6)
                return 4 * v * (1 - v) * min(0.2 * (hi - lo), 26.0)
            return 0.0
        if structure in ("truss", "cantilever"):
            for sg in (-1, 1):
                top = [deck_pt(s, sg * side, height(s)) for s in S]
                bot = [deck_pt(s, sg * side, -0.2) for s in S]
                for i in range(n):
                    if not own(S[i], S[i + 1]):
                        continue
                    m.bar(col, bot[i], bot[i + 1], 0.9, 0.7)
                    m.bar(col, top[i], top[i + 1], 0.8, 0.8)
                    m.bar(col, bot[i], top[i], 0.5, 0.5)
                    m.bar(col, (bot[i] if i % 2 == 0 else top[i]), (top[i + 1] if i % 2 == 0 else bot[i + 1]), 0.45, 0.45)
            for i in range(0, n + 1, 2):  # portal bracing across the deck
                if own(S[i], S[i]):
                    m.bar(col, deck_pt(S[i], -side, height(S[i])), deck_pt(S[i], side, height(S[i])), 0.6, 0.6)
        elif structure == "arch":
            for sg in (-1, 1):
                for i in range(n):
                    if own(S[i], S[i + 1]):
                        m.bar(col, deck_pt(S[i], sg * side, height(S[i])), deck_pt(S[i + 1], sg * side, height(S[i + 1])), 1.1, 1.1)
                    if height(S[i]) > 1.5 and own(S[i], S[i]):
                        m.bar(col, deck_pt(S[i], sg * side), deck_pt(S[i], sg * side, height(S[i])), 0.25, 0.25)
        elif structure == "cable":
            t = sts[len(sts) // 2]
            Ht = min(55.0, 0.18 * (b - a) + 20.0)
            if own(t, t):
                for sg in (-1, 1):
                    m.bar(col, deck_pt(t, sg * (side + 0.3), -1.0), deck_pt(t, sg * (side + 0.3), Ht), 1.8, 1.8)
                m.bar(col, deck_pt(t, -side - 0.3, Ht * 0.8), deck_pt(t, side + 0.3, Ht * 0.8), 1.4, 1.4)
            for k in range(1, 9):
                for dirn in (-1, 1):
                    s = t + dirn * k * 14.0
                    if not (a <= s <= b) or not own(s, s):
                        continue
                    for sg in (-1, 1):
                        m.bar(col, deck_pt(t, sg * (side + 0.3), Ht * 0.55 + (Ht * 0.45 - 1.0) * k / 8), deck_pt(s, sg * side), 0.22, 0.22)


def build(sh_list, ext, water, rail: bool = False):
    """Parts (final coordinates) of the deck shapes `sh_list` (spec dicts) on the active terrain."""
    ox, oy = ground_ctx._state["ox"], ground_ctx._state["oy"]
    bodies = []
    for w in water:
        g = rings_to_polygon(w["rings"])
        if not g.is_empty:
            bodies.append((g, float(w.get("level", 0.0))))
    parts: list[Part] = []
    m = Model()
    for sh in sh_list:
        it = Item(sh, ox, oy, bodies, rail)
        line = it.line
        if line.length < 0.5:
            continue
        cap = dict(cap_style=2, join_style=1, quad_segs=2)
        body = line.buffer(it.width / 2, **cap).intersection(ext)
        if body.is_empty:
            continue
        concrete = CONCRETE
        parts += slab(body, it.field, DECK_TOP, it.thick, RAIL_BED if rail else ASPHALT, concrete)
        if rail:
            for off in (0.72, -0.72):
                c = mw.edge_line(line, off)
                if c is not None:
                    parts += flat_on(c.buffer(0.1, cap_style=2, quad_segs=1).intersection(ext), it.field, DECK_TOP + 0.04, RAIL)
        elif it.motor:
            parts += _motorway_marks(it, line, ext)
            for off in (it.width / 2 - 0.35, -it.width / 2 + 0.35):  # Jersey parapets
                c = mw.edge_line(line, off)
                if c is not None:
                    parts += slab(c.buffer(0.32, cap_style=2, quad_segs=1, join_style=2).intersection(ext), it.field,
                                  DECK_TOP + 0.9, 0.9, CONCRETE, CONCRETE, under=False)
        elif it.is_path:
            for sg in (1, -1):
                c = mw.edge_line(line, sg * (it.w / 2 - 0.05))
                if c is not None:
                    parts += slab(c.buffer(0.06, cap_style=2, quad_segs=1, join_style=2).intersection(ext), it.field,
                                  DECK_TOP + 1.1, 1.0, RAILING, RAILING, under=False)
        else:
            parts += _street_marks(it, line, ext)
            for sg in (1, -1):  # sidewalk strips and a railing outside
                c = mw.edge_line(line, sg * (it.w / 2 + it.walk / 2))
                if c is not None:
                    parts += slab(c.buffer(it.walk / 2, cap_style=2, quad_segs=1, join_style=2).intersection(ext), it.field,
                                  DECK_TOP + 0.16, 0.16, WALK, WALK, under=False)
                c = mw.edge_line(line, sg * (it.width / 2 - 0.1))
                if c is not None:
                    parts += slab(c.buffer(0.07, cap_style=2, quad_segs=1, join_style=2).intersection(ext), it.field,
                                  DECK_TOP + 1.1, 0.95, RAILING, RAILING, under=False)
        piers(it, m, ext)
        _members(it, m, ext)
    parts += [Part(r, k, fixed=True) for k, r in m.raws.items() if r.t]
    return parts


def _motorway_marks(it, line, ext):
    lanes = max(1, int(round((it.w - mw.SHOULDER_L - mw.SHOULDER_R) / mw.LANE)))
    half = lanes * mw.LANE / 2
    white, yellow = [], []
    for sg in (1, -1):
        c = mw.edge_line(line, sg * (half - 0.35))
        if c is not None:
            (yellow if sg > 0 else white).append(mw.stripe(c))
    for k in range(1, lanes):
        c = mw.edge_line(line, -half + 2 * half * k / lanes)
        if c is not None:
            white.extend(mw.dashes(c))
    out = []
    for geoms, col in ((white, mw.WHITE), (yellow, mw.YELLOW)):
        if geoms:
            out += flat_on(unary_union(geoms).intersection(ext), it.field, DECK_TOP + 0.03, col)
    return out


def _street_marks(it, line, ext):
    out = []
    if it.w >= 7.0:
        out += flat_on(unary_union(mw.dashes(line, 3.0, 6.0, 0.14)).intersection(ext), it.field, DECK_TOP + 0.03, mw.WHITE)
    return out
