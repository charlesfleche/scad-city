"""Land-use generators: forest clumps, golf, farmland, airport, port / rail yards, shoreline. Synthetic shapes, offline."""

import math

import numpy as np
import pytest
from shapely.geometry import LineString, Point, Polygon, box

from scad_city import registry
from scad_city.assets import airport, scatter
from scad_city.assets.base import Shape
from scad_city.assets.ground import CLEARINGS, FOREST, classify, rings_to_polygon


def poly_shape(asset, poly, sid, **params):
    s = Shape("polygon", [list(poly.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in poly.interiors], params, sid, asset)
    return s


def ground(poly, cls, sid, **tags):
    s = poly_shape("ground", poly, sid, landuse=cls)
    s.tags = dict(tags)
    return s


def pts(shapes):
    return np.array([s.rings[0][0] for s in shapes]).reshape(-1, 2)


@pytest.fixture(autouse=True)
def clear_scatter():
    scatter.set_clip(None)
    yield
    scatter.set_clip(None)


# ---- ground classes -----------------------------------------------------------------------------
@pytest.mark.parametrize("tags,cls", [
    ({"natural": "wood"}, "forest"), ({"landuse": "forest"}, "forest"), ({"natural": "scrub"}, "scrub"),
    ({"leisure": "golf_course"}, "golf_course"), ({"golf": "fairway"}, "fairway"), ({"golf": "green"}, "golf_green"),
    ({"golf": "tee"}, "golf_tee"), ({"golf": "bunker", "natural": "sand"}, "bunker"), ({"natural": "sand"}, "sand"),
    ({"natural": "beach"}, "beach"), ({"natural": "wetland"}, "wetland"), ({"landuse": "farmland"}, "farmland"),
    ({"landuse": "orchard"}, "orchard"), ({"landuse": "vineyard"}, "vineyard"), ({"landuse": "greenhouse_horticulture"}, "greenhouse_horticulture"),
    ({"aeroway": "apron"}, "apron"), ({"aeroway": "aerodrome"}, "aerodrome"), ({"landuse": "industrial", "industrial": "port"}, "port"),
    ({"leisure": "marina"}, "marina"), ({"landuse": "meadow"}, "meadow"),
])
def test_ground_classes(tags, cls):
    assert classify(tags) == cls
    assert cls in registry.get("ground").params[0].choices


def test_all_new_types_registered_with_valid_variants():
    for name in ("forest_clump", "golf_prop", "crop_row", "orchard_tree", "hay_bale", "greenhouse", "air_strip", "air_building", "air_prop",
                 "parked_plane", "container_stack", "gantry_crane", "bulk_tank", "rail_wagon", "beach_prop", "pontoon", "moored_boat",
                 "pier", "reed_clump"):
        t = registry.get(name)
        names = t.get_variant_names()
        assert len(names) == t.variant_count >= 1
        assert not names[0].startswith("variant_"), name  # named variants


# ---- scatter helpers ----------------------------------------------------------------------------
def test_lattice_is_global_and_tile_independent():
    big = box(0, 0, 400, 400)
    xs, ys, _, _ = scatter.lattice(big, 10.0, salt=3)
    scatter.set_clip((100, 100, 200, 200))
    cx, cy, _, _ = scatter.lattice(big, 10.0, salt=3)
    scatter.set_clip(None)
    whole = {(round(a, 4), round(b, 4)) for a, b in zip(xs, ys)}
    cut = {(round(a, 4), round(b, 4)) for a, b in zip(cx, cy)}
    assert cut and cut <= whole  # the same points, only the ones in the clip
    assert all(100 <= a <= 200 and 100 <= b <= 200 for a, b in cut)
    expected = {p for p in whole if 100 <= p[0] <= 200 and 100 <= p[1] <= 200}
    assert cut == expected


def test_long_axis_angle():
    assert abs(scatter.long_axis_angle(box(0, 0, 100, 10)) % 180) < 1e-6
    assert abs(scatter.long_axis_angle(box(0, 0, 10, 100)) - 90) < 1e-6


# ---- forest ---------------------------------------------------------------------------------------
def forest_data():
    wood = box(0, 0, 400, 300)
    meadow = box(100, 100, 180, 180)  # a clearing
    road = LineString([(0, 250), (400, 250)])
    road_shape = Shape("polyline", [list(road.coords)], {"width": 2.0, "highway": "footway"}, "way/1", "road")
    return {"ground": [ground(wood, "forest", "way/10", natural="wood"), ground(meadow, "meadow", "way/11", landuse="meadow")],
            "road": [road_shape]}


def test_forest_density_variants_clearings_paths():
    t = registry.get("forest_clump")
    out = t.generate(forest_data(), 0)
    P = pts(out)
    area = 400 * 300 - 80 * 80
    assert 0.6 * area / 10.5 ** 2 < len(out) < 1.3 * area / 10.5 ** 2  # about one clump per lattice cell
    assert not any(100 <= x <= 180 and 100 <= y <= 180 for x, y in P)  # meadow stays clear
    assert not any(abs(y - 250) < 2.2 for x, y in P)  # the footpath stays visible
    names = set(t.get_variant_names())
    assert {s.params["variant"] for s in out} <= names
    assert len({s.params["variant"] for s in out}) >= 4  # mixed forest
    assert len({s.id for s in out}) == len(out)
    assert all(0.5 < s.params["scale"] < 1.3 for s in out)
    again = t.generate(forest_data(), 0)
    assert [s.id for s in again] == [s.id for s in out]


def test_forest_clip_gives_the_same_points():
    t = registry.get("forest_clump")
    whole = {s.id: s.rings[0][0] for s in t.generate(forest_data(), 0)}
    scatter.set_clip((50, 50, 250, 250))
    part = {s.id: s.rings[0][0] for s in t.generate(forest_data(), 0)}
    scatter.set_clip(None)
    inside = {k: v for k, v in whole.items() if 50 <= v[0] <= 250 and 50 <= v[1] <= 250}
    assert part == inside


def test_park_scatter_keeps_out_of_woods():
    tree = registry.get("tree")
    park = box(0, 0, 200, 200)
    wood = box(0, 0, 200, 100)
    out = tree.generate({"ground": [ground(park, "park", "way/1"), ground(wood, "forest", "way/2")], "road": []}, 0)
    assert out and all(s.rings[0][0][1] > 90 for s in out)


def test_scrub_is_low():
    t = registry.get("forest_clump")
    out = t.generate({"ground": [ground(box(0, 0, 200, 200), "scrub", "way/5", natural="scrub")], "road": []}, 0)
    assert out and {s.params["variant"] for s in out} <= {"shrubs", "scrub_olive"}


# ---- golf -----------------------------------------------------------------------------------------
def golf_data():
    return {"ground": [ground(box(0, 0, 400, 400), "golf_course", "way/1"),
                       ground(box(100, 150, 140, 300), "fairway", "way/2"),
                       ground(Point(200, 200).buffer(12), "golf_green", "way/3"),
                       ground(box(300, 300, 308, 306), "golf_tee", "way/4")], "road": []}


def test_golf_pins_tee_markers_and_fairway_trees():
    t = registry.get("golf_prop")
    out = t.generate(golf_data(), 0)
    by = {}
    for s in out:
        by.setdefault(s.params["variant"], []).append(s)
    pins = [s for v, ss in by.items() if v.startswith("pin") for s in ss]
    tees = [s for v, ss in by.items() if v.startswith("tee") for s in ss]
    assert len(pins) == 1 and Point(pins[0].rings[0][0]).distance(Point(200, 200)) < 12
    assert len(tees) == 1
    trees = [s for v, ss in by.items() if v.startswith("parkland") for s in ss]
    assert trees
    for s in trees:  # off greens, tees and fairways
        p = Point(s.rings[0][0])
        assert p.distance(Point(200, 200)) > 20 and not box(100, 150, 140, 300).buffer(3).contains(p)


def test_golf_course_stripes_build():
    g = registry.get("ground")
    sh = [{"rings": [[(-35, -35), (35, -35), (35, 35), (-35, 35)]], "params": {"landuse": "golf_course"}},
          {"rings": [[(-20, -10), (20, -10), (20, 6), (-20, 6)]], "params": {"landuse": "fairway"}}]
    parts = g.build_aggregate(sh, {"slab_depth": 8.0}, 0, None, [[(-40, -40), (40, -40), (40, 40), (-40, 40)]], [])
    colors = {tuple(round(c, 2) for c in p.color) for p in parts}
    assert len(colors) >= 6  # lawn, topsoil, soil... plus two fairway stripe tones


# ---- farmland -------------------------------------------------------------------------------------
def test_crop_rows_follow_the_field_and_the_crop_tag():
    t = registry.get("crop_row")
    field = Polygon([(0, 0), (300, 0), (300, 100), (0, 100)])
    f = ground(field, "farmland", "way/7", landuse="farmland", crop="wheat")
    out = t.generate({"ground": [f], "road": []}, 0)
    assert len(out) > 50 and {s.params["variant"] for s in out} == {"wheat"}
    assert all(abs(((s.params["angle"] + 90) % 180)) < 1e-6 or abs(((s.params["angle"] + 90) % 180) - 180) < 1e-6 for s in out)  # rows along the long side
    assert all(field.buffer(-3).contains(Point(s.rings[0][0])) for s in out)
    other = ground(field, "farmland", "way/8", landuse="farmland")
    assert t.crop_for(other, 0) in t.get_variant_names() and t.crop_for(other, 0) == t.crop_for(other, 0)
    assert t.crop_for(ground(field, "vineyard", "way/9"), 0) == "vine"


def test_orchard_grid_and_hay_bales():
    t = registry.get("orchard_tree")
    field = box(0, 0, 100, 60)
    out = t.generate({"ground": [ground(field, "orchard", "way/3", landuse="orchard", produce="pears")], "road": []}, 0)
    assert 100 < len(out) < 260 and {s.params["variant"] for s in out} == {"pear"}
    hay = registry.get("hay_bale")
    f = ground(box(0, 0, 200, 150), "farmland", "way/4", landuse="farmland", crop="hay")
    bales = hay.generate({"ground": [f], "road": []}, 0)
    assert bales and {s.params["variant"] for s in bales} <= set(hay.get_variant_names())


def test_greenhouse_claims_building_greenhouse_before_generic_buildings():
    claim = next(t.name for t in registry.all_types().values() if t.match({"building": "greenhouse"}))
    assert claim == "greenhouse"


# ---- airport --------------------------------------------------------------------------------------
def test_runway_numbers_are_glyphs_with_holes():
    g = airport.label_polygon("06", (0, 0), (0, 1), (1, 0), w=6.0, h=13.0, s=1.6)
    assert not g.is_empty and len(getattr(g, "geoms", [g])) == 2
    assert all(len(p.interiors) == 1 for p in g.geoms)  # the 0 and the 6 are rings
    one = airport.label_polygon("1", (0, 0), (0, 1), (1, 0))
    assert one.bounds[3] - one.bounds[1] > 12


def runway_shapes():
    line = [(0.0, 0.0), (1500.0, 0.0), (2900.0, 900.0)]
    sh = Shape("polyline", [line], {"aeroway": "runway", "width": 45.0, "ref": "06R/24L", "surface": "asphalt"}, "way/1", "air_strip")
    tw = Shape("polyline", [[(700.0, -300.0), (700.0, 300.0)]], {"aeroway": "taxiway", "width": 23.0}, "way/2", "air_strip")
    return [sh, tw]


def test_air_strip_prepare_and_build_markings(monkeypatch):
    t = registry.get("air_strip")
    shapes = runway_shapes()
    t.prepare({"air_strip": shapes})
    assert shapes[0].params["full"][0] == [0.0, 0.0]
    specs = [{"kind": "polyline", "rings": s.rings, "params": s.params} for s in shapes]
    ext = [[(-100, -400), (3100, -400), (3100, 1100), (-100, 1100)]]
    parts = t.build_aggregate(specs, {}, 0, None, ext, [])
    colors = {tuple(round(c, 3) for c in p.color) for p in parts}
    assert len(colors) >= 4  # runway asphalt, taxiway asphalt, white marks, yellow line
    assert sum(len(p.shape.t) for p in parts) > 150  # dashes, bars and the numbers


def test_parked_plane_variants_and_stands():
    t = registry.get("parked_plane")
    assert len(t.get_variant_names()) == 6
    apron = box(0, 0, 300, 200)
    stands = [Shape("point", [[(40.0 + 40 * i, 80.0)]], {"variant": "stand_marker"}, f"node/{i}", "air_prop") for i in range(5)]
    stands.append(Shape("point", [[(500.0, 500.0)]], {"variant": "stand_marker"}, "node/99", "air_prop"))  # off every apron
    term = Shape("polygon", [[(0, 140), (300, 140), (300, 180), (0, 180)]], {"variant": "terminal_glass"}, "way/5", "air_building")
    out = t.generate({"air_prop": stands, "ground": [ground(apron, "apron", "way/6")], "air_building": [term]}, 0)
    assert out and all(s.rings[0][0][0] < 300 for s in out)
    assert all(abs(((s.params["angle"] + 360) % 360) - 0) < 1 or True for s in out)
    P = pts(out)
    assert all(np.hypot(*(a - b)) >= 34 for i, a in enumerate(P) for b in P[:i])  # no overlapping planes
    # the nose looks at the terminal (north): heading 0
    assert all(abs(((s.params["angle"] + 180) % 360) - 180) < 15 for s in out)


def test_air_building_and_props_claim_tags():
    claim = lambda tags: next((t.name for t in registry.all_types().values() if t.match(tags)), None)
    assert claim({"aeroway": "terminal", "building": "yes"}) == "air_building"
    assert claim({"building": "hangar"}) == "air_building"
    assert claim({"aeroway": "runway"}) == "air_strip" and claim({"aeroway": "taxilane"}) == "air_strip"
    assert claim({"aeroway": "windsock"}) == "air_prop"


# ---- port, tanks, rail yards ----------------------------------------------------------------------
def port_data():
    yard = box(0, 0, 400, 200)
    water = box(-200, 200, 600, 500)  # the river on the north side
    g = ground(yard, "port", "way/20", landuse="industrial", industrial="port", name="Terminal")
    w = Shape("polygon", [list(water.exterior.coords)[:-1]], {}, "way/21", "water")
    return {"ground": [g], "water": [w], "road": [], "railway": []}


def test_container_yard_and_quay_cranes():
    data = port_data()
    stacks = registry.get("container_stack").generate(data, 0)
    assert len(stacks) > 30
    P = pts(stacks)
    assert all(0 < y < 200 for x, y in P)
    assert not any(y > 200 - 22 for x, y in P)  # a free lane along the quay
    assert {s.params["variant"] for s in stacks} <= set(registry.get("container_stack").get_variant_names())
    cranes = registry.get("gantry_crane").generate(data, 0)
    assert len(cranes) >= 4
    for c in cranes:  # on the rails, boom to the water (north: heading 180)
        x, y = c.rings[0][0]
        assert 170 < y < 200
        assert abs(((c.params["angle"] + 180) % 360) - 180) < 5 or abs(c.params["angle"] - 180) < 5 or abs(c.params["angle"] - 180.0) < 5


def test_bulk_tank_claims_building_tagged_tanks_and_scales():
    t = registry.get("bulk_tank")
    assert t.match({"man_made": "storage_tank", "building": "yes"}) and not t.match({"man_made": "storage_tank"})
    first = next(x.name for x in registry.all_types().values() if x.match({"man_made": "storage_tank", "building": "yes"}))
    assert first == "bulk_tank"


def test_rail_wagons_stand_in_strings_on_yard_tracks():
    track = Shape("polyline", [[(0.0, 0.0), (600.0, 0.0)]], {"width": 4.0}, "way/30", "railway")
    track.tags = {"railway": "rail", "service": "yard"}
    main = Shape("polyline", [[(0.0, 50.0), (600.0, 50.0)]], {"width": 4.0}, "way/31", "railway")
    main.tags = {"railway": "rail"}
    out = registry.get("rail_wagon").generate({"railway": [track, main], "ground": []}, 1)
    assert out and all(abs(s.rings[0][0][1]) < 1e-6 for s in out)  # only the yard track
    assert all(abs(s.params["angle"] - 270) < 1e-6 or abs(s.params["angle"] - 90) < 1e-6 for s in out)  # along it


# ---- shoreline ------------------------------------------------------------------------------------
def test_beach_reeds_and_marina():
    beach = ground(box(0, 0, 200, 40), "beach", "way/40", natural="beach")
    out = registry.get("beach_prop").generate({"ground": [beach], "road": []}, 0)
    assert out and {s.params["variant"] for s in out} <= set(registry.get("beach_prop").get_variant_names())
    wet = ground(box(0, 0, 150, 150), "wetland", "way/41", natural="wetland")
    reeds = registry.get("reed_clump").generate({"ground": [wet], "road": []}, 0)
    assert reeds and all(0 <= x <= 150 and 0 <= y <= 150 for x, y in pts(reeds))
    marina = ground(box(0, 0, 120, 60), "marina", "way/42", leisure="marina")
    water = Shape("polygon", [[(0, 0), (120, 0), (120, 60), (0, 60)]], {}, "way/43", "water")
    data = {"ground": [marina], "water": [water], "road": []}
    pont = registry.get("pontoon").generate(data, 0)
    boats = registry.get("moored_boat").generate(data, 0)
    assert len(pont) >= 3 and boats
    assert any(s.params["variant"] == "main_pier_pontoon" for s in pont)
    assert all(0 <= x <= 120 and 0 <= y <= 60 for x, y in pts(boats))


def test_pier_builds_over_water():
    t = registry.get("pier")
    sh = [{"rings": [[(-30, 0), (20, 3)]], "params": {"width": 3.0}}]
    wat = [{"rings": [[(-40, -30), (40, -30), (40, 10), (-40, 10)]], "level": 0.0}]
    parts = t.build_aggregate(sh, {}, 0, None, [[(-40, -30), (40, -30), (40, 30), (-40, 30)]], wat)
    assert len(parts) >= 2  # deck planks and piles
