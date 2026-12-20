"""Tile proxies: crude, cheap, colored geometry of one tile (purpose `proxy`), made from the OSM data alone.

Built at plan time from the active shapes (no build123d): extruded building footprints as boxes (the footprint
simplified, or its oriented bounding rectangle), flat water and green polygons, a ground quad. Only
`primvars:displayColor`. About 5-20 k triangles for a dense tile. The meshes live in `/World/tiles/<tile>/proxy`,
outside every payload, so a tile that is not loaded still shows its shape.

`plan.py` writes the spec (JSON: lists of rings in tile-local meters, heights, colors); `usdio.write_tile_layer`
turns it into USD with `build_meshes`.
"""

from __future__ import annotations

import numpy as np
from pxr import Gf, Sdf, Vt
from shapely.geometry import Polygon

from . import usdio
from .palette import hex_color

GROUND_COLOR = "#cdbf9a"
WATER_COLOR = "#4aa3d8"
Z = {"ground": 0.0, "green": 0.15, "water": 0.3}  # flat layers do not z-fight at tile distance; water on top (parks may cover it)
BUILDING_COLORS = {"building_residential": "#d98a6a", "building_commercial": "#e8b04a",
                   "building_industrial": "#8f9aa6", "building_civic": "#8f7fd0"}
DEFAULT_BUILDING_COLOR = "#c9b8a6"


def box_footprint(poly: Polygon) -> list[tuple[float, float]] | None:
    """A cheap ring for a footprint: simplified to 1 m, or its oriented bounding rectangle when still complex."""
    if poly.is_empty or poly.geom_type != "Polygon":
        return None
    p = poly.simplify(1.0)
    if p.is_empty or p.geom_type != "Polygon" or len(p.exterior.coords) > 9:
        p = poly.minimum_rotated_rectangle
    if p.geom_type != "Polygon" or p.area < 4.0:
        return None
    return [(round(x, 2), round(y, 2)) for x, y in list(p.exterior.coords)[:-1]]


def _tris(rings, z):
    """(points xyz, triangles) of a flat polygon with holes."""
    from .guide import triangulate

    pts, tris = triangulate(rings)
    return [(x, y, z) for x, y in pts], tris


def _oriented(ring):
    area = sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
               for i in range(len(ring)))
    return ring if area > 0 else ring[::-1]


class _Mesh:
    def __init__(self):
        self.pts: list[tuple[float, float, float]] = []
        self.tris: list[tuple[int, int, int]] = []
        self.colors: list[tuple[float, float, float]] = []  # one per triangle

    def add(self, pts, tris, color):
        k = len(self.pts)
        self.pts += pts
        self.tris += [(a + k, b + k, c + k) for a, b, c in tris]
        self.colors += [color] * len(tris)


PROXY_STEP = 25.0  # m: longest edge of the proxy ground (the render ground is 10 m)
TERRAIN_Z = {"ground": 0.0, "green": 0.6, "water": 1.2}  # on the terrain the flat layers need more room (coarse mesh)


def _drape(pts, tris, terrain, ox, oy, dz):
    """Split long edges and put the vertices on the terrain (+dz): the coarse heightfield of the proxy."""
    import numpy as np

    from .ground_ctx import refine

    p, t = refine(np.array(pts, dtype=np.float64), np.array(tris, dtype=np.int64), PROXY_STEP)
    p[:, 2] = terrain.height(p[:, 0] + ox, p[:, 1] + oy) + dz
    return [tuple(map(float, q)) for q in p], [tuple(map(int, q)) for q in t]


def build_meshes(spec: dict) -> dict[str, _Mesh]:
    """{name: mesh} from a proxy spec: ground, water, green (flat, or on the terrain) and buildings (boxes)."""
    from .terrain import Terrain

    terrain = Terrain.load(spec["terrain"]) if spec.get("terrain") else None
    ox, oy = spec.get("origin", (0.0, 0.0))
    out: dict[str, _Mesh] = {}
    m = out["ground"] = _Mesh()
    for ring in spec.get("ground", []):
        pts, tris = _tris([ring], Z["ground"])
        if terrain is not None:
            pts, tris = _drape(pts, tris, terrain, ox, oy, TERRAIN_Z["ground"])
        m.add(pts, tris, hex_color(GROUND_COLOR))
    m = out["water"] = _Mesh()
    for w in spec.get("water", []):
        rings, level = (w["rings"], w.get("level")) if isinstance(w, dict) else (w, None)
        pts, tris = _tris(rings, Z["water"])
        if terrain is not None:  # flat at the level of the body
            pts, tris = _drape(pts, tris, terrain, ox, oy, 0.0)
            pts = [(x, y, float(level or 0.0) + TERRAIN_Z["water"]) for x, y, _ in pts]
        m.add(pts, tris, hex_color(WATER_COLOR))
    m = out["green"] = _Mesh()
    for g in spec.get("green", []):
        pts, tris = _tris(g["rings"], Z["green"])
        if terrain is not None:
            pts, tris = _drape(pts, tris, terrain, ox, oy, TERRAIN_Z["green"])
        m.add(pts, tris, hex_color(g["c"]))
    m = out["buildings"] = _Mesh()
    for b in spec.get("buildings", []):
        ring, h = _oriented([tuple(p) for p in b["ring"]]), float(b["h"])
        col = hex_color(b["c"])
        z0, z1 = b.get("z", (0.0, 0.0))  # foot (lowest point of the outline) and floor (highest) on the terrain
        top = z1 + h
        for i, (a, c) in enumerate(zip(ring, ring[1:] + ring[:1])):
            # outward-facing wall quad of a counter-clockwise ring (own vertices: flat shading)
            m.add([(a[0], a[1], z0), (c[0], c[1], z0), (c[0], c[1], top), (a[0], a[1], top)], [(0, 1, 2), (0, 2, 3)],
                  tuple(v * 0.88 for v in col))
        pts, tris = _tris([ring], top)
        m.add(pts, tris, col)
    return {k: v for k, v in out.items() if v.tris}


def write_proxy(layer: Sdf.Layer, tile_path: str, spec: dict) -> int:
    """Author `<tile_path>/proxy` (purpose proxy) with its meshes. Returns the triangle count."""
    A = Sdf.ValueTypeNames
    root = usdio.sdf_prim(layer, f"{tile_path}/proxy", "Xform")
    usdio.sdf_attr(root, "purpose", A.Token, "proxy", uniform=True)
    total = 0
    for name, mesh in build_meshes(spec).items():
        m = usdio.sdf_prim(layer, f"{tile_path}/proxy/{name}", "Mesh")
        pts = np.array(mesh.pts, dtype=np.float32).reshape(-1, 3)
        tri = np.array(mesh.tris, dtype=np.int32).reshape(-1, 3)
        usdio.sdf_attr(m, "points", A.Point3fArray, Vt.Vec3fArray.FromNumpy(pts))
        usdio.sdf_attr(m, "faceVertexCounts", A.IntArray, Vt.IntArray.FromNumpy(np.full(len(tri), 3, dtype=np.int32)))
        usdio.sdf_attr(m, "faceVertexIndices", A.IntArray, Vt.IntArray.FromNumpy(tri.reshape(-1)))
        usdio.sdf_attr(m, "extent", A.Float3Array, Vt.Vec3fArray([Gf.Vec3f(*map(float, pts.min(0))),
                                                                    Gf.Vec3f(*map(float, pts.max(0)))]))
        usdio.sdf_attr(m, "doubleSided", A.Bool, True, uniform=True)
        usdio.sdf_attr(m, "subdivisionScheme", A.Token, "none", uniform=True)
        cols = np.array(mesh.colors, dtype=np.float32) ** 2.2  # displayColor is linear; palette hex is sRGB
        usdio.sdf_attr(m, "primvars:displayColor", A.Color3fArray, Vt.Vec3fArray.FromNumpy(cols), interpolation="uniform")
        total += len(tri)
    return total
