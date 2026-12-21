"""Sheets, the OSM guide layer, selection, plan and the final scene, end to end on tiny data."""

import json
import math

import pytest
from pxr import Sdf, Usd, UsdGeom

from scad_city import grid, guide, registry, usdio
from scad_city.geo import Projection

LAT0, LON0 = 45.4805, -73.5595  # center of the test bbox
BBOX = "45.4800,-73.5600,45.4810,-73.5590"
TILE = grid.tile_name_of(*grid.projection().to_local(LAT0, LON0))  # the whole test area is inside one tile
TP = f"/World/tiles/{TILE}"  # prim path of the tile
ORIGIN = grid.origin_of_name(TILE)
CENTER = tuple(c - o for c, o in zip(grid.projection().to_local(LAT0, LON0), ORIGIN))  # bbox center, tile-local


def _tris(stage, path="/"):
    n = 0
    for p in Usd.PrimRange(stage.GetPrimAtPath(path), Usd.TraverseInstanceProxies()):
        if p.IsA(UsdGeom.Mesh) and UsdGeom.Imageable(p).ComputePurpose() in ("default", "render"):
            n += len(UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get())
    return n


def _samples(stage):
    """The randomized samples of a sheet (instanced sheets may also show the library variants)."""
    return [p for p in stage.GetPrimAtPath("/World/items").GetChildren()
            if p.GetName().startswith("item")]


def test_sheet_and_update_rereads_stored_params(cli, tmp_path):
    out = tmp_path / "tree.usda"
    cli("sheet", "tree", "-n", "4", "--seed", "2", "-p", "height=10", "-o", out)
    meta = usdio.get_layer_meta(out)
    assert meta["kind"] == "sheet" and meta["type"] == "tree"
    assert int(meta["n"]) == 4 and int(meta["seed"]) == 2 and meta["overrides"] == {"height": "10"}
    stage = Usd.Stage.Open(str(out))
    items = _samples(stage)
    assert len(items) == 4
    assert items[0].GetCustomDataByKey("scad_city")["type"] == "tree"
    names = registry.get("tree").get_variant_names()
    assert any(n in items[0].GetName() for n in names)  # cells are labelled with the variant name
    assert stage.GetPrimAtPath("/World/cameras/iso")
    del stage, items  # release the layer: --update rewrites the file

    res = cli("sheet", "--update", out, "-p", "scale=1.1")
    assert str(out) in res.output
    after = usdio.get_layer_meta(out)
    assert int(after["n"]) == 4 and int(after["seed"]) == 2
    assert after["overrides"]["height"] == "10"
    assert len(_samples(Usd.Stage.Open(str(out)))) == 4


def test_sheet_regen(cli, tmp_path):
    out = tmp_path / "bench.usda"
    cli("sheet", "bench", "-n", "3", "-o", out)
    cli("regen", out)
    assert len(_samples(Usd.Stage.Open(str(out)))) == 3


# ---- a tiny synthetic area -----------------------------------------------------------------
def _ll(x, y):
    """meters (x east, y north of the bbox center) -> lat, lon"""
    return Projection(LAT0, LON0).to_latlon(x, y)


def _osm_json():
    elements, nid = [], [100]

    def way(wid, pts, tags, closed=True):
        ids = []
        for x, y in pts + ([pts[0]] if closed else []):
            nid[0] += 1
            lat, lon = _ll(x, y)
            elements.append({"type": "node", "id": nid[0], "lat": lat, "lon": lon})
            ids.append(nid[0])
        elements.append({"type": "way", "id": wid, "nodes": ids, "tags": tags})

    def node(i, x, y, tags):
        lat, lon = _ll(x, y)
        elements.append({"type": "node", "id": i, "lat": lat, "lon": lon, "tags": tags})

    rect = lambda x, y, w, h: [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    way(1, rect(-30, -10, 12, 20), {"building": "yes", "height": "11"})         # inside
    way(2, rect(40, -10, 12, 20), {"building": "yes"})                           # outside the polygon
    way(3, rect(18, -10, 12, 20), {"building": "yes"})                           # straddles its edge
    way(4, [(-50, 25), (50, 25)], {"highway": "residential"}, closed=False)      # crosses the edge
    way(5, rect(-45, -35, 30, 15), {"leisure": "park"})                          # ground
    for i, (x, y) in enumerate([(-5, 0), (5, 4), (45, 0)]):
        node(10 + i, x, y, {"natural": "tree"})
    return {"elements": elements, "scad_city": {"bbox": [float(v) for v in BBOX.split(",")]}}


# keeps x in [-40, 25]: way_1 inside, way_3 straddles, way_2 outside; tree node_12 outside
POLY = " ".join("%.7f,%.7f" % _ll(x, y) for x, y in [(-40, -40), (25, -40), (25, 40), (-40, 40)])


@pytest.fixture
def area(tmp_path, cli, monkeypatch):
    """scenes/unit/osm.usda fetched (offline) from the synthetic OSM data, in a scratch cwd."""
    monkeypatch.chdir(tmp_path)
    cache = tmp_path / "build/osm/unit.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps(_osm_json()))
    cli("import", "--area", "unit")
    return tmp_path


def _active(stage, name_or_path):
    prims = [p for p in stage.Traverse() if p.GetName() == name_or_path]
    return bool(prims)


def test_fetch_writes_guide_layer(area):
    stage = Usd.Stage.Open(str(area / "scenes/unit/osm.usda"))
    assert UsdGeom.GetStageUpAxis(stage) == "Z" and UsdGeom.GetStageMetersPerUnit(stage) == 1.0
    assert stage.GetDefaultPrim().GetPath() == "/World"
    meta = usdio.get_layer_meta(area / "scenes/unit/osm.usda")
    assert meta["area"] == "unit" and meta["origin"] == pytest.approx([grid.ORIGIN_LAT, grid.ORIGIN_LON])
    assert len(meta["bbox"]) == 4 and (area / f"scenes/unit/osm/{TILE}.usdc").exists()  # one OSM layer per tile
    tile = stage.GetPrimAtPath(TP)
    assert Usd.ModelAPI(tile).GetKind() == "assembly"
    assert tuple(tile.GetAttribute("xformOp:translate").Get()) == pytest.approx((*ORIGIN, 0))  # south-west corner

    b = stage.GetPrimAtPath(f"{TP}/residential/way_1")
    assert b.GetAttribute("city:asset").Get() == "building_residential"
    assert b.GetAttribute("city:osmId").Get() == "way/1"
    assert b.GetAttribute("city:height").Get() == 11.0  # typed (double), only what OSM knows
    assert b.GetCustomDataByKey("scad_city:tags")["building"] == "yes"
    mesh = UsdGeom.Mesh(b.GetChild("guide").GetPrim())
    assert UsdGeom.Imageable(mesh).GetPurposeAttr().Get() == "guide"
    assert all(abs(p[2] - mesh.GetPointsAttr().Get()[0][2]) < 1e-6 for p in mesh.GetPointsAttr().Get())  # flat
    assert len(mesh.GetFaceVertexCountsAttr().Get()) == 2  # a rectangle: two triangles
    assert mesh.GetDisplayColorPrimvar().Get()

    # geometry is tile-local: the building (centered 15 m west of the bbox center) is at about CENTER - 24 m
    cx = sum(p[0] for p in b.GetAttribute("city:outline").Get()) / 4
    assert cx == pytest.approx(CENTER[0] - 24, abs=0.1) and 0 <= cx < grid.SIZE
    road = stage.GetPrimAtPath(f"{TP}/roads/way_4")
    assert len(road.GetAttribute("city:centerline").Get()) == 2 and road.GetAttribute("city:highway").Get() == "residential"
    tree = stage.GetPrimAtPath(f"{TP}/vegetation/node_10")
    assert tuple(tree.GetAttribute("xformOp:translate").Get())[:2] == pytest.approx((CENTER[0] - 5, CENTER[1]), abs=0.02)
    # generated elements (lamps along the road, trees in the park) are prims too
    gen = [p for p in stage.GetPrimAtPath(f"{TP}/street_furniture").GetChildren() if p.GetName().startswith("gen_")]
    assert gen and gen[0].GetAttribute("city:asset").Get() == "street_lamp"
    assert gen[0].GetAttribute("city:osmId").Get().startswith("gen/")


def test_guide_polygon_holes(tmp_path):
    from scad_city.assets.base import Shape

    outer = [(0, 0), (20, 0), (20, 20), (0, 20)]
    hole = [(5, 5), (5, 15), (15, 15), (15, 5)]
    pts, tris = guide.triangulate([outer, hole])
    area = sum(abs((pts[b][0] - pts[a][0]) * (pts[c][1] - pts[a][1]) - (pts[c][0] - pts[a][0]) * (pts[b][1] - pts[a][1])) / 2
               for a, b, c in tris)
    assert area == pytest.approx(400 - 100)  # the hole is cut out
    shape = Shape("polygon", [[(x + 1970, y + 10) for x, y in outer], [(x + 1970, y + 10) for x, y in hole]],
                  {"landuse": "park"}, "way/9", "ground")  # centroid in tile t_ep01_np00
    guide.write_osm_layer(tmp_path, {"ground": [shape]}, {"origin": [45, -73], "bbox": [0, 0, 1, 1], "area": "t"})
    back = guide.read_scene(tmp_path / "osm.usda").shapes
    assert len(back) == 1 and len(back[0].rings) == 2 and back[0].params == {"landuse": "park"}
    assert back[0].prim.startswith("/World/tiles/t_ep01_np00/ground/")
    assert back[0].rings[0][0] == pytest.approx((1970, 10), abs=1e-3)  # read back in island meters


def test_select_keep_polygon(area, cli):
    sel = area / "scenes/unit/scene.usda"
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    stage = Usd.Stage.Open(str(sel))
    got = lambda n: _active(stage, n)
    assert got("way_1") and not got("way_2") and not got("way_3")  # footprints must be fully inside
    assert got("way_4") and got("way_5")  # lines / landuse kept when they intersect (clipped at plan time)
    assert got("node_10") and not got("node_12")  # points by position
    b = stage.GetPrimAtPath("/World/boundary")
    assert b.GetAttribute("city:asset").Get() == "boundary"
    assert UsdGeom.Imageable(b.GetChild("guide")).GetPurposeAttr().Get() == "guide"
    # the OSM layer itself is untouched: viewing it alone shows everything
    assert _active(Usd.Stage.Open(str(area / "scenes/unit/osm.usda")), "way_2")


def test_select_preserves_manual_opinions_and_replaces_polygon(area, cli):
    sel = area / "scenes/unit/scene.usda"
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    cli("select", "--area", "unit", "--set", "way_1", "height=30", "--deactivate", "way/5", "--activate", "way_2")
    # a new polygon (x in [-40, 60]) replaces the previous deactivations only
    poly2 = " ".join("%.7f,%.7f" % _ll(x, y) for x, y in [(-40, -40), (60, -40), (60, 40), (-40, 40)])
    cli("select", "--area", "unit", "--keep-polygon", poly2)
    stage = Usd.Stage.Open(str(sel))
    assert _active(stage, "way_2") and _active(stage, "way_3") and _active(stage, "node_12")  # now inside
    assert not _active(stage, "way_5")  # manual deactivation survived
    assert stage.GetPrimAtPath(f"{TP}/residential/way_1").GetAttribute("city:height").Get() == 30.0
    # the manual re-activation of way_2 is explicit, so a polygon that excludes it keeps it
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    stage = Usd.Stage.Open(str(sel))
    assert _active(stage, "way_2") and not _active(stage, "way_3")
    text = sel.read_text()
    assert text.count('def Xform "boundary"') == 1  # one boundary, replaced each time
    # unknown prims / params are errors with a message, not tracebacks
    assert cli("select", "--area", "unit", "--deactivate", "way_999", ok=False).exit_code != 0
    assert cli("select", "--area", "unit", "--set", "way_1", "variant=nope", ok=False).exit_code != 0


@pytest.fixture
def planned(area, cli):
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    res = cli("plan", "scenes/unit/scene.usda")
    return area, res


def _items(root, area="unit", tile=TILE):
    return json.loads((root / f"build/{area}/params/tiles/{tile}.json").read_text())


def test_plan_reads_active_prims_and_writes_files(planned, cli):
    root, res = planned
    assert "tree=2" in res.output  # node_12 is outside
    assert "building_residential=1" in res.output  # way_1 only (way_2 is outside, way_3 straddles the edge)
    ninja = (root / "build/unit/scene.ninja").read_text()
    assert "build/unit/scene/scene.usda" in ninja and "sheets/tree.usda" in ninja
    assert f"build tile_{TILE}: phony build/unit/scene/tiles/{TILE}.usda" in ninja  # one target per tile
    spec = json.loads((root / f"build/unit/params/building_residential/{TILE}/way_1.json").read_text())
    assert spec["params"]["height"] == 11.0 and spec["origin"] and spec["tile"] == TILE
    tile = _items(root)
    assert not [i for i in tile["items"] if "node_10" in i["path"]]  # points are not items: they are instancer points
    (trees,) = [i for i in tile["instancers"] if i["type"] == "tree"]
    assert trees["name"] == "tree_instancer" and trees["layer"] == "vegetation"
    assert sorted(trees["ids"]) == [10, 11] and len(trees["proto"]) == len(trees["positions"]) == 2  # ids = OSM node ids
    house = next(i for i in tile["items"] if i["path"].endswith("way_1/render"))
    assert house["position"][0] == pytest.approx(CENTER[0] - 24, abs=0.1)  # tile-local, not island meters
    assert tile["proxy"]["buildings"] and tile["proxy"]["ground"]  # the tile proxy is planned with the tile
    ground = json.loads((root / f"build/unit/params/ground/{TILE}/ground_{TILE}.json").read_text())
    assert all(abs(x) < 2 * grid.SIZE for ring in ground["extent"] for x, y in ring)  # tile-local coordinates
    scene = json.loads((root / "build/unit/params/scene.json").read_text())
    assert scene["selection"].endswith("scenes/unit/scene.usda") and scene["tiles"] == [TILE]
    cli("plan", "scenes/unit/scene.usda", "--depfile", root / "dep.d")  # ninja learns about osm.usda here
    assert "scenes/unit/osm.usda" in (root / "dep.d").read_text()


def test_plan_is_deterministic_and_incremental(planned, cli):
    root, _ = planned
    f = root / f"build/unit/params/tiles/{TILE}.json"
    before, mtime = f.read_text(), f.stat().st_mtime_ns
    cli("plan", "scenes/unit/scene.usda")
    assert f.read_text() == before and f.stat().st_mtime_ns == mtime  # untouched when unchanged
    # a parameter override reaches the spec of that building only
    cli("select", "--area", "unit", "--set", "way_1", "height=30")
    cli("plan", "scenes/unit/scene.usda")
    spec = json.loads((root / f"build/unit/params/building_residential/{TILE}/way_1.json").read_text())
    assert spec["params"]["height"] == 30.0


def _build_all(cli, root, area="unit"):
    b = root / f"build/{area}"
    cli("asset", b / "params/tree/tree.json", "-o", b / "assets/tree/tree.usda")
    cli("asset", b / f"params/building_residential/{TILE}/way_1.json", "-o", b / f"assets/building_residential/{TILE}/way_1.usda")
    tile = b / f"scene/tiles/{TILE}.usda"
    cli("tile", b / f"params/tiles/{TILE}.json", "-o", tile)
    cli("scene", b / "params/scene.json", tile, "-o", b / "scene/scene.usda")
    return b / "scene/scene.usda"


def test_final_scene_composition(planned, cli):
    root, _ = planned
    scene = _build_all(cli, root)
    stage = Usd.Stage.Open(str(scene))
    layers = [l.identifier for l in stage.GetLayerStack()]
    subs = list(stage.GetRootLayer().subLayerPaths)
    assert subs[-1].endswith("scenes/unit/scene.usda") and subs[0].endswith(f"tiles/{TILE}.usda")  # selection last = weakest
    assert any(l.endswith("osm.usda") for l in layers) and any(l.endswith(f"osm/{TILE}.usdc") for l in layers)

    # render geometry lives under the OSM prim; the OSM guide is still there but is a guide
    b = stage.GetPrimAtPath(f"{TP}/residential/way_1")
    assert _tris(stage, f"{TP}/residential/way_1") > 0
    render = b.GetChild("render")
    assert render and UsdGeom.Imageable(render).ComputePurpose() == "render"
    assert UsdGeom.Imageable(b.GetChild("guide")).ComputePurpose() == "guide"
    counts = usdio.triangle_counts(scene)
    assert counts["residential"] == _tris(stage, f"{TP}/residential")  # proxies not counted
    assert usdio.proxy_triangles(stage) > 0

    # the trees are ONE PointInstancer per tile and type, prototypes under it, ids = OSM node ids
    inst = UsdGeom.PointInstancer(stage.GetPrimAtPath(f"{TP}/vegetation/tree_instancer"))
    assert inst and sorted(inst.GetIdsAttr().Get()) == [10, 11]
    assert counts["vegetation"] == _inst_tris(stage, inst) > 0
    assert not stage.GetPrimAtPath(f"{TP}/vegetation/node_10/render")  # no per-prim render child any more
    # a point deactivated in the selection layer is dropped at the next plan
    del stage, inst
    cli("select", "--area", "unit", "--deactivate", "node_10")
    cli("plan", "scenes/unit/scene.usda")
    scene = _build_all(cli, root)
    stage = Usd.Stage.Open(str(scene))
    assert not stage.GetPrimAtPath(f"{TP}/vegetation/node_10").IsActive()
    assert list(UsdGeom.PointInstancer(stage.GetPrimAtPath(f"{TP}/vegetation/tree_instancer")).GetIdsAttr().Get()) == [11]


def _inst_tris(stage, inst):
    """Triangles of one instancer: prototype triangles x points of that prototype."""
    import numpy as np

    idx = np.bincount(np.asarray(inst.GetProtoIndicesAttr().Get()), minlength=len(inst.GetPrototypesRel().GetTargets()))
    return sum(int(c) * _tris(stage, str(t)) for t, c in zip(inst.GetPrototypesRel().GetTargets(), idx))


def test_instancer_ids_selection_layer_hides_single_point(planned, cli):
    """invisibleIds / inactiveIds authored in the (weaker) selection layer address single points."""
    root, _ = planned
    scene = _build_all(cli, root)
    sel = root / "scenes/unit/scene.usda"
    lay = Sdf.Layer.FindOrOpen(str(sel))
    spec = Sdf.CreatePrimInLayer(lay, f"{TP}/vegetation/tree_instancer")
    Sdf.AttributeSpec(spec, "invisibleIds", Sdf.ValueTypeNames.Int64Array).default = [10]
    spec.SetInfo("inactiveIds", Sdf.Int64ListOp.CreateExplicit([11]))
    lay.Save()
    stage = Usd.Stage.Open(str(scene))
    inst = UsdGeom.PointInstancer(stage.GetPrimAtPath(f"{TP}/vegetation/tree_instancer"))
    assert list(inst.GetInvisibleIdsAttr().Get()) == [10]
    mask = inst.ComputeMaskAtTime(Usd.TimeCode.Default())
    assert not any(mask)  # 10 invisible, 11 inactive
    assert usdio.triangle_counts(scene).get("vegetation", 0) == 0  # stats are instancer aware (mask applied)


def test_tile_hierarchy_browsable_without_payloads(planned, cli):
    """LoadNone: the whole hierarchy (tile, layers, one prim per feature with its city: attributes and guide, the
    tile proxy) is there; the geometry payloads load with stage.Load(tile)."""
    root, _ = planned
    scene = _build_all(cli, root)
    stage = Usd.Stage.Open(str(scene), Usd.Stage.LoadNone)
    tile = stage.GetPrimAtPath(TP)
    assert tile and not tile.HasAuthoredPayloads()  # the tile is not a payload
    house = stage.GetPrimAtPath(f"{TP}/residential/way_1")
    assert house.GetAttribute("city:osmId").Get() == "way/1" and house.GetChild("guide")
    assert stage.GetPrimAtPath(f"{TP}/proxy/buildings")  # proxy: outside every payload
    assert _tris(stage, TP) == 0  # payloads not loaded: no render geometry
    geo = stage.GetPrimAtPath(f"{TP}/residential/way_1/render/geo")
    assert geo and geo.HasAuthoredPayloads() and not geo.IsLoaded()
    proto = stage.GetPrimAtPath(f"{TP}/vegetation/tree_instancer/prototypes").GetChildren()[0]
    assert not proto.GetChild("geo").IsLoaded()  # the prototypes keep their payloads
    stage.Load(TP)
    assert geo.IsLoaded() and _tris(stage, f"{TP}/residential/way_1") > 0
    # the layer prims are `render` purpose and point to the tile proxy with proxyPrim
    r = UsdGeom.Imageable(stage.GetPrimAtPath(f"{TP}/residential/way_1/render"))
    proxy_prim, host = r.ComputeProxyPrim()
    assert proxy_prim.GetPath() == f"{TP}/proxy" and host.GetPath() == f"{TP}/residential"
    assert UsdGeom.Imageable(stage.GetPrimAtPath(f"{TP}/proxy/buildings")).ComputePurpose() == "proxy"


def test_tile_proxy_is_cheap_and_colored(planned, cli):
    root, _ = planned
    stage = Usd.Stage.Open(str(_build_all(cli, root)), Usd.Stage.LoadNone)
    px = stage.GetPrimAtPath(f"{TP}/proxy")
    meshes = {c.GetName(): UsdGeom.Mesh(c) for c in px.GetChildren()}
    assert {"ground", "buildings", "green"} <= set(meshes)
    b = meshes["buildings"]
    assert len(b.GetFaceVertexCountsAttr().Get()) == usdio.proxy_triangles(stage) - sum(
        len(m.GetFaceVertexCountsAttr().Get()) for n, m in meshes.items() if n != "buildings")
    assert b.GetDisplayColorPrimvar().GetInterpolation() == "uniform"
    assert len(b.GetDisplayColorPrimvar().Get()) == len(b.GetFaceVertexCountsAttr().Get())
    # the footprint of way_1 (12 x 20 m, 11 m high) becomes a box: 4 walls x 2 + 2 roof triangles
    zs = [p[2] for p in b.GetPointsAttr().Get()]
    assert max(zs) == pytest.approx(11.0) and len(b.GetFaceVertexCountsAttr().Get()) == 10
    assert not any(m.GetPrim().HasAuthoredPayloads() for m in meshes.values())


def test_tile_assignment_by_centroid_and_local_coordinates():
    from scad_city.assets.base import Shape

    # a long road crossing the tile border at x = 1000 belongs to the tile of its centroid (x = 1100)
    road = Shape("polyline", [[(900, 50), (1300, 50)]], {}, "way/1", "road")
    assert guide.owner_tile(road) == grid.tile_name(1, 0)
    # a polygon whose vertices are in two tiles goes to the one with its centroid
    poly = Shape("polygon", [[(990, 10), (1030, 10), (1030, 30), (990, 30)]], {}, "way/2", "ground")
    assert guide.owner_tile(poly) == grid.tile_name(1, 0)
    pt = Shape("point", [[(-0.5, -0.5)]], {}, "node/3", "tree")
    assert guide.owner_tile(pt) == grid.tile_name(-1, -1)
    local = guide.localized(poly, *grid.origin_of_name(grid.tile_name(1, 0)))
    assert local.rings[0][0] == (-10, 10)  # tile-local (may stick out of [0, 1000))
    per = guide.by_tile({"road": [road], "tree": [pt]})
    assert set(per) == {grid.tile_name(1, 0), grid.tile_name(-1, -1)}


def test_variant_switch_changes_composed_geometry(planned, cli):
    """A prototype is a variant of the library asset: switching its variant changes the composed geometry."""
    root, _ = planned
    stage = Usd.Stage.Open(str(_build_all(cli, root)))
    assert stage.GetPrimAtPath(f"{TP}/vegetation/node_10").GetCustomDataByKey("scad_city:tags")["natural"] == "tree"
    protos = stage.GetPrimAtPath(f"{TP}/vegetation/tree_instancer/prototypes").GetChildren()
    assert protos and protos[0].IsInstanceable()
    prim = protos[0]
    vset = prim.GetVariantSets().GetVariantSet("variant")
    names = vset.GetVariantNames()
    assert sorted(names) == sorted(registry.get("tree").get_variant_names()) and "columnar" in names
    assert vset.GetVariantSelection() in names and vset.GetVariantSelection() == prim.GetName()
    sizes = {}
    for v in names:
        vset.SetVariantSelection(v)
        sizes[v] = _tris(stage, str(prim.GetPath()))
        assert sizes[v] > 0
    assert len(set(sizes.values())) > 1, "variants should differ in geometry"


def test_variant_override_in_selection_layer(planned, cli):
    root, _ = planned
    cli("select", "--area", "unit", "--set", "node_10", "variant=conifer_tall")
    cli("plan", "scenes/unit/scene.usda")
    (inst,) = [i for i in _items(root)["instancers"] if i["type"] == "tree"]
    k = inst["ids"].index(10)
    assert inst["variants"][inst["proto"][k]] == "conifer_tall" and inst["variant_indices"][inst["proto"][k]] == 7


def test_render_purposes(monkeypatch, tmp_path):
    """The scene geometry is `render` purpose; guides (the flat OSM shapes) are drawn only with `guides=True`."""
    from scad_city import render as r

    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/usdrecord").write_text("#!/bin/sh\n")
    monkeypatch.setenv("SCAD_CITY_USD_ROOT", str(tmp_path))
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        open(cmd[-1], "wb").write(b"png")

        class R:
            returncode, stdout, stderr = 0, "", ""
        return R()

    monkeypatch.setattr(r.subprocess, "run", fake_run)
    assert r.render("x.usda", str(tmp_path / "o.png"))
    assert seen["cmd"][seen["cmd"].index("--purposes") + 1] == "render"  # not proxy: it would double the render geometry
    assert r.render("x.usda", str(tmp_path / "o.png"), guides=True)
    assert seen["cmd"][seen["cmd"].index("--purposes") + 1] == "render,guide"


def test_plan_has_selection_render_edge(planned):
    root, _ = planned
    ninja = (root / "build/unit/scene.ninja").read_text()
    assert "build build/unit/renders/selection.png: render_guides" in ninja
    assert "--guides" in ninja


def test_hand_added_prims_survive_polygon_and_pole_takes_its_spans(area, cli):
    from scad_city import select as sel_mod

    stage = Usd.Stage.Open(str(area / "scenes/unit/osm.usda"))
    poles = [p for p in stage.GetPrimAtPath(f"{TP}/utilities").GetChildren() if p.GetAttribute("city:asset").Get() == "utility_pole"]
    spans = [p for p in stage.GetPrimAtPath(f"{TP}/utilities").GetChildren() if p.GetAttribute("city:asset").Get() == "power_line"]
    assert len(poles) >= 3 and len(spans) >= 2
    first = spans[0].GetAttribute("city:pole_a").Get()
    # a hand-added silo far outside the polygon (x = 300 m) stays active
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    layer = Sdf.Layer.FindOrOpen(str(area / "scenes/unit/scene.usda"))
    from scad_city.assets.base import Shape

    cx, cy = grid.projection().to_local(LAT0, LON0)
    ring = [(cx + 300 + 4 * math.cos(i * math.pi / 6), cy + 4 * math.sin(i * math.pi / 6)) for i in range(12)]
    guide.add_hand_shape(layer, Shape("polygon", [ring], {"height": 38.0}, "", "silo"), "my_silo")  # lands under its tile
    layer.Save()
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    stage = Usd.Stage.Open(str(area / "scenes/unit/scene.usda"))
    assert stage.GetPrimAtPath(f"{TP}/industrial/my_silo").IsActive()
    # deactivating a pole deactivates the spans attached to it
    cli("select", "--area", "unit", "--deactivate", first)
    stage = Usd.Stage.Open(str(area / "scenes/unit/scene.usda"))
    live = [p for p in stage.GetPrimAtPath(f"{TP}/utilities").GetChildren()
            if p.GetAttribute("city:asset").Get() == "power_line"]
    assert all(first not in (p.GetAttribute("city:pole_a").Get(), p.GetAttribute("city:pole_b").Get()) for p in live)
    # the review stage shows deactivated prims again (faded) with a top camera
    out = area / "view.usda"
    sel_mod.write_view(out, area / "scenes/unit/scene.usda")
    v = Usd.Stage.Open(str(out))
    assert v.GetPrimAtPath(f"{TP}/utilities/" + first).IsActive()
    assert v.GetPrimAtPath("/World/cameras/top")
    # a deactivated hand-added prim (defined in the selection layer) is shown again too
    cli("select", "--area", "unit", "--deactivate", "my_silo")
    out2 = area / "view2.usda"
    sel_mod.write_view(out2, area / "scenes/unit/scene.usda")
    assert Usd.Stage.Open(str(out2)).GetPrimAtPath(f"{TP}/industrial/my_silo").IsActive()


# ---- download / import / analyze ------------------------------------------------------------
class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_download_caches_with_meta_and_import_builds(tmp_path, cli, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls = []

    def fake(req, timeout=0):
        calls.append(req)
        d = _osm_json()
        d.pop("scad_city")
        return _Resp(d)

    monkeypatch.setattr("urllib.request.urlopen", fake)
    cli("download", "--area", "unit", "--bbox", BBOX)
    assert len(calls) == 1 and calls[0].get_header("User-agent")
    meta = json.loads((tmp_path / "build/osm/unit.meta.json").read_text())
    assert meta["bbox"] == [float(v) for v in BBOX.split(",")] and meta["counts"]["tagged"] == 8
    assert "nwr" in meta["query"] and meta["endpoint"].startswith("https://")
    assert json.loads((tmp_path / "build/osm/unit.json").read_text())["elements"]
    cli("download", "--area", "unit", "--bbox", BBOX)  # cached: no network
    assert len(calls) == 1
    cli("download", "--area", "unit", "--bbox", BBOX, "--force")
    assert len(calls) == 2
    cli("import", "--area", "unit")  # from the cache, no network
    assert len(calls) == 2 and (tmp_path / "scenes/unit/osm.usda").exists()


def test_import_from_per_tile_files_dedupes_by_centroid(tmp_path, cli, monkeypatch):
    """build/osm/<area>/<tile>.json: elements repeat across tiles (margin); each is owned by one tile only."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "build/osm/unit"
    folder.mkdir(parents=True)
    data = _osm_json()
    neighbor = grid.tile_name(grid.parse_tile_name(TILE)[0] + 1, grid.parse_tile_name(TILE)[1])
    for t in (TILE, neighbor):  # the neighbour's file holds the same elements (they are within its margin)
        (folder / f"{t}.json").write_text(json.dumps({"elements": data["elements"]}))
    cli("import", "--area", "unit")
    stage = Usd.Stage.Open(str(tmp_path / "scenes/unit/osm.usda"))
    assert stage.GetPrimAtPath(f"{TP}/residential/way_1")
    assert not stage.GetPrimAtPath(f"/World/tiles/{neighbor}")  # owns nothing: no layer, no prim
    names = [p.GetName() for p in stage.Traverse() if p.GetAttribute("city:osmId") and p.GetAttribute("city:osmId").Get() == "way/1"]
    assert names == ["way_1"]  # not duplicated
    meta = usdio.get_layer_meta(tmp_path / "scenes/unit/osm.usda")
    assert meta["tiles"] == 1 and len(meta["bbox"]) == 4
    # same result as the single-file import
    ref = tmp_path / "ref"
    ref.mkdir()
    monkeypatch.chdir(ref)
    (ref / "build/osm").mkdir(parents=True)
    (ref / "build/osm/unit.json").write_text(json.dumps(data))
    cli("import", "--area", "unit")
    other = Usd.Stage.Open(str(ref / "scenes/unit/osm.usda"))
    assert sorted(str(p.GetPath()) for p in other.Traverse()) == sorted(str(p.GetPath()) for p in stage.Traverse())


def test_import_downloads_when_cache_missing(tmp_path, cli, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=0: _Resp({"elements": _osm_json()["elements"]}))
    assert cli("import", "--area", "unit", "--bbox", BBOX).exit_code == 0
    assert (tmp_path / "build/osm/unit.json").exists() and (tmp_path / "scenes/unit/osm.usda").exists()
    assert cli("import", "--area", "other", ok=False).exit_code != 0  # nothing to go on


def test_analyze_groups_unhandled(area, cli):
    data = json.loads((area / "build/osm/unit.json").read_text())
    data["elements"].append({"type": "node", "id": 900, "lat": 45.4, "lon": -73.5, "tags": {"amenity": "vending_machine", "name": "x"}})
    data["elements"].append({"type": "node", "id": 901, "lat": 45.4, "lon": -73.5, "tags": {"amenity": "vending_machine"}})
    (area / "build/osm/unit.json").write_text(json.dumps(data))
    res = cli("analyze", "--area", "unit", "--json", "a.json")
    assert "amenity=vending_machine" in res.output
    r = json.loads((area / "a.json").read_text())
    top = r["unhandled"][0]
    assert top["tag"] == "amenity=vending_machine" and top["count"] == 2 and top["kinds"] == {"node": 2}
    assert top["samples"][0]["id"] == "node/900"
    assert r["handled"]["tree"] == 3 and r["handled_total"] >= 6


def test_polygon_deactivates_at_the_coarsest_level():
    from scad_city import select

    layer = Sdf.Layer.CreateAnonymous()
    T = "/World/tiles/t_ep00_np00"
    kept = [f"{T}/roads/way_1", f"{T}/residential/way_2"]
    outside = [f"{T}/roads/way_3", f"{T}/ground/way_4", f"{T}/ground/way_5",   # scope ground: nothing kept
               "/World/tiles/t_ep01_np00/roads/way_6", "/World/tiles/t_ep01_np00/ground/way_7"]  # tile: nothing kept
    assert select._deactivate_coarsest(layer, kept, outside) == 3
    off = {s.path.pathString for r in layer.rootPrims for s in [r, *select._iter_specs(r)] if "active" in s.ListInfoKeys()}
    assert off == {f"{T}/roads/way_3", f"{T}/ground", "/World/tiles/t_ep01_np00"}
    assert dict(layer.GetPrimAtPath(f"{T}/ground").customData) == {"selectedBy": "keep-polygon"}
    select.clear_polygon_deactivations(layer)
    assert not layer.rootPrims  # every polygon opinion (and its empty ancestors) is gone


def test_keep_polygon_far_away_drops_the_tile(area, cli):
    from scad_city.select import _iter_specs
    far = " ".join("%.7f,%.7f" % _ll(x, y) for x, y in [(5000, 5000), (5100, 5000), (5100, 5100), (5000, 5100)])
    cli("select", "--area", "unit", "--keep-polygon", far)
    poly = Sdf.Layer.FindOrOpen(str(area / "scenes/unit/keep-polygon.usdc"))
    specs = [s for r in poly.rootPrims for s in [r, *_iter_specs(r)] if "active" in s.ListInfoKeys()]
    assert [str(s.path) for s in specs] == [TP] and specs[0].active is False  # one opinion for the whole tile
    stage = Usd.Stage.Open(str(area / "scenes/unit/scene.usda"))
    assert not stage.GetPrimAtPath(TP).IsActive() and not _active(stage, "way_1")
    assert "way_" not in (area / "scenes/unit/scene.usda").read_text()  # scene.usda stays tiny
    # the selection view switches the deactivated tile and its features back on (faded)
    from scad_city import select as sel_mod
    sel_mod.write_view(area / "view.usda", area / "scenes/unit/scene.usda")
    assert _active(Usd.Stage.Open(str(area / "view.usda")), "way_1")


def test_island_mode_plans_the_showcase_in_full_and_the_rest_as_proxy(planned, cli):
    root, _ = planned
    show = root / "scenes/unit/showcase.txt"
    show.write_text("# no showcase tile: the whole area is a proxy\n")
    cli("plan", "scenes/unit/scene.usda")
    tile = _items(root)
    assert tile["items"] == [] and tile["instancers"] == []  # no render prims, no points: just the proxy
    assert tile["proxy"]["buildings"] and tile["proxy"]["ground"]
    ninja = (root / "build/unit/scene.ninja").read_text()
    assert "default build/unit/scene/scene.usda island showcase" in ninja and "proxy_top.png" in ninja
    show.write_text(f"{TILE}\n")
    cli("plan", "scenes/unit/scene.usda")
    tile = _items(root)
    assert tile["items"] and tile["instancers"]  # the showcase tile is planned in full
    assert f"build showcase: phony tile_{TILE}" in (root / "build/unit/scene.ninja").read_text()
    sc = json.loads((root / "build/unit/params/scene.json").read_text())
    assert sc["island"] is True


def test_read_scene_of_some_tiles_matches_the_whole_stage(planned):
    root, _ = planned
    whole = guide.read_scene(root / "scenes/unit/scene.usda")
    part = guide.read_scene(root / "scenes/unit/scene.usda", tiles=[TILE])
    key = lambda d: sorted((s.prim, round(s.rings[0][0][0], 3)) for s in d.shapes)
    assert key(part) == key(whole) and part.boundary == whole.boundary  # the selection still applies, and the boundary is read
    assert guide.read_scene(root / "scenes/unit/scene.usda", tiles=[]).shapes == []
