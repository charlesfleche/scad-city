import numpy as np
from shapely.geometry import Polygon, box

from scad_city import grid
from scad_city.terrain import Terrain


def synth(step=10.0):
    # z = 0.01 * x + 0.02 * y (exactly linear, so bilinear is exact), covering tiles (0,0)..(1,1)
    nx = ny = int(2000 / step) + 1
    xs, ys = np.meshgrid(np.arange(nx) * step, np.arange(ny) * step)
    return Terrain(0.01 * xs + 0.02 * ys, 0, 0, step)


def test_bilinear_exact_on_linear_surface():
    t = synth()
    x, y = np.array([0.0, 123.4, 1999.0]), np.array([0.0, 456.7, 1500.5])
    assert np.allclose(t.height(x, y), 0.01 * x + 0.02 * y, atol=1e-3)
    assert t.height(5.0, 5.0).shape == ()
    assert np.isfinite(t.height(-500.0, 99999.0))  # clamped outside


def test_tile_edges_shared_whatever_the_step():
    t = synth()
    for step_a, step_b in [(10, 10), (10, 50), (30, 25)]:
        pa, _, _ = t.tile_heightfield(0, 0, step_a)
        pb, _, _ = t.tile_heightfield(1, 0, step_b)
        # east edge of tile 0 (x = SIZE) vs west edge of tile 1 (x = 0), in world coordinates
        ea = pa[np.isclose(pa[:, 0], grid.SIZE)]
        eb = pb[np.isclose(pb[:, 0], 0.0)]
        for q in [eb[0], eb[-1]]:  # the corners are vertices of both
            m = ea[np.isclose(ea[:, 1], q[1])]
            assert len(m) == 1 and np.isclose(m[0, 2], q[2])
    pa, _, _ = t.tile_heightfield(0, 0, 10)
    pb, _, _ = t.tile_heightfield(1, 0, 10)
    ea = pa[np.isclose(pa[:, 0], grid.SIZE)]
    eb = pb[np.isclose(pb[:, 0], 0.0)]
    assert np.array_equal(ea[np.argsort(ea[:, 1])][:, 1:], eb[np.argsort(eb[:, 1])][:, 1:])


def test_heightfield_topology_and_skirt():
    t = synth()
    pts, counts, idx = t.tile_heightfield(0, 0, 100)
    assert len(pts) == 11 * 11 and len(counts) == 100 and idx.max() < len(pts)
    n_pts, n_counts, n_idx = t.tile_heightfield(0, 0, 100, skirt=5.0)
    assert len(n_counts) == 100 + 40 and n_idx.max() < len(n_pts)
    assert n_pts[:, 2].min() < pts[:, 2].min() - 4
    # faces point up
    a, b, c = pts[idx[0]], pts[idx[1]], pts[idx[2]]
    assert np.cross(b - a, c - b)[2] > 0


def test_flatten_water():
    t = synth()
    river = box(500, 500, 700, 900)
    f = t.flattened([river], 0.0)
    assert np.allclose(f.height([550, 650], [600, 800]), 0.0)
    assert f.height(100.0, 100.0) == t.height(100.0, 100.0)
    assert t.height(550.0, 600.0) > 1  # original untouched


def test_footprint_range():
    t = synth()
    lo, hi = t.footprint_range(Polygon([(100, 100), (200, 100), (200, 150), (100, 150)]))
    assert np.isclose(lo, 0.01 * 100 + 0.02 * 100, atol=1e-3)
    assert np.isclose(hi, 0.01 * 200 + 0.02 * 150, atol=1e-3)


def test_refine_is_conforming_and_keeps_area():
    from scad_city import ground_ctx

    pts = np.array([[0, 0, 0], [40, 0, 0], [40, 30, 0], [0, 30, 0], [20, 15, 0]], dtype=float)
    tris = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]])
    p, t = ground_ctx.refine(pts, tris, 8.0)

    def area(p, t):
        a, b, c = (p[t[:, i]] for i in range(3))
        return 0.5 * np.cross(b - a, c - a)[:, 2]

    assert np.isclose(area(p, t).sum(), 40 * 30) and (area(p, t) > 0).all()  # same surface, same winding
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    assert np.hypot(*(p[e[:, 0], :2] - p[e[:, 1], :2]).T).max() <= 8.0 + 1e-9
    # conforming: every undirected edge is used by at most two triangles (no T-junction splits one edge differently)
    key = np.sort(e, axis=1)
    _, counts = np.unique(key, axis=0, return_counts=True)
    assert counts.max() <= 2


def test_drape_follows_terrain_and_water_walls():
    from scad_city import ground_ctx
    from scad_city.assets.base import Part
    from scad_city.mesh import Raw

    t = synth()
    ground_ctx.set_terrain(t, 100.0, 200.0)
    try:
        r = Raw()
        r.poly([(0, 0, 0.0), (30, 0, 0.0), (30, 30, 0.0), (0, 30, 0.0)])
        (part,) = ground_ctx.drape_parts([Part(r, (1, 1, 1))], lift=0.0)
        p, _ = part.shape.arrays()
        assert np.allclose(p[:, 2], 0.01 * (p[:, 0] + 100) + 0.02 * (p[:, 1] + 200), atol=1e-4)
        w = Raw()
        w.poly([(0, 0, -1.0), (30, 0, -1.0), (30, 0, 0.0), (0, 0, 0.0)])
        (wall,) = ground_ctx.drape_parts([Part(w, (1, 1, 1), wall=(-50.0, 500.0))])
        z = wall.shape.arrays()[0][:, 2]
        assert z.min() == -50.0 and z.max() == 500.0  # bottom at the bed, top raised to the quay minimum
    finally:
        ground_ctx.clear()


def test_flatten_bodies_each_at_its_level_and_crop():
    t = synth()
    a, b = box(100, 100, 200, 200), box(500, 500, 600, 600)
    f = t.flatten_bodies([(a, -3.0), (b, -1.0)])
    assert np.isclose(f.height(150, 150), -3.0) and np.isclose(f.height(550, 550), -1.0)
    assert np.isclose(f.height(900, 900), t.height(900, 900))  # untouched elsewhere
    c = t.crop(300, 300, 700, 700, margin=20)
    assert np.isclose(c.height(450, 520), t.height(450, 520)) and c.nx < t.nx


def test_plinth_walls_reach_below_the_floor():
    from scad_city.assetgen import plinth_parts
    from scad_city.mesh import tessellate

    m = tessellate(plinth_parts([[(-5, -5), (5, -5), (5, 5), (-5, 5)]], 3.0))
    assert np.isclose(m.points[:, 2].min(), -3.0) and np.isclose(m.points[:, 2].max(), 0.0)
    assert (np.abs(m.normals[:, 2]) < 0.1).all()  # walls only: no top, no bottom


def test_tunnels_are_not_surface_roads_or_rails():
    from scad_city import registry

    assert registry.get("road").match({"highway": "primary"})
    assert not registry.get("road").match({"highway": "primary", "tunnel": "yes"})
    assert registry.get("railway").match({"railway": "rail"})
    assert not registry.get("railway").match({"railway": "rail", "tunnel": "yes"})
    assert registry.get("road").osm_params({"highway": "primary", "bridge": "yes"})["bridge"] is True
    assert "bridge" not in registry.get("road").osm_params({"highway": "primary"})


def test_deck_is_straight_between_its_ends():
    from shapely.geometry import LineString

    from scad_city import ground_ctx
    from scad_city.assets.road import Deck

    ground_ctx.set_terrain(synth(), 0.0, 0.0)
    try:
        d = Deck.between_ends(LineString([(100, 100), (500, 100)]))  # z = 0.01 x + 0.02 y at the ends: 3 and 7
        z = d.z(np.array([100.0, 300.0, 500.0]), np.array([100.0, 130.0, 100.0]))
        assert np.allclose(z, [3.0, 5.0, 7.0], atol=1e-3)
    finally:
        ground_ctx.clear()
