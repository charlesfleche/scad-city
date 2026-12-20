"""Triangle-saving modeling helpers: extrusions without the faces nobody sees.

`extrude_geom_nb` is `mesh.extrude_geom` minus the bottom (downward planar) faces: things that
sit on the ground or in the slab are never seen from below.
"""

from __future__ import annotations


class NoBottom:
    """Duck-types a build123d shape for `mesh.tessellate`: drops faces looking straight down."""

    def __init__(self, solid, top=True):
        self.solid = solid
        self.top = top

    def tessellate(self, tolerance=0.1, angular=0.5):
        verts, tris = [], []
        for f in self.solid.faces():
            if f.geom_type.name == "PLANE" and f.normal_at().Z < -0.99:
                continue
            if not self.top and f.geom_type.name == "PLANE" and f.normal_at().Z > 0.99:
                continue
            v, t = f.tessellate(tolerance, angular)
            tris += [(a + len(verts), b + len(verts), c + len(verts)) for a, b, c in t]
            verts += list(v)
        return verts, tris


def extrude_geom_nb(geom, z0: float, z1: float, top: bool = True) -> list:
    """`extrude_geom` without bottom faces (and without top faces if `top=False`: walls under a roof)."""
    from .mesh import extrude_geom

    return [NoBottom(s, top) for s in extrude_geom(geom, z0, z1)]


def blob_up(m, color, c, rx, ry=None, rz=None, n=8, rings=4, **kw):
    """`Model.blob` without the bottom cone (the part under the ground / hidden by the ground): -n triangles."""
    r = getattr(m, "m", m).raw(color)  # unwrap `Scaled`
    i0 = len(r.t)
    m.blob(color, c, rx, ry, rz, n=n, rings=rings, **kw)
    del r.t[i0:i0 + n]
