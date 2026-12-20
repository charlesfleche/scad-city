"""Projection, registry and randomization."""

import random

import pytest

from scad_city import registry
from scad_city.geo import Projection
from scad_city.util import make_rng

TYPES = list(registry.all_types())


def test_projection_round_trip():
    p = Projection(45.48, -73.56)
    for lat, lon in [(45.48, -73.56), (45.4745, -73.5760), (45.4925, -73.5440)]:
        x, y = p.to_local(lat, lon)
        lat2, lon2 = p.to_latlon(x, y)
        assert (lat2, lon2) == pytest.approx((lat, lon), abs=1e-9)
    assert p.to_local(45.48, -73.56) == (0, 0)
    x, y = p.to_local(45.49, -73.56)
    assert x == 0 and y == pytest.approx(1112, abs=2)  # 0.01 deg of latitude ~ 1.11 km


def test_registry_has_all_builtins():
    expected = {"water", "railway", "road", "building_civic", "building_industrial",
                "building_commercial", "building_residential", "tree", "street_lamp", "bench", "ground"}
    assert expected <= set(TYPES)
    assert "ground" in registry.layers()[:1]
    with pytest.raises(KeyError):
        registry.get("nope")


@pytest.mark.parametrize("name", TYPES)
def test_type_params_well_formed(name):
    t = registry.get(name)
    assert t.name == name and t.layer and t.kind in ("footprint", "instanced", "aggregate")
    assert t.variant_count >= 1
    seen = set()
    for p in t.params:
        assert p.name not in seen
        seen.add(p.name)
        assert p.type in (float, int, str, bool) and p.help
        assert p.parse(p.default) == p.default or p.type is bool
        if p.range:
            assert len(p.range) == 2 and p.range[0] <= p.range[1]
        if p.choices:
            assert p.default in p.choices or p.default is not None
    assert isinstance(t.overpass(), list)
    assert name in t.describe()


@pytest.mark.parametrize("name", TYPES)
def test_randomize_deterministic(name):
    t = registry.get(name)
    a = t.randomize({}, make_rng(0, name, "way/1"))
    b = t.randomize({}, make_rng(0, name, "way/1"))
    assert a == b
    assert set(a) == {p.name for p in t.params}
    # random values respect declared choices/ranges
    for p in t.params:
        if p.choices:
            assert a[p.name] in p.choices
        elif p.range and p.type in (float, int):
            assert p.range[0] <= a[p.name] <= p.range[1]


def test_randomize_differs_per_id_and_osm_wins():
    t = registry.get("tree")
    vals = {tuple(sorted(t.randomize({}, make_rng(0, "tree", f"node/{i}")).items())) for i in range(8)}
    assert len(vals) > 1
    got = t.randomize({"angle": "42"}, random.Random(1))
    assert got["angle"] == 42.0


def test_keep_polygon_service_drop_needs_its_pole():
    from shapely.geometry import Polygon
    from scad_city.assets.base import Shape
    from scad_city.select import _inside

    region = Polygon([(0, 0), (30, 0), (30, 30), (0, 30)])
    drop = lambda a, b: Shape("polyline", [[a, b]], {}, "x", "service_drop")
    assert _inside(drop((5, 5), (20, 5)), region)
    assert not _inside(drop((-10, 5), (20, 5)), region)  # pole outside: no dangling wire


def test_degenerate_boundary_gives_no_cameras():
    from shapely.geometry import LineString, Polygon
    from scad_city.cameras import plan_cameras

    assert plan_cameras(Polygon([(0, 0), (10, 0), (20, 0)]), [], []) == {}
