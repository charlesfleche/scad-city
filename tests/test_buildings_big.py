"""Towers, large buildings, stadium and cemetery props: who claims which OSM element, and the geometry limits."""

import json
import random

from shapely.geometry import Polygon

from scad_city import registry
from scad_city.assetgen import build_mesh, sample_spec
from scad_city.assets import building_tower
from scad_city.assets.base import Shape


def claim(tags):
    for t in registry.all_types().values():
        if t.match(tags):
            return t.name
    return None


def test_claims():
    assert claim({"building": "office", "height": "120"}) == "building_tower"
    assert claim({"building": "yes", "building:levels": "12"}) == "building_tower"
    assert claim({"building": "apartments", "building:levels": "9"}) == "building_residential"
    assert claim({"building": "church", "height": "60"}) == "building_civic"  # steeples stay with the church type
    assert claim({"building": "retail", "name": "Mall"}) == "building_large"  # big ones are decided in to_guide by area
    assert claim({"building": "stadium", "name": "Stade olympique"}) == "stadium"
    assert claim({"building": "office", "height": "165", "name": "Tour de Montréal"}) == "olympic_tower"
    assert claim({"building": "hospital"}) == "building_large"
    assert claim({"building": "silo", "height": "40"}) == "silo"


def test_use_and_variants():
    t = registry.get("building_tower")
    rng = random.Random(1)
    assert t.osm_params({"building": "apartments", "height": "100"})["use"] == "residential"
    assert t.variant_names[t.default_variant({"use": "residential", "height": 100.0}, rng)].startswith("residential")
    assert t.variant_names[t.default_variant({"use": "office"}, rng)].startswith("office")


def test_mapped_parts_are_used_when_they_cover_the_outline():
    poly = Polygon([(-20, -20), (20, -20), (20, 20), (-20, 20)])
    ring = [[-20, -20], [20, -20], [20, 20], [-20, 20]]
    tower = [[-10, -10], [10, -10], [10, 10], [-10, 10]]
    vols = building_tower.volumes_of(json.dumps([[0, 100, tower], [0, 20, ring]]), poly, 100.0, 30)
    assert len(vols) == 2 and max(v[1] for v in vols) == 100
    assert len(building_tower.volumes_of(json.dumps([[0, 20, ring]]), poly, 100.0, 30)) == 1  # tower body not mapped: outline
    assert len(building_tower.volumes_of("", poly, 100.0, 30)) == 1


def test_large_hands_small_buildings_back(tmp_path):
    from scad_city.geo import Projection
    from scad_city.osm import OsmData

    proj = Projection(45.5, -73.6)

    def square(m):  # lat/lon square of about m x m meters
        d = m / 111000.0 / 2
        pts = [(45.5 - d, -73.6 - d), (45.5 - d, -73.6 + d), (45.5 + d, -73.6 + d), (45.5 + d, -73.6 - d), (45.5 - d, -73.6 - d)]
        nodes = [{"type": "node", "id": i + 1, "lat": la, "lon": lo} for i, (la, lo) in enumerate(pts)]
        way = {"type": "way", "id": 10, "nodes": [1, 2, 3, 4, 1], "tags": {"building": "retail"}}
        return OsmData({"elements": nodes + [way]}), way

    t = registry.get("building_large")
    osm, way = square(40)
    assert [s.asset for s in t.to_guide(way, osm, proj)] == ["building_commercial"]
    osm, way = square(150)
    assert [s.asset for s in t.to_guide(way, osm, proj)] == ["building_large"]


def test_triangle_budget_of_huge_footprints():
    t = registry.get("building_large")
    spec = sample_spec(t, 0)
    ring = [(-400, -300), (400, -300), (400, 300), (-400, 300)]  # 480 000 m2
    spec["params"]["footprint"] = [ring]
    for v in range(t.variant_count):
        assert build_mesh(t, spec, v).triangle_count < 12000


def test_gravestones_stay_in_the_cemetery_and_off_buildings():
    t = registry.get("gravestone")
    cem = Shape("polygon", [[(0, 0), (200, 0), (200, 120), (0, 120)]], {"landuse": "cemetery"}, "way/1", "ground")
    bld = Shape("polygon", [[(50, 50), (80, 50), (80, 80), (50, 80)]], {}, "way/2", "building_civic")
    out = t.generate({"ground": [cem], "building_civic": [bld]}, 0)
    assert 100 < len(out) <= 20000
    assert all(0 < s.rings[0][0][0] < 200 and 0 < s.rings[0][0][1] < 120 for s in out)
    assert not any(50 <= s.rings[0][0][0] <= 80 and 50 <= s.rings[0][0][1] <= 80 for s in out)
    assert {s.params["variant"] for s in out} <= set(t.variant_names)
    assert out == t.generate({"ground": [cem], "building_civic": [bld]}, 0)  # deterministic
