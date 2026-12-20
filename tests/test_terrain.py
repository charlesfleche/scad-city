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
