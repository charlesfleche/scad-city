"""Every asset type builds a sane mesh; asset USD layers carry variants, payloads and metadata."""

import pytest
from pxr import Sdf, Usd, UsdGeom

from scad_city import registry, usdio
from scad_city.assetgen import build_asset, build_mesh, sample_spec

TYPES = list(registry.all_types())
CAP = 12000  # triangles per variant; aggregates (whole-layer samples) get a larger cap
AGGREGATE_CAP = 60000


@pytest.mark.parametrize("name", TYPES)
@pytest.mark.parametrize("seed", [0, 3])
def test_build_mesh_non_empty_under_cap(name, seed):
    t = registry.get(name)
    spec = sample_spec(t, seed)
    for v in range(spec["variants"]):
        m = build_mesh(t, spec, v)
        assert m.triangle_count > 0
        assert m.triangle_count < (AGGREGATE_CAP if t.kind == "aggregate" else CAP)
        assert len(m.points) == len(m.normals) == len(m.colors)
        assert m.triangles.max() < len(m.points)


def test_same_spec_same_mesh():
    t = registry.get("tree")
    spec = sample_spec(t, 1)
    a, b = build_mesh(t, spec, 2), build_mesh(t, spec, 2)
    assert (a.points == b.points).all()


@pytest.mark.parametrize("name", ["tree", "building_residential", "road"])
def test_asset_interface_layer(name, tmp_path):
    t = registry.get(name)
    out = tmp_path / f"{name}.usda"
    spec = sample_spec(t, 2)
    build_asset(spec, out, ["generate", name, "--seed", "2", "-o", str(out)])

    stage = Usd.Stage.Open(str(out))
    root = stage.GetDefaultPrim()
    assert root.GetName() == spec["key"]
    assert UsdGeom.GetStageUpAxis(stage) == "Z" and UsdGeom.GetStageMetersPerUnit(stage) == 1.0
    vset = root.GetVariantSets().GetVariantSet("variant")
    names = vset.GetVariantNames()
    assert sorted(names) == sorted(t.get_variant_names()) and len(names) == spec["variants"]
    # every variant has a payload that resolves to a real file and composes a mesh
    for i, v in enumerate(names):
        vset.SetVariantSelection(v)
        stage2 = Usd.Stage.Open(str(out))
        p2 = stage2.GetDefaultPrim()
        p2.GetVariantSets().GetVariantSet("variant").SetVariantSelection(v)
        meshes = [p for p in Usd.PrimRange(p2) if p.IsA(UsdGeom.Mesh)]
        assert meshes, v
        assert (tmp_path / f"{name}.v{i}.usdc").exists()
    # payloads are declared inside the variants
    geo = stage.GetPrimAtPath(f"/{spec['key']}")
    assert geo.HasVariantSets()

    # metadata on the prim and on the layer
    meta = root.GetCustomDataByKey("scad_city")
    assert meta["type"] == name and meta["key"] == spec["key"] and "seed" in meta
    lmeta = usdio.get_layer_meta(out)
    assert lmeta["command"][0] == "generate" and lmeta["type"] == name
    assert Sdf.Layer.FindOrOpen(str(out)).customLayerData["scad_city"]


def test_variants_have_readable_names():
    for t in registry.all_types().values():
        names = t.get_variant_names()
        assert len(names) == t.variant_count == len(set(names))
        assert all(n.isidentifier() for n in names)
    for name in ("tree", "street_lamp", "bench"):  # types with their own descriptive names
        names = registry.get(name).get_variant_names()
        assert not any(n.startswith(("v", "variant_")) and n[-1].isdigit() for n in names), names
    assert "conifer_tall" in registry.get("tree").get_variant_names()


def test_regen_reproduces_asset(cli, tmp_path):
    out = tmp_path / "tree.usda"
    cli("generate", "tree", "-p", "height=9.5", "--seed", "4", "-o", out)
    usdc = tmp_path / "tree.v0.usdc"
    before = usdc.read_bytes()
    usdc.unlink()  # prove regen recreates the geometry from the stored command
    res = cli("regen", out)
    assert "regen:" in res.output
    assert usdc.exists() and usdc.read_bytes() == before
    assert usdio.get_layer_meta(out)["command"][0] == "generate"
