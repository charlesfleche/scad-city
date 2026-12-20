"""Sheets, the OSM guide layer, selection, plan and the final scene, end to end on tiny data."""

import json
import math

import pytest
from pxr import Sdf, Usd, UsdGeom

from scad_city import guide, registry, usdio
from scad_city.geo import Projection

LAT0, LON0 = 45.4805, -73.5595  # center of the test bbox
BBOX = "45.4800,-73.5600,45.4810,-73.5590"


def _tris(stage, path="/"):
    n = 0
    for p in Usd.PrimRange(stage.GetPrimAtPath(path), Usd.TraverseInstanceProxies()):
        if p.IsA(UsdGeom.Mesh) and UsdGeom.Imageable(p).ComputePurpose() == "default":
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
    """local meters (x east, y north of the bbox center) -> lat, lon"""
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
    assert meta["area"] == "unit" and meta["origin"] == pytest.approx([LAT0, LON0]) and len(meta["bbox"]) == 4

    b = stage.GetPrimAtPath("/World/residential/way_1")
    assert b.GetAttribute("city:asset").Get() == "building_residential"
    assert b.GetAttribute("city:osmId").Get() == "way/1"
    assert b.GetAttribute("city:height").Get() == 11.0  # typed (double), only what OSM knows
    assert b.GetCustomDataByKey("scad_city:tags")["building"] == "yes"
    mesh = UsdGeom.Mesh(b.GetChild("guide").GetPrim())
    assert UsdGeom.Imageable(mesh).GetPurposeAttr().Get() == "guide"
    assert all(abs(p[2] - mesh.GetPointsAttr().Get()[0][2]) < 1e-6 for p in mesh.GetPointsAttr().Get())  # flat
    assert len(mesh.GetFaceVertexCountsAttr().Get()) == 2  # a rectangle: two triangles
    assert mesh.GetDisplayColorPrimvar().Get()

    road = stage.GetPrimAtPath("/World/roads/way_4")
    assert len(road.GetAttribute("city:centerline").Get()) == 2 and road.GetAttribute("city:highway").Get() == "residential"
    tree = stage.GetPrimAtPath("/World/vegetation/node_10")
    assert tuple(tree.GetAttribute("xformOp:translate").Get())[:2] == pytest.approx((-5, 0), abs=0.02)
    # generated elements (lamps along the road, trees in the park) are prims too
    gen = [p for p in stage.GetPrimAtPath("/World/street_furniture").GetChildren() if p.GetName().startswith("gen_")]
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
    out = tmp_path / "osm.usda"
    shape = Shape("polygon", [outer, hole], {"landuse": "park"}, "way/9", "ground")
    guide.write_osm_layer(out, {"ground": [shape]}, {"origin": [45, -73], "bbox": [0, 0, 1, 1], "area": "t"})
    back = guide.read_scene(out).shapes
    assert len(back) == 1 and len(back[0].rings) == 2 and back[0].params == {"landuse": "park"}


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
    assert stage.GetPrimAtPath("/World/residential/way_1").GetAttribute("city:height").Get() == 30.0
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


def test_plan_reads_active_prims_and_writes_files(planned, cli):
    root, res = planned
    assert "tree=2" in res.output  # node_12 is outside
    assert "building_residential=1" in res.output  # way_1 only (way_2 is outside, way_3 straddles the edge)
    ninja = (root / "build/unit/scene.ninja").read_text()
    assert "build/unit/scene/scene.usda" in ninja and "sheets/tree.usda" in ninja
    spec = json.loads((root / "build/unit/params/building_residential/way_1.json").read_text())
    assert spec["params"]["height"] == 11.0 and spec["origin"]
    layer = json.loads((root / "build/unit/params/layers/vegetation.json").read_text())
    assert [i["path"] for i in layer["items"] if "node_10" in i["path"]] == ["/World/vegetation/node_10/render"]
    scene = json.loads((root / "build/unit/params/scene.json").read_text())
    assert scene["selection"].endswith("scenes/unit/scene.usda")
    cli("plan", "scenes/unit/scene.usda", "--depfile", root / "dep.d")  # ninja learns about osm.usda here
    assert "scenes/unit/osm.usda" in (root / "dep.d").read_text()


def test_plan_is_deterministic_and_incremental(planned, cli):
    root, _ = planned
    f = root / "build/unit/params/layers/vegetation.json"
    before, mtime = f.read_text(), f.stat().st_mtime_ns
    cli("plan", "scenes/unit/scene.usda")
    assert f.read_text() == before and f.stat().st_mtime_ns == mtime  # untouched when unchanged
    # a parameter override reaches the spec of that building only
    cli("select", "--area", "unit", "--set", "way_1", "height=30")
    cli("plan", "scenes/unit/scene.usda")
    spec = json.loads((root / "build/unit/params/building_residential/way_1.json").read_text())
    assert spec["params"]["height"] == 30.0


def _build_all(cli, root, area="unit"):
    b = root / f"build/{area}"
    for spec in ("tree/tree", "building_residential/way_1"):
        cli("asset", b / f"params/{spec}.json", "-o", b / f"assets/{spec.split('/')[0]}/{spec.split('/')[1]}.usda")
    for lay in ("vegetation", "residential"):
        cli("layer", b / f"params/layers/{lay}.json", "-o", b / f"scene/layers/{lay}.usda")
    cli("scene", b / "params/scene.json", *[b / f"scene/layers/{l}.usda" for l in ("vegetation", "residential")],
        "-o", b / "scene/scene.usda")
    return b / "scene/scene.usda"


def test_final_scene_composition(planned, cli):
    root, _ = planned
    scene = _build_all(cli, root)
    stage = Usd.Stage.Open(str(scene))
    layers = [l.identifier for l in stage.GetLayerStack()]
    subs = list(stage.GetRootLayer().subLayerPaths)
    assert subs[-1].endswith("scenes/unit/scene.usda") and subs[0].endswith("layers/vegetation.usda")  # selection last = weakest
    assert any(l.endswith("osm.usda") for l in layers)

    # render geometry lives under the OSM prim; the OSM guide is still there but is a guide
    b = stage.GetPrimAtPath("/World/residential/way_1")
    assert _tris(stage, "/World/residential/way_1") > 0
    render = b.GetChild("render")
    assert render and UsdGeom.Imageable(render).ComputePurpose() == "default"
    assert UsdGeom.Imageable(b.GetChild("guide")).ComputePurpose() == "guide"
    assert usdio.triangle_counts(scene)["residential"] == _tris(stage, "/World/residential")  # proxies not counted

    # deactivating in the selection layer (no re-plan) removes the render geometry
    assert _tris(stage, "/World/vegetation/node_10") > 0
    del stage
    cli("select", "--area", "unit", "--deactivate", "node_10")
    stage = Usd.Stage.Open(str(scene))
    assert not stage.GetPrimAtPath("/World/vegetation/node_10").IsActive()
    assert _tris(stage, "/World/vegetation/node_10") == 0
    assert _tris(stage, "/World/vegetation/node_11") > 0


def test_variant_switch_changes_composed_geometry(planned, cli):
    root, _ = planned
    stage = Usd.Stage.Open(str(_build_all(cli, root)))
    prim = stage.GetPrimAtPath("/World/vegetation/node_10/render")
    assert prim.IsInstanceable()
    assert prim.GetParent().GetCustomDataByKey("scad_city:tags")["natural"] == "tree"
    vset = prim.GetVariantSets().GetVariantSet("variant")
    names = vset.GetVariantNames()
    assert sorted(names) == sorted(registry.get("tree").get_variant_names()) and "columnar" in names
    assert vset.GetVariantSelection() in names
    sizes = {}
    for v in names:
        vset.SetVariantSelection(v)
        sizes[v] = _tris(stage, "/World/vegetation/node_10")
        assert sizes[v] > 0
    assert len(set(sizes.values())) > 1, "variants should differ in geometry"
    other = stage.GetPrimAtPath("/World/vegetation/node_11/render").GetVariantSets().GetVariantSet("variant")
    before = other.GetVariantSelection()
    vset.SetVariantSelection(names[1])
    assert other.GetVariantSelection() == before  # switching affects only that prim


def test_variant_override_in_selection_layer(planned, cli):
    root, _ = planned
    cli("select", "--area", "unit", "--set", "node_10", "variant=conifer_tall")
    cli("plan", "scenes/unit/scene.usda")
    layer = json.loads((root / "build/unit/params/layers/vegetation.json").read_text())
    item = next(i for i in layer["items"] if i["path"].endswith("node_10/render"))
    assert item["variant"] == "conifer_tall" and item["meta"]["variant_index"] == 7


def test_render_purposes(monkeypatch, tmp_path):
    """Guides (the flat OSM shapes) are not rendered unless `guides=True`."""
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
    assert "--purposes" not in seen["cmd"]
    assert r.render("x.usda", str(tmp_path / "o.png"), guides=True)
    assert seen["cmd"][seen["cmd"].index("--purposes") + 1] == "guide"


def test_plan_has_selection_render_edge(planned):
    root, _ = planned
    ninja = (root / "build/unit/scene.ninja").read_text()
    assert "build build/unit/renders/selection.png: render_guides" in ninja
    assert "--guides" in ninja


def test_hand_added_prims_survive_polygon_and_pole_takes_its_spans(area, cli):
    from scad_city import select as sel_mod

    stage = Usd.Stage.Open(str(area / "scenes/unit/osm.usda"))
    poles = [p for p in stage.GetPrimAtPath("/World/utilities").GetChildren() if p.GetAttribute("city:asset").Get() == "utility_pole"]
    spans = [p for p in stage.GetPrimAtPath("/World/utilities").GetChildren() if p.GetAttribute("city:asset").Get() == "power_line"]
    assert len(poles) >= 3 and len(spans) >= 2
    first = spans[0].GetAttribute("city:pole_a").Get()
    # a hand-added silo far outside the polygon (x = 300 m) stays active
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    layer = Sdf.Layer.FindOrOpen(str(area / "scenes/unit/scene.usda"))
    from scad_city.assets.base import Shape

    ring = [(300 + 4 * math.cos(i * math.pi / 6), 4 * math.sin(i * math.pi / 6)) for i in range(12)]
    guide.write_shape(layer, Shape("polygon", [ring], {"height": 38.0}, "", "silo"), "/World/industrial", "my_silo", 0.16, "#b5b2aa", 1.0)
    layer.Save()
    cli("select", "--area", "unit", "--keep-polygon", POLY)
    stage = Usd.Stage.Open(str(area / "scenes/unit/scene.usda"))
    assert stage.GetPrimAtPath("/World/industrial/my_silo").IsActive()
    # deactivating a pole deactivates the spans attached to it
    cli("select", "--area", "unit", "--deactivate", first)
    stage = Usd.Stage.Open(str(area / "scenes/unit/scene.usda"))
    live = [p for p in stage.GetPrimAtPath("/World/utilities").GetChildren()
            if p.GetAttribute("city:asset").Get() == "power_line"]
    assert all(first not in (p.GetAttribute("city:pole_a").Get(), p.GetAttribute("city:pole_b").Get()) for p in live)
    # the review stage shows deactivated prims again (faded) with a top camera
    out = area / "view.usda"
    sel_mod.write_view(out, area / "scenes/unit/scene.usda")
    v = Usd.Stage.Open(str(out))
    assert v.GetPrimAtPath("/World/utilities/" + first).IsActive()
    assert v.GetPrimAtPath("/World/cameras/top")
    # a deactivated hand-added prim (defined in the selection layer) is shown again too
    cli("select", "--area", "unit", "--deactivate", "my_silo")
    out2 = area / "view2.usda"
    sel_mod.write_view(out2, area / "scenes/unit/scene.usda")
    assert Usd.Stage.Open(str(out2)).GetPrimAtPath("/World/industrial/my_silo").IsActive()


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
