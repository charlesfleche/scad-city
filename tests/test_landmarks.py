"""The manual-placement layer (scenes/placements.usda): `scad-city place`, composition over the selection, the plan."""

import json

from pxr import Usd

from scad_city import grid, placements

from test_scene import POLY, TILE, TP, _items, _ll, area, planned  # noqa: F401  (fixtures)


def test_place_writes_prim_in_the_right_tile(area, cli):  # noqa: F811
    lat, lon = _ll(-10, 0)
    cli("place", "add", "landmark_cross", "--name", "the_cross", "--lat", lat, "--lon", lon, "--heading", 30, "--variant", "lit_purple")
    stage = Usd.Stage.Open(str(area / "scenes/placements.usda"))
    p = stage.GetPrimAtPath(f"{TP}/landmarks/the_cross")
    assert p and p.GetAttribute("city:asset").Get() == "landmark_cross"
    assert p.GetAttribute("city:variant").Get() == "lit_purple" and p.GetAttribute("city:angle").Get() == 30
    tx = p.GetAttribute("xformOp:translate").Get()  # tile-local, z left to the terrain
    assert 0 <= tx[0] < grid.SIZE and tx[2] == 0
    assert placements.list_placements()[0]["lat"] == lat
    cli("place", "add", "landmark_cross", "--name", "the_cross", "--lat", lat, "--lon", lon)  # same name: replaced
    assert len(placements.list_placements()) == 1


def test_placement_layer_wins_and_the_plan_builds_the_landmark(planned, cli):  # noqa: F811
    root, _ = planned
    lat, lon = _ll(-10, 0)
    cli("place", "add", "landmark_cross", "--name", "the_cross", "--lat", lat, "--lon", lon, "--variant", "lit_white", "--scale", "2")
    far = grid.projection().to_latlon(grid.SIZE * 5, grid.SIZE * 5)  # another tile: ignored by this area
    cli("place", "add", "landmark_cartier", "--name", "far_away", "--lat", far[0], "--lon", far[1])
    cli("place", "over", "way_1", "--area", "unit", "--deactivate")  # the strongest layer deactivates an OSM building
    res = cli("plan", "scenes/unit/scene.usda")
    assert "building_residential" not in res.output  # way_1 is gone (it was the only one)
    assert "landmark_cross=1" in res.output and "landmark_cartier" not in res.output
    it = next(i for i in _items(root)["items"] if i["path"].endswith("the_cross/render"))
    assert it["variant"] == "lit_white" and it["position"][:2] == [0.0, 0.0] and it["scale"] == 2.0 and it["layer"] == "landmarks" and it["type"] == "landmark_cross"
    scene = json.loads((root / "build/unit/params/scene.json").read_text())
    assert scene["placements"].endswith("scenes/placements.usda") and "lm_the_cross" in scene["cameras"]  # one close-up camera each


def test_place_over_swaps_the_asset_type(planned, cli):  # noqa: F811
    root, _ = planned
    cli("place", "over", "way_1", "--area", "unit", "--asset", "landmark_peck")
    res = cli("plan", "scenes/unit/scene.usda")
    assert "landmark_peck=1" in res.output and "building_residential" not in res.output
