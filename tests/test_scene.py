"""Sheets, plan and variant switching, end to end on small generated data."""

import json

import pytest
from pxr import Usd, UsdGeom

from scad_city import svgdoc, usdio
from scad_city.assets.base import Shape


def _tris(stage, path="/"):
    n = 0
    for p in Usd.PrimRange(stage.GetPrimAtPath(path), Usd.TraverseInstanceProxies()):
        if p.IsA(UsdGeom.Mesh):
            n += len(UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get())
    return n


def test_sheet_and_update_rereads_stored_params(cli, tmp_path):
    out = tmp_path / "tree.usda"
    cli("sheet", "tree", "-n", "4", "--seed", "2", "-p", "height=10", "-o", out)
    meta = usdio.get_layer_meta(out)
    assert meta["kind"] == "sheet" and meta["type"] == "tree"
    assert int(meta["n"]) == 4 and int(meta["seed"]) == 2 and meta["overrides"] == {"height": "10"}
    stage = Usd.Stage.Open(str(out))
    items = [p for p in stage.GetPrimAtPath("/World/items").GetChildren()]
    assert len(items) == 4
    assert items[0].GetCustomDataByKey("scad_city")["type"] == "tree"
    assert stage.GetPrimAtPath("/World/cameras/iso")
    del stage, items  # release the layer: --update rewrites the file

    # --update with a new override: n/seed/other overrides come from the file itself
    res = cli("sheet", "--update", out, "-p", "scale=1.1")
    assert str(out) in res.output
    after = usdio.get_layer_meta(out)
    assert int(after["n"]) == 4 and int(after["seed"]) == 2
    assert after["overrides"]["height"] == "10"
    stage = Usd.Stage.Open(str(out))
    assert len(stage.GetPrimAtPath("/World/items").GetChildren()) == 4


def test_sheet_regen(cli, tmp_path):
    out = tmp_path / "bench.usda"
    cli("sheet", "bench", "-n", "3", "-o", out)
    out.unlink()
    out.write_text("")  # corrupt: regen needs the metadata, so rebuild first
    out.unlink()
    cli("sheet", "bench", "-n", "3", "-o", out)
    cli("regen", out)
    assert len(Usd.Stage.Open(str(out)).GetPrimAtPath("/World/items").GetChildren()) == 3


def _small_svg(path):
    shapes = {
        "vegetation": [Shape("point", [[(x * 10.0, 5.0)]], {}, f"node/{x}", "tree") for x in range(5)]
                      + [Shape("point", [[(500.0, 500.0)]], {}, "node/far", "tree")],  # culled
        "residential": [Shape("polygon", [[(0, 20), (12, 20), (12, 40), (0, 40)]],
                              {"height": "11"}, "way/1", "building_residential")],
    }
    ring = [(-20, -20), (80, -20), (80, 60), (-20, 60)]
    doc = svgdoc.SceneSvg(45.48, -73.56, 1, "unit", cull_elements=[svgdoc.cull_element(ring)])
    svgdoc.write_svg(path, doc, (-30, -30, 600, 600),
                     [(k, [(s, "fill:#ccc", 2) for s in v]) for k, v in shapes.items()])


@pytest.fixture
def planned(tmp_path, cli, monkeypatch):
    monkeypatch.chdir(tmp_path)
    svg = tmp_path / "scene.svg"
    _small_svg(svg)
    res = cli("plan", svg, "-o", "build/scene.ninja")
    return tmp_path, res


def test_plan_culls_and_writes_files(planned):
    root, res = planned
    assert "tree=5" in res.output and "building_residential=1" in res.output  # far tree culled
    ninja = (root / "build/scene.ninja").read_text()
    assert "build/scene/scene.usda" in ninja and "sheets/tree.usda" in ninja
    spec = json.loads((root / "build/params/tree/tree.json").read_text())
    assert spec["variants"] == len(spec["variant_params"])
    layer = json.loads((root / "build/params/layers/vegetation.json").read_text())
    assert len(layer["items"]) == 5


def test_plan_is_deterministic_and_incremental(planned, cli):
    root, _ = planned
    f = root / "build/params/layers/vegetation.json"
    before, mtime = f.read_text(), f.stat().st_mtime_ns
    cli("plan", root / "scene.svg", "-o", "build/scene.ninja")
    assert f.read_text() == before and f.stat().st_mtime_ns == mtime  # untouched when unchanged


def test_variant_switch_changes_composed_geometry(planned, cli):
    root, _ = planned
    cli("asset", "build/params/tree/tree.json", "-o", "build/assets/tree/tree.usda")
    cli("layer", "build/params/layers/vegetation.json", "-o", "build/scene/layers/vegetation.usda")
    layer = root / "build/scene/layers/vegetation.usda"
    stage = Usd.Stage.Open(str(layer))
    prims = [p for p in stage.GetPrimAtPath("/World/vegetation").GetChildren()]
    assert len(prims) == 5
    prim = prims[0]
    assert prim.IsInstanceable()
    assert prim.GetCustomDataByKey("scad_city")["id"].startswith("node/")
    assert usdio.get_layer_meta(layer)["layer"] == "vegetation"

    vset = prim.GetVariantSets().GetVariantSet("variant")
    names = vset.GetVariantNames()
    assert len(names) >= 3
    sizes = {}
    for v in names:
        vset.SetVariantSelection(v)
        sizes[v] = _tris(stage, prim.GetPath().pathString)
        assert sizes[v] > 0
    assert len(set(sizes.values())) > 1, "variants should differ in geometry"
    # switching affects only that prim
    vset.SetVariantSelection(names[0])
    other = prims[1].GetVariantSets().GetVariantSet("variant")
    before = other.GetVariantSelection()
    vset.SetVariantSelection(names[1])
    assert other.GetVariantSelection() == before


@pytest.mark.xfail(reason="BUG svgdoc.read_svg param key slice (see test_svg_params_round_trip): "
                          "city:p-height in the SVG never reaches the planned spec", strict=True)
def test_svg_height_reaches_plan(planned):
    root, _ = planned
    specs = list((root / "build/params/building_residential").glob("*.json"))
    assert len(specs) == 1
    assert json.loads(specs[0].read_text())["params"]["height"] == 11.0
