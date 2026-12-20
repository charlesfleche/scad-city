"""Invented objects (cars, trucks, people, squirrels, cats) and the animated sun."""

import datetime as dt

import pytest
from pxr import Gf, Usd, UsdLux

from scad_city import registry, sun
from scad_city.assetgen import build_mesh, sample_spec
from scad_city.assets.base import Shape
from scad_city.assets.life_util import LifeContext
from scad_city.util import make_rng

LIFE = ["car", "truck", "person", "squirrel", "cat"]
BUDGET = {"car": (150, 1200), "truck": (150, 2200), "person": (100, 800), "squirrel": (60, 400), "cat": (60, 400)}
MONTREAL = (45.485, -73.562)


@pytest.mark.parametrize("name", LIFE)
def test_variants_named_and_within_budget(name):
    t = registry.get(name)
    names = t.get_variant_names()
    assert not any(n.startswith("variant_") for n in names), "variants need readable names"
    assert len(names) >= 4
    lo, hi = BUDGET[name]
    spec = sample_spec(t, 0)
    for v in range(t.variant_count):
        n = build_mesh(t, spec, v).triangle_count
        assert lo <= n <= hi, (name, names[v], n)


def _street_world(seed=0):
    road = Shape("polyline", [[(0, 0), (60, 0)]], {"highway": "residential", "width": 6.0}, "way/1", "road")
    road1b = Shape("polyline", [[(60, 0), (120, 0)]], {"highway": "residential", "width": 6.0}, "way/4", "road")
    road2 = Shape("polyline", [[(60, -80), (60, 0)]], {"highway": "residential", "width": 6.0}, "way/2", "road")
    road3 = Shape("polyline", [[(60, 0), (60, 80)]], {"highway": "residential", "width": 6.0}, "way/3", "road")
    house = Shape("polygon", [[(10, 8), (24, 8), (24, 20), (10, 20)]], {}, "way/9", "building_residential")
    park = Shape("polygon", [[(70, 10), (110, 10), (110, 50), (70, 50)]], {"landuse": "park"}, "way/8", "ground")
    tree = Shape("point", [[(90, 30)]], {}, "node/1", "tree")
    by = {n: [] for n in registry.all_types()}
    by["road"] += [road, road1b, road2, road3]
    by["building_residential"].append(house)
    by["ground"].append(park)
    by["tree"].append(tree)
    return by


def _generated(seed=0):
    by = _street_world(seed)
    return by, {n: registry.get(n).generate(by, seed) for n in LIFE}


def test_generation_is_deterministic_and_named():
    a = _generated(0)[1]
    b = _generated(0)[1]
    for n in LIFE:
        assert [(s.id, s.rings, s.params) for s in a[n]] == [(s.id, s.rings, s.params) for s in b[n]]
    names = {n: set(registry.get(n).get_variant_names()) for n in LIFE}
    for n in LIFE:
        assert all(s.params["variant"] in names[n] for s in a[n])
    assert len(a["car"]) > 5 and len(a["person"]) > 1


def test_cars_do_not_overlap_and_respect_junctions():
    by, gen = _generated(1)
    pts = [s.rings[0][0] for s in gen["car"]]
    for i, p in enumerate(pts):
        for q in pts[:i]:
            assert (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > 2.0 ** 2
    # no parked car in the junction at (60, 0) (driving ones may cross it)
    for s in gen["car"]:
        if "drive" not in s.id:
            x, y = s.rings[0][0]
            assert (x - 60) ** 2 + y ** 2 > 7 ** 2


def test_cars_are_oriented_along_their_street():
    _, gen = _generated(2)
    for s in gen["car"]:
        if "way/1/" in s.id and "drive" not in s.id:  # the street runs along +X: cars point to +/-X (angle 90 or 270)
            assert abs(s.params["angle"] % 180 - 90) < 6, s.params["angle"]


def test_no_person_inside_a_building():
    by, gen = _generated(3)
    ctx = LifeContext(by, 3)
    for s in gen["person"] + gen["cat"]:
        assert not ctx.in_building(*s.rings[0][0])


def test_creature_variants_cover_species():
    names = registry.get("squirrel").get_variant_names()
    assert any(n.startswith("grey") for n in names) and any(n.startswith("black") for n in names)


# ---- sun --------------------------------------------------------------------------------------
def test_solar_path_of_montreal_in_june():
    lat, lon = MONTREAL
    rise, sset = sun.sun_times(lat, lon, dt.date(2026, 6, 21))
    az_r, el_r = sun.solar_position(lat, lon, rise)
    az_s, _ = sun.solar_position(lat, lon, sset)
    assert 40 < az_r < 65, az_r  # north-east
    assert 295 < az_s < 320, az_s  # north-west
    assert abs(el_r + 0.833) < 0.05
    best = max(sun.solar_position(lat, lon, rise + dt.timedelta(minutes=m))[1] for m in range(0, 16 * 60, 5))
    assert 66.5 < best < 69.0, best
    az_n, _ = sun.solar_position(lat, lon, rise + (sset - rise) / 2)
    assert 160 < az_n < 200  # around solar noon the sun is south


def test_sun_color_whiter_at_noon_than_at_sunrise():
    sunrise, noon = sun.sun_look(0.0, True), sun.sun_look(66.0, True)
    assert sunrise["sun_color"][2] < 0.2 < noon["sun_color"][2]
    assert sunrise["sun_color"][1] < noon["sun_color"][1]
    assert sunrise["sun_power"] < noon["sun_power"]
    assert sunrise["sun_k"] < 2500 < 5000 < noon["sun_k"]
    assert sunrise["sky_color"] != noon["sky_color"] and sunrise["sky_power"] < noon["sky_power"]


def test_sun_layer_time_metadata_and_animation(tmp_path):
    out = tmp_path / "sun.usda"
    lat, lon = MONTREAL
    info = sun.build_sun_layer(out, lat, lon, dt.date(2026, 6, 21), duration=30, fps=60)
    assert info["frames"] == 1800
    st = Usd.Stage.Open(str(out))
    assert st.GetTimeCodesPerSecond() == 60 and st.GetFramesPerSecond() == 60
    assert st.GetStartTimeCode() == 0 and st.GetEndTimeCode() == 1799
    light = st.GetPrimAtPath("/World/lights/sun")
    col = light.GetAttribute("inputs:color")
    assert len(col.GetTimeSamples()) == 1800
    c0, cn = col.Get(0), col.Get(900)
    assert cn[2] > c0[2] + 0.4  # bluer (whiter) at noon than at sunrise
    assert light.GetAttribute("inputs:intensity").Get(0) < light.GetAttribute("inputs:intensity").Get(900)


def test_animated_scene_sublayers_sun_over_scene(tmp_path):
    from scad_city import usdio

    scene = tmp_path / "scene.usda"
    stage = usdio.new_stage(str(scene))
    from pxr import UsdGeom

    UsdGeom.Xform.Define(stage, "/World")
    usdio.add_lights(stage)
    stage.GetRootLayer().Save()
    lat, lon = MONTREAL
    info = sun.build_sun_layer(tmp_path / "sun.usda", lat, lon, dt.date(2026, 6, 21), 2, 12, scene)
    sun.write_animated_scene(tmp_path / "scene_animated.usda", tmp_path / "sun.usda", scene, info["frames"], 12)
    st = Usd.Stage.Open(str(tmp_path / "scene_animated.usda"))
    assert st.GetEndTimeCode() == 23
    # the strongest layer wins: the sun direction follows the path (rising in the east side, south at noon)
    d0 = sun.sun_direction(st, "/World/lights/sun", 0)
    dn = sun.sun_direction(st, "/World/lights/sun", 12)
    assert d0[0] > 0.3 and d0[1] > 0.3 and d0[2] < 0.1  # north-east, at the horizon
    assert dn[1] < 0 and dn[2] > 0.85  # high in the south at noon
    assert UsdLux.DistantLight(st.GetPrimAtPath("/World/lights/sun")).GetColorAttr().Get(0)[2] < 0.3


# ---- boats and ducks (on the water) -----------------------------------------------------------
@pytest.mark.parametrize("name,lo,hi", [("boat", 100, 1500), ("duck", 60, 400)])
def test_water_life_variants_within_budget(name, lo, hi):
    t = registry.get(name)
    assert t.on_water and len(t.get_variant_names()) >= 5
    spec = sample_spec(t, 0)
    for v in range(t.variant_count):
        mesh = build_mesh(t, spec, v)
        assert lo <= mesh.triangle_count <= hi, (name, t.get_variant_names()[v], mesh.triangle_count)
        assert mesh.points[:, 2].min() < -1.3 < mesh.points[:, 2].max()  # hull below, rest above the waterline


def test_boats_and_ducks_float_in_a_canal_and_survive_drop_in_water():
    from scad_city.plan import drop_in_water

    canal = Shape("polygon", [[(0, 0), (480, 0), (480, 40), (0, 40)]], {}, "way/50", "water")
    road = Shape("polyline", [[(0, -30), (480, -30)]], {"highway": "residential", "width": 6.0}, "way/51", "road")
    by = {n: [] for n in registry.all_types()}
    by["water"].append(canal)
    by["road"].append(road)
    boats = registry.get("boat").generate(by, 0)
    by["boat"] = boats
    ducks = registry.get("duck").generate(by, 0)
    by["duck"] = ducks
    assert len(boats) >= 4 and len(ducks) >= 2
    for s in boats + ducks:
        x, y = s.rings[0][0]
        assert 0 < x < 480 and 0 < y < 40
    assert all(abs(s.rings[0][0][1] - 20) < 17 for s in boats)  # 3 m clear of the walls or moored just off a wall
    again = {**by, "boat": [], "duck": []}  # a new dict = a new collision grid
    assert [s.id for s in registry.get("boat").generate(again, 0)] == [s.id for s in boats]
    by["tree"] = [Shape("point", [[(100, 20)]], {}, "node/9", "tree")]
    assert drop_in_water(by, registry.all_types()) == 1
    assert by["boat"] == boats and by["duck"] == ducks


def test_drop_in_water_guards_and_on_water_outside_water():
    from scad_city.plan import drop_in_water

    types = registry.all_types()
    pond = Shape("polygon", [[(0, 0), (50, 0), (50, 50), (0, 50)]], {}, "way/1", "water")
    road = Shape("polyline", [[(-20, 0), (70, 0)]], {"highway": "residential", "width": None}, "way/2", "road")  # width None
    pt = lambda x, y, a, i: Shape("point", [[(x, y)]], {}, i, a)
    by = {n: [] for n in types}
    by["water"], by["road"] = [pond], [road]
    by["tree"] = [pt(25, 25, "tree", "t1"), pt(100, 100, "tree", "t2")]
    by["boat"] = [pt(25, 25, "boat", "b1"), pt(100, 100, "boat", "b2")]  # b2 is on land
    assert drop_in_water(by, types) == 2
    assert [s.id for s in by["tree"]] == ["t2"] and [s.id for s in by["boat"]] == ["b1"]
    by["water"] = []  # canal deactivated: floating props would sit on land
    assert drop_in_water(by, types) == 1 and by["boat"] == []
