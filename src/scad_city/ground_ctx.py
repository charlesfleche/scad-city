"""The terrain seen by the asset being built (set by `assetgen` from the spec; nothing when the scene is flat).

Asset code (tile-local meters) asks `height(x, y)` for the terrain under a local point, and `drape_parts(parts)`
turns tessellated parts into meshes that follow the terrain: long triangle edges are split (conforming midpoint
refinement) and every vertex gets `z += height(x, y)`. `raw_height` is the terrain before the water bodies were
flattened (bridge ends stand on the banks, not in the river bed).
"""

from __future__ import annotations

import numpy as np

REFINE = 8.0  # m: longest triangle edge after draping
LIFT = 0.08  # m: draped features other than the ground sit slightly above it (the ground decals are drawn at +0.02..0.06)

_state: dict = {"terrain": None, "raw": None, "ox": 0.0, "oy": 0.0}


def set_terrain(terrain, ox: float, oy: float, raw=None):
    _state.update(terrain=terrain, raw=raw if raw is not None else terrain, ox=float(ox), oy=float(oy))


def clear():
    _state.update(terrain=None, raw=None, ox=0.0, oy=0.0)


def active() -> bool:
    return _state["terrain"] is not None


def height(x, y):
    """Terrain height (m above datum) at tile-local (x, y); 0 when flat."""
    t = _state["terrain"]
    if t is None:
        return np.zeros(np.broadcast(np.asarray(x), np.asarray(y)).shape) if np.ndim(x) or np.ndim(y) else 0.0
    return t.height(np.asarray(x) + _state["ox"], np.asarray(y) + _state["oy"])


def raw_height(x, y):
    t = _state["raw"]
    if t is None:
        return height(x, y)
    return t.height(np.asarray(x) + _state["ox"], np.asarray(y) + _state["oy"])


class Tess:
    """A tessellated, draped part: duck-types a build123d shape for `mesh.tessellate` (via `arrays`)."""

    def __init__(self, points, tris):
        self.points, self.tris = points, tris

    def arrays(self):
        return self.points, self.tris

    def tessellate(self, tolerance=0.1, angular=0.5):  # compatibility
        from .mesh import V3
        return [V3(*p) for p in self.points], [tuple(t) for t in self.tris]


def refine(points: np.ndarray, tris: np.ndarray, max_edge: float = REFINE):
    """Split triangles until every edge is at most `max_edge` long (measured in plan): each pass bisects the longest
    edge of every triangle that is too long (longest-edge bisection, so thin slivers such as a 1 km rail strip stay
    linear in size). A bisected edge gets ONE midpoint vertex shared by all triangles that split it, so the result is
    conforming (no cracks). Returns (points, triangles); winding is kept."""
    P = np.asarray(points, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int64)
    mid: dict[int, int] = {}
    n_orig = len(P)
    extra: list[np.ndarray] = []
    big = np.int64(1) << 31
    lim = max_edge * max_edge
    for _ in range(80):
        if not len(tris):
            break
        allp = np.vstack([P, *extra]) if extra else P
        d = np.stack([allp[tris[:, (i + 1) % 3], :2] - allp[tris[:, i], :2] for i in range(3)], axis=1)  # (M, 3, 2)
        l2 = (d ** 2).sum(-1)
        k = l2.argmax(1)
        sel = l2[np.arange(len(tris)), k] > lim
        if not sel.any():
            break
        ts, ks = tris[sel], k[sel]
        r = np.arange(len(ts))
        v0, v1, v2 = ts[r, ks], ts[r, (ks + 1) % 3], ts[r, (ks + 2) % 3]
        key = np.minimum(v0, v1) * big + np.maximum(v0, v1)
        ukey, inv = np.unique(key, return_inverse=True)
        ids = np.array([mid.get(int(u), -1) for u in ukey], dtype=np.int64)
        new = np.flatnonzero(ids < 0)
        if len(new):
            a, b = ukey[new] // big, ukey[new] % big
            start = len(allp)
            extra.append((allp[a] + allp[b]) / 2)
            ids[new] = start + np.arange(len(new))
            mid.update(zip(ukey[new].tolist(), ids[new].tolist()))
        m = ids[inv]
        tris = np.vstack([tris[~sel], np.stack([v0, m, v2], 1), np.stack([m, v1, v2], 1)])
    out = np.vstack([P, *extra]) if extra else P
    return out, tris


def drape_arrays(points, tris, lift=0.0, max_edge=REFINE):
    """Refine, then z += height(x, y) + lift."""
    p, t = refine(points, tris, max_edge)
    p = p.copy()
    p[:, 2] += height(p[:, 0], p[:, 1]) + lift
    return p, t


def drape_parts(parts, tolerance=0.12, angular=0.55, lift=LIFT, max_edge=REFINE):
    """New parts that follow the terrain. A part with `fixed` is kept as is. A part with `wall = (bottom, top_min)`
    keeps its low vertices (local z <= -0.5) at the absolute `bottom` and puts the others on the terrain, at least
    at `top_min` (water quays). Lit parts are not draped (aggregates have none)."""
    from .assets.base import Part

    out = []
    for part in parts:
        if part.shape is None or part.fixed or not active():
            out.append(part)
            continue
        if hasattr(part.shape, "arrays"):
            pts, tris = part.shape.arrays()
        else:
            verts, tr = part.shape.tessellate(tolerance, angular)
            if not tr:
                continue
            pts = np.array([(v.X, v.Y, v.Z) for v in verts], dtype=np.float64)
            tris = np.array(tr, dtype=np.int64)
        if part.wall is None:
            p, t = drape_arrays(pts, tris, lift, max_edge)
        else:
            bottom, top_min = part.wall
            p, t = refine(pts, tris, max_edge)
            p = p.copy()
            low = p[:, 2] <= -0.5
            h = height(p[:, 0], p[:, 1])
            p[:, 2] = np.where(low, bottom, np.maximum(h, top_min) + p[:, 2])
        out.append(Part(Tess(p, t), part.color, part.lit))
    return out
