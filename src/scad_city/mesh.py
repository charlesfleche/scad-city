"""build123d parts -> triangle meshes, plus small modeling helpers.

build123d is imported lazily so planning commands stay fast.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

from .assets.base import Part

TOLERANCE = 0.12  # meters, coarse on purpose (low-poly look)
ANGULAR = 0.55  # radians
# Fake ambient occlusion baked in vertex colors: factor AO_MIN at z<=0 up to 1.0 at z>=AO_HEIGHT,
# tops slightly brightened. Disable with SCAD_CITY_AO=0.
AO_ENABLED = os.environ.get("SCAD_CITY_AO", "1") != "0"
AO_MIN = 0.7
AO_HEIGHT = 3.0
TOP_BOOST = 1.03


@dataclass
class Mesh:
    points: np.ndarray  # (N, 3) float32
    triangles: np.ndarray  # (M, 3) int32
    normals: np.ndarray  # (N, 3) float32
    colors: np.ndarray  # (N, 3) float32
    lit: "Mesh | None" = None  # emissive `lit_windows` mesh (shown at dusk/dawn by the sun animation)

    @property
    def triangle_count(self) -> int:
        return len(self.triangles)


def tessellate(parts: list[Part], tolerance: float = TOLERANCE, angular: float = ANGULAR, ground=None) -> Mesh:
    """Tessellate and merge parts. Vertices are per-face, so planar faces stay flat-shaded
    and curved faces get smooth area-weighted normals. `ground(x, y)` (aggregates on the terrain): the ambient
    occlusion is measured from the terrain, not from z = 0."""
    lit_parts = [p for p in parts if p.lit]
    if lit_parts:
        parts = [p for p in parts if not p.lit]
    pts, tris, cols = [], [], []
    offset = 0
    for part in parts:
        if part.shape is None:
            continue
        if hasattr(part.shape, "arrays"):  # already numpy (draped parts)
            a, t = part.shape.arrays()
            if not len(t):
                continue
            pts.append(np.asarray(a, dtype=np.float64))
            tris.append(np.asarray(t, dtype=np.int64) + offset)
            cols.append(np.tile(np.array(part.color, dtype=np.float32), (len(a), 1)))
            offset += len(a)
            continue
        verts, t = part.shape.tessellate(tolerance, angular)
        if not t:
            continue
        pts.append(np.array([(v.X, v.Y, v.Z) for v in verts], dtype=np.float64))
        tris.append(np.array(t, dtype=np.int64) + offset)
        cols.append(np.tile(np.array(part.color, dtype=np.float32), (len(verts), 1)))
        offset += len(verts)
    lit = None
    if lit_parts:
        lit = tessellate([Part(p.shape, p.color) for p in lit_parts], tolerance, angular)
    if not pts:
        z = np.zeros((0, 3))
        return Mesh(z.astype(np.float32), z.astype(np.int32), z.astype(np.float32), z.astype(np.float32), lit)
    points, triangles, colors = np.vstack(pts), np.vstack(tris), np.vstack(cols)
    # area-weighted vertex normals
    a, b, c = (points[triangles[:, i]] for i in range(3))
    fn = np.cross(b - a, c - a)
    normals = np.zeros_like(points)
    for i in range(3):
        np.add.at(normals, triangles[:, i], fn)
    ln = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(ln > 1e-12, normals / np.maximum(ln, 1e-12), [0, 0, 1])
    if AO_ENABLED:
        rel = points if ground is None else points - np.stack([np.zeros(len(points)), np.zeros(len(points)), ground(points[:, 0], points[:, 1])], axis=1)
        colors = apply_ao(rel, normals, colors)
    return Mesh(points.astype(np.float32), triangles.astype(np.int32),
                normals.astype(np.float32), colors, lit)


def apply_ao(points, normals, colors, ao_min: float = AO_MIN, height: float = AO_HEIGHT):
    """Darken colors near z=0 (ground contact) and slightly brighten upward-facing vertices."""
    k = ao_min + (1 - ao_min) * np.clip(points[:, 2:3] / height, 0, 1)
    up = normals[:, 2:3] > 0.7  # horizontal surfaces (ground, roads, roofs) are not occluded
    k = np.where(up, TOP_BOOST, k)
    return np.clip(colors * k, 0, 1).astype(np.float32)


# ---- modeling helpers (all return build123d shapes, z up) -------------------------------

def extrude_polygon(poly, z0: float, z1: float):
    """Extrude a shapely Polygon (holes supported) from z0 to z1. Returns None if empty."""
    from build123d import Face, Solid, Vector, Wire
    from shapely.geometry import Polygon
    from shapely.geometry.polygon import orient

    if poly.is_empty or poly.area < 1e-4 or z1 <= z0:
        return None
    poly = orient(poly, 1.0)

    def wire(coords):
        return Wire.make_polygon([Vector(x, y, z0) for x, y in list(coords)[:-1]], close=True)

    holes = [r for r in poly.interiors if len(r.coords) > 3 and abs(Polygon(r).area) > 1e-3]  # sliver holes make BRep fail
    face = Face(wire(poly.exterior.coords), [wire(r.coords) for r in holes])
    return Solid.extrude(face, Vector(0, 0, z1 - z0))


def extrude_geom(geom, z0: float, z1: float) -> list:
    """Extrude any (Multi)Polygon; returns a list of solids."""
    out = []
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type == "Polygon":
            s = extrude_polygon(g, z0, z1)
            if s is not None:
                out.append(s)
    return out


def box(sx, sy, sz, center=(0, 0, 0), z_base=True):
    """Box of size (sx, sy, sz); `center` is the XY center, z is the bottom if z_base."""
    from build123d import Box, Pos

    cx, cy, cz = center
    b = Box(sx, sy, sz)
    return Pos(cx, cy, cz + (sz / 2 if z_base else 0)) * b


def cylinder(radius, height, center=(0, 0, 0)):
    from build123d import Cylinder, Pos

    return Pos(center[0], center[1], center[2] + height / 2) * Cylinder(radius, height)


def sphere(radius, center=(0, 0, 0)):
    from build123d import Pos, Sphere

    return Pos(*center) * Sphere(radius)


def cone(r_bottom, r_top, height, center=(0, 0, 0)):
    from build123d import Cone, Pos

    return Pos(center[0], center[1], center[2] + height / 2) * Cone(r_bottom, r_top, height)


def rotated(shape, angle_deg: float, center=(0, 0)):
    """Rotate a shape about the vertical axis through `center`."""
    from build123d import Pos, Rot

    return Pos(center[0], center[1], 0) * Rot(0, 0, angle_deg) * Pos(-center[0], -center[1], 0) * shape


# ---- raw triangle-soup modeling (fast, no build123d; flat colors per part) ---------------
from collections import namedtuple  # noqa: E402

V3 = namedtuple("V3", "X Y Z")


class Raw:
    """Duck-types a build123d shape for `tessellate`: `.tessellate(tol, ang)` -> (verts, triangles)."""

    def __init__(self):
        self.v: list[V3] = []
        self.t: list[tuple[int, int, int]] = []

    def tessellate(self, tolerance=0.1, angular=0.5):
        return self.v, self.t

    def poly(self, pts):
        o = len(self.v)
        self.v += [V3(*p) for p in pts]
        for i in range(1, len(pts) - 1):
            self.t.append((o, o + i, o + i + 1))


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    import math

    ln = math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2) or 1.0
    return (a[0] / ln, a[1] / ln, a[2] / ln)


LIT_COLOR = (1.0, 0.75, 0.35)


class Model:
    """Collects small convex solids per color; `parts()` -> list[Part] for `tessellate`.
    All helpers take absolute coordinates (meters, z up); faces point outward."""

    def __init__(self, _lit: bool = False):
        self.raws: dict[tuple, Raw] = {}
        # `m.lit` takes the same helpers (pass LIT_COLOR): emissive night-light geometry, invisible by day
        self.lit: Model | None = None if _lit else Model(True)

    def raw(self, color) -> Raw:
        return self.raws.setdefault(tuple(round(float(c), 3) for c in color), Raw())

    def parts(self) -> list[Part]:
        parts = [Part(r, k) for k, r in self.raws.items() if r.t]
        if self.lit is not None:
            parts += [Part(r, k, lit=True) for k, r in self.lit.raws.items() if r.t]
        return parts

    def solid(self, color, pts, faces):
        """Convex solid: `faces` are index lists; winding is fixed to point away from the center."""
        n = len(pts)
        c = tuple(sum(p[i] for p in pts) / n for i in range(3))
        r = self.raw(color)
        for f in faces:
            P = [pts[i] for i in f]
            nrm = _cross(_sub(P[1], P[0]), _sub(P[2], P[0]))
            fc = tuple(sum(p[i] for p in P) / len(P) for i in range(3))
            d = _sub(fc, c)
            if nrm[0] * d[0] + nrm[1] * d[1] + nrm[2] * d[2] < 0:
                P.reverse()
            r.poly(P)

    def box(self, color, x0, x1, y0, y1, z0, z1, bottom=False):
        pts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
               (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        faces = [[4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
        if bottom:
            faces.append([0, 3, 2, 1])
        self.solid(color, pts, faces)

    def cyl(self, color, cx, cy, r0, r1, z0, z1, n=8, top=True, bottom=False, rot=0.0):
        """Frustum / cylinder (n-gon), radius r0 at z0 and r1 at z1."""
        import math

        ang = [rot + 2 * math.pi * i / n for i in range(n)]
        lo = [(cx + r0 * math.cos(a), cy + r0 * math.sin(a), z0) for a in ang]
        hi = [(cx + r1 * math.cos(a), cy + r1 * math.sin(a), z1) for a in ang]
        faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
        if top and r1 > 1e-6:
            faces.append(list(range(n, 2 * n)))
        if bottom:
            faces.append(list(range(n))[::-1])
        pts = lo + hi
        if r1 <= 1e-6:  # cone: apex
            pts = lo + [(cx, cy, z1)]
            faces = [[i, (i + 1) % n, n] for i in range(n)]
            if bottom:
                faces.append(list(range(n))[::-1])
        self.solid(color, pts, faces)

    def bar(self, color, p0, p1, w, h=None, caps=True):
        """Square-section bar of width w (and height h across) from p0 to p1 (3D points)."""
        h = h or w
        d = _norm(_sub(p1, p0))
        up = (0.0, 0.0, 1.0) if abs(d[2]) < 0.95 else (1.0, 0.0, 0.0)
        s = _norm(_cross(d, up))
        u = _norm(_cross(s, d))
        corners = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]

        def at(p, a, b):
            return (p[0] + s[0] * a + u[0] * b, p[1] + s[1] * a + u[1] * b, p[2] + s[2] * a + u[2] * b)
        pts = [at(p0, a, b) for a, b in corners] + [at(p1, a, b) for a, b in corners]
        faces = [[i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)] + ([[0, 3, 2, 1], [4, 5, 6, 7]] if caps else [])
        self.solid(color, pts, faces)

    def tube(self, color, p0, p1, r0, r1=None, n=6, caps=True):
        """Frustum along the 3D segment p0 -> p1 (radius r0 at p0, r1 at p1), n-gon section."""
        import math

        r1 = r0 if r1 is None else r1
        d = _norm(_sub(p1, p0))
        up = (0.0, 0.0, 1.0) if abs(d[2]) < 0.95 else (1.0, 0.0, 0.0)
        s = _norm(_cross(d, up))
        u = _norm(_cross(s, d))
        ang = [2 * math.pi * i / n for i in range(n)]

        def ring(p, r):
            return [(p[0] + (s[0] * math.cos(a) + u[0] * math.sin(a)) * r, p[1] + (s[1] * math.cos(a) + u[1] * math.sin(a)) * r,
                     p[2] + (s[2] * math.cos(a) + u[2] * math.sin(a)) * r) for a in ang]
        pts = ring(p0, r0) + ring(p1, r1)
        faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
        if caps:
            faces += [list(range(n))[::-1], list(range(n, 2 * n))]
        self.solid(color, pts, faces)

    def prism(self, color, profile, y0, y1):
        """Convex profile [(x, z)] extruded along Y from y0 to y1."""
        k = len(profile)
        pts = [(x, y0, z) for x, z in profile] + [(x, y1, z) for x, z in profile]
        faces = [list(range(k)), list(range(k, 2 * k))]
        faces += [[i, (i + 1) % k, k + (i + 1) % k, k + i] for i in range(k)]
        self.solid(color, pts, faces)

    def blob(self, color, c, rx, ry=None, rz=None, n=8, rings=4, rng=None, jitter=0.0, color_top=None):
        """Lumpy ellipsoid (n segments, `rings` latitude bands); `color_top` shades the upper half."""
        import math

        ry = ry or rx
        rz = rz or rx
        lat = [-math.pi / 2 + math.pi * i / rings for i in range(rings + 1)]
        grid = []
        for i, la in enumerate(lat):
            row = []
            for j in range(n):
                lo = 2 * math.pi * j / n
                k = 1.0 + (rng.uniform(-jitter, jitter) if rng and jitter and 0 < i < rings else 0.0)
                row.append((c[0] + rx * k * math.cos(la) * math.cos(lo), c[1] + ry * k * math.cos(la) * math.sin(lo),
                            c[2] + rz * math.sin(la)))
            grid.append(row)
        grid[0] = [(c[0], c[1], c[2] - rz)] * n
        grid[-1] = [(c[0], c[1], c[2] + rz)] * n
        for i in range(rings):
            col = color_top if (color_top and i >= rings // 2) else color
            r = self.raw(col)
            for j in range(n):
                a, b = grid[i][j], grid[i][(j + 1) % n]
                d, e = grid[i + 1][j], grid[i + 1][(j + 1) % n]
                tri_list = []
                if i == 0:
                    tri_list = [(a, e, d)]
                elif i == rings - 1:
                    tri_list = [(a, b, d)]
                else:
                    tri_list = [(a, b, e), (a, e, d)]
                for t in tri_list:
                    nrm = _cross(_sub(t[1], t[0]), _sub(t[2], t[0]))
                    fc = tuple(sum(p[q] for p in t) / 3 for q in range(3))
                    dd = _sub(fc, c)
                    pts = list(t)
                    if nrm[0] * dd[0] + nrm[1] * dd[1] + nrm[2] * dd[2] < 0:
                        pts.reverse()
                    r.poly(pts)


# ---- EoW-style vegetation helpers (appended to Model) ---------------------------------------
def _model_layer(self, c_side, c_top, c_under, cx, cy, z0, z1, R, n=10, lobe=0.16, dome=0.12, taper=0.78,
                 rot=0.0, rng=None, droop=0.0, under=True):
    """One scalloped leaf layer: flat dark underside, lobed (alternating radius) rim, domed light top.
    `droop` lowers the rim below z0 (pine tiers)."""
    import math

    ring = []
    for i in range(n):
        a = rot + 2 * math.pi * i / n
        r = R * (1.0 - lobe * (i % 2)) * (rng.uniform(0.94, 1.06) if rng else 1.0)
        ring.append((cx + r * math.cos(a), cy + r * math.sin(a), r))
    ctr = (cx, cy, z1 + dome * R)
    lo = [(x, y, z0 - droop) for x, y, _ in ring]
    hi = [(cx + (x - cx) * taper, cy + (y - cy) * taper, z1) for x, y, _ in ring]
    under_on = under
    top, side, under = self.raw(c_top), self.raw(c_side), self.raw(c_under)
    for i in range(n):
        j = (i + 1) % n
        top.poly([hi[i], hi[j], ctr])
        side.poly([lo[i], lo[j], hi[j], hi[i]])
        if under_on:
            under.poly([(cx, cy, z0 - droop * 0.5), lo[j], lo[i]])


def _model_blade(self, color, x, y, z, tx, ty, tz, w=0.07, both=True):
    """Grass blade / petal: one flat triangle (2 triangles, double sided) from (x, y, z) to the tip."""
    import math

    ang = math.atan2(ty - y, tx - x)
    ca, sa = math.cos(ang + math.pi / 2), math.sin(ang + math.pi / 2)
    tri = [(x + ca * w, y + sa * w, z), (x - ca * w, y - sa * w, z), (tx, ty, tz)]
    r = self.raw(color)
    r.poly(tri)
    if both:
        r.poly(tri[::-1])


def _model_gem(self, color, c, r, sides=4):
    """Tiny pyramid (flower head / berry): 4 triangles, open underneath."""
    import math

    x, y, z = c
    p = [(x + r * math.cos(2 * math.pi * i / sides), y + r * math.sin(2 * math.pi * i / sides), z) for i in range(sides)]
    t = (x, y, z + r * 1.1)
    rw = self.raw(color)
    for i in range(sides):
        rw.poly([p[i], p[(i + 1) % sides], t])


def flat_parts(geom, z, color):
    """Up-facing triangles only (no sides, no bottom) of a (Multi)Polygon at height z: cheap ground decals."""
    import shapely

    r = Raw()
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type != "Polygon" or g.is_empty or g.area < 1e-3:
            continue
        for t in shapely.constrained_delaunay_triangles(g).geoms:
            c = list(t.exterior.coords)[:3]
            ar = (c[1][0] - c[0][0]) * (c[2][1] - c[0][1]) - (c[2][0] - c[0][0]) * (c[1][1] - c[0][1])
            if abs(ar) < 1e-6:
                continue
            if ar < 0:
                c = c[::-1]
            r.poly([(x, y, z) for x, y in c])
    return [Part(r, color)] if r.t else []


Model.layer = _model_layer
Model.blade = _model_blade
Model.gem = _model_gem
