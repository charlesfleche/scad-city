"""Motorways, viaducts / river bridges, streams, the riprap bank and the ownership of huge water polygons."""

import random

import numpy as np
import pytest

from scad_city import grid, ground_ctx, guide, registry
from scad_city.assets import bridge, motorway
from scad_city.assets.base import Shape
from scad_city.assetgen import build_mesh, sample_spec
from scad_city.mesh import tessellate


class Slope:
    """A fake terrain: a gentle slope rising to the east."""

    def height(self, x, y):
        return np.asarray(x, float) * 0.02 + np.zeros_like(np.asarray(y, float))


def road(pts, hw="motorway", **kw):
    p = {"highway": hw, "width": 14.0, "bridge": True, **kw}
    return Shape("polyline", [pts], p, "way/1", "road")


def test_motorway_osm_params_and_sample():
    t = registry.get("road")
    p = t.osm_params({"highway": "motorway", "lanes": "3", "oneway": "yes", "cutting": "yes"})
    assert p["lanes"] == 3 and p["oneway"] and p["cut"]
    assert p["width"] == pytest.approx(3 * motorway.LANE + motorway.SHOULDER_L + motorway.SHOULDER_R)
    assert t.match({"highway": "motorway"}) and not t.match({"highway": "motorway", "tunnel": "yes"})
    m = build_mesh(t, sample_spec(t, 0), 0)
    assert 0 < m.triangle_count < 60000


def test_viaduct_chain_prepare():
    # two elevated ways in a row crossing a river: one chain, the ground contacts are the two outer ends
    a, b = road([(0, 0), (400, 0)]), road([(400, 0), (900, 0)], layer=1)
    b.id = "way/2"
    river = Shape("polygon", [[(300, -50), (600, -50), (600, 50), (300, 50)]], {}, "way/9", "water")
    bridge.prepare([a, b], [river])
    assert a.params["H"] == b.params["H"] > 4.5
    # each piece keeps the ground contacts within reach of its ramp: the two outer ends of the chain, once each
    assert sorted(map(tuple, a.params["grounds"] + b.params["grounds"])) == [(0.0, 0.0), (900.0, 0.0)]
    assert a.params["wspans"] == [[300.0, 400.0]] and b.params["wspans"] == [[0.0, 200.0]]
    assert a.params["piers"] == [400.0] and b.params["piers"] == []  # the joint pier is claimed once


@pytest.mark.parametrize("structure", ["girder", "truss", "cantilever", "arch", "cable"])
def test_deck_on_terrain(structure):
    s = road([(0, 0), (500, 0)], structure=structure, name="")
    river = Shape("polygon", [[(150, -80), (350, -80), (350, 80), (150, 80)]], {}, "way/9", "water")
    bridge.prepare([s], [river])
    spec = {"rings": s.rings, "params": s.params}
    ground_ctx.set_terrain(Slope(), 0.0, 0.0)
    try:
        ext = [(-10, -60), (510, -60), (510, 60), (-10, 60)]
        from shapely.geometry import Polygon
        parts = bridge.build([spec], Polygon(ext), [{"rings": [river.rings[0]], "level": 3.0}])
        m = tessellate(parts)
        assert 500 < m.triangle_count < 40000
        pts = np.asarray(m.points)
        assert pts[:, 2].max() > 3.0 + s.params["H"] * 0.9  # the deck stands at its clearance over the shore level
        assert pts[:, 2].min() < 1.0  # the piers go down to the river bed
    finally:
        ground_ctx.clear()


def test_stream_and_water_style():
    st = registry.get("stream")
    assert st.match({"waterway": "stream"}) and not st.match({"waterway": "stream", "tunnel": "culvert"})
    assert st.osm_params({"waterway": "ditch", "width": "3 m"})["width"] == 3.0
    assert 0 < build_mesh(st, sample_spec(st, 0), 0).triangle_count < 20000
    w = registry.get("water")
    assert w.osm_params({"natural": "water", "water": "canal"}) == {"water": "canal"}
    spec = sample_spec(w, 0)
    assert any(s["params"].get("water") == "river" for s in spec["shapes"])  # natural bank: riprap rocks
    assert build_mesh(w, spec, 0).triangle_count > 0


def test_huge_polygon_owner_tile_is_on_the_island_grid():
    big = [(30000.0, 30000.0), (30000.0, 60000.0), (3000.0, 60000.0), (3000.0, 20000.0), (-3000.0, 10000.0), (-3000.0, 30000.0)]
    shape = Shape("polygon", [big], {}, "relation/1", "water")
    assert grid.parse_tile_name(guide.owner_tile(shape)) in set(grid.tiles_in_bbox(grid.ISLAND_BBOX))
