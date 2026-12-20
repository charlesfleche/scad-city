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
    variant_count = 2
    svg_color = "#8a5a2b"
    svg_radius = 1.2
    params = [
        Param("length", float, 1.7, "Bench length (m)", range=(1.5, 2.0)),
        Param("angle", float, 0.0, "Rotation around Z (deg)", range=(0, 360), from_svg=True,
              placement=True),
        Param("scale", float, 1.0, "Uniform scale, placement only", range=(1.0, 1.0),
              from_svg=True, placement=True),
    ]

    def overpass(self):
        return ['node["amenity"="bench"]']

    def match(self, tags):
        return tags.get("amenity") == "bench"

    def build(self, params, variant, rng):
        L = params["length"]
        wood = hex_color(["#b5763a", "#4f9a6a"][variant % 2])
        iron = hex_color("#3a3a42")
        return [Part(box(L, 0.45, 0.08, (0, 0, 0.45)), wood),
                Part(box(L, 0.07, 0.45, (0, -0.2, 0.53)), wood),
                Part(box(0.08, 0.4, 0.45, (-L / 2 + 0.15, 0, 0)), iron),
                Part(box(0.08, 0.4, 0.45, (L / 2 - 0.15, 0, 0)), iron)]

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
                p = poly.buffer(-4).representative_point() if i == 0 else poly.representative_point()
                out.append(Shape("point", [[(p.x, p.y)]], {"angle": round(rng.uniform(0, 360), 0)},
                                 f"gen/bench/{g.id}/{i}", self.name))
        return out


if __name__ == "__main__":
    from .base import script_main
    script_main(Bench())
