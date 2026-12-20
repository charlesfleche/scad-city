"""Example of a manual addition to a selection layer: the Allez Up climbing silos.

They are not in OpenStreetMap (the OSM `building=silo` ways nearby are small silos by the railway), so they
are hand-added prims of the selection layer: four touching concrete silos (9 m diameter, 38 m tall) in a
row against the canal-side (north-west) wall of the Allez Up gym building (OSM way 54856753). Each prim
is what `fetch` would write for an OSM element: an Xform with `city:asset = "silo"`, `city:height`,
`city:outline` (a circle polygon) and a flat `guide` mesh; `plan` treats it like any other footprint.

    uv run python examples/add_allez_up_silos.py psc        # or psc-full; idempotent
"""

import math
import sys
from pathlib import Path

from pxr import Sdf
from shapely.geometry import Polygon

from scad_city import guide, registry
from scad_city.assets.base import Shape

WAY = "way/54856753"
DIAMETER, HEIGHT, COUNT = 9.0, 38.0, 4


def main(area: str):
    path = Path("scenes") / area / "scene.usda"
    data = guide.read_scene(path)
    gym = next(s for s in data.shapes if s.id == WAY)
    ring = gym.rings[0]
    # the longest edge facing the water-side: the one whose outward normal points closest to north-west
    best = None
    for i in range(len(ring)):
        (ax, ay), (bx, by) = ring[i], ring[(i + 1) % len(ring)]
        L = math.hypot(bx - ax, by - ay)
        if L < 12:
            continue
        nx, ny = (by - ay) / L, -(bx - ax) / L
        if Polygon(ring).exterior.is_ccw is False:
            nx, ny = -nx, -ny
        score = (-nx + ny) / math.sqrt(2) * min(L, 30)
        if best is None or score > best[0]:
            best = (score, (ax, ay), (bx, by), (nx, ny), L)
    _, (ax, ay), (bx, by), (nx, ny), L = best
    tx, ty = (bx - ax) / L, (by - ay) / L
    mx, my = (ax + bx) / 2, (ay + by) / 2
    r = DIAMETER / 2
    layer = Sdf.Layer.FindOrOpen(str(path))
    silo = registry.get("silo")
    for k in range(COUNT):
        s = (k - (COUNT - 1) / 2) * DIAMETER
        cx, cy = mx + tx * s + nx * (r + 0.25), my + ty * s + ny * (r + 0.25)
        circle = [(cx + r * math.cos(2 * math.pi * j / 24), cy + r * math.sin(2 * math.pi * j / 24)) for j in range(24)]
        shape = Shape("polygon", [circle], {"height": HEIGHT}, "", "silo")  # no osmId: it is hand-added
        name = f"allez_up_silo_{k + 1}"
        spec = layer.GetPrimAtPath(f"/World/industrial/{name}")
        if spec:
            del spec.nameParent.nameChildren[name]
        guide.write_shape(layer, shape, "/World/industrial", name, guide.DEFAULT_GUIDE_Z, silo.shape_color(shape), 1.0)
        # hand-added prims have no OSM id: drop the empty one write_shape authored
        osm_id = layer.GetPrimAtPath(f"/World/industrial/{name}").attributes.get("city:osmId")
        if osm_id is not None:
            layer.GetPrimAtPath(f"/World/industrial/{name}").RemoveProperty(osm_id)
    layer.Save()
    print(f"{path}: added {COUNT} silos along the wall ({ax:.1f},{ay:.1f})-({bx:.1f},{by:.1f})")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "psc")
