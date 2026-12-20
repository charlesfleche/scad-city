"""Park benches: boxes."""

from __future__ import annotations

from shapely.geometry import Point

from ..mesh import box
from ..palette import hex_color
from ..util import make_rng
from .base import AssetType, Param, Part, Shape
from .ground import PARKS, rings_to_polygon


class Bench(AssetType):
    name = "bench"
    layer = "street_furniture"
    kind = "instanced"
    geometry = "point"
    variant_names = ["orange_wood", "green_wood", "light_wood"]
    variant_count = 3
    guide_color = "#8a5a2b"
    guide_radius = 1.2
    params = [
        Param("length", float, 1.7, "Bench length (m)", range=(1.5, 2.0)),
        Param("angle", float, 0.0, "Rotation around Z (deg)", range=(0, 360), from_osm=True,
              placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0),
              from_osm=True, placement=True),
    ]

    def overpass(self):
        return ['node["amenity"="bench"]']

    def match(self, tags):
        return tags.get("amenity") == "bench"

    def build(self, params, variant, rng):
        L = params["length"]
        wood = hex_color(["#b5763a", "#4f9a6a", "#c99352"][variant % 3])
        iron = hex_color("#34343c")
        parts = [Part(box(L, 0.2, 0.1, (0, -0.2 + 0.1 * i * 2, 0.5 + 0.0)), wood) for i in range(3)]
        parts += [Part(box(L, 0.1, 0.55, (0, -0.32, 0.6)), wood)]
        for sx in (-1, 1):
            parts.append(Part(box(0.14, 0.7, 0.5, (sx * (L / 2 - 0.12), -0.05, 0)), iron))
        return parts

    def generate(self, shapes_by_asset, seed):
        """One bench near the middle of each sizeable park (if OSM has none)."""
        if shapes_by_asset.get(self.name):
            return []
        out = []
        for g in shapes_by_asset.get("ground", []):
            if g.params.get("landuse") not in PARKS:
                continue
            poly = rings_to_polygon(g.rings)
            if poly.area < 600:
                continue
            rng = make_rng(seed, "bench", g.id)
            for i in range(1 + int(poly.area // 3000)):
                inner = poly.buffer(-4)
                p = (inner if i == 0 and not inner.is_empty else poly).representative_point()  # thin parks: no inner ring
                out.append(Shape("point", [[(p.x, p.y)]], {"angle": round(rng.uniform(0, 360), 0)},
                                 f"gen/bench/{g.id}/{i}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Bench())
