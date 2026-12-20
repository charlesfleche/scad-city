"""pbf.py on a tiny synthetic PBF written with pyosmium: tiles, margins, relation closure, skipped relations."""

import json

import osmium
import pytest

from scad_city import grid, pbf


def _write(path, nodes, ways, rels):
    with osmium.SimpleWriter(str(path)) as w:
        for i, (lat, lon, tags) in nodes.items():
            w.add_node(osmium.osm.mutable.Node(id=i, location=(lon, lat), tags=tags))
        for i, (refs, tags) in ways.items():
            w.add_way(osmium.osm.mutable.Way(id=i, nodes=refs, tags=tags))
        for i, (members, tags) in rels.items():
            w.add_relation(osmium.osm.mutable.Relation(id=i, members=members, tags=tags))


@pytest.fixture
def tiny(tmp_path):
    p = grid.projection()
    ll = lambda x, y: p.to_latlon(x, y)  # noqa: E731
    nodes = {}
    def pt(i, x, y, tags=None):
        lat, lon = ll(x, y)
        nodes[i] = (lat, lon, tags or {})
    # a building inside tile (0,0); a road crossing tiles (0,0)->(1,0); a far-away node outside the island
    for i, (x, y) in enumerate([(100, 100), (140, 100), (140, 140), (100, 140)], start=1):
        pt(i, x, y)
    pt(10, 300, 500)
    pt(11, 2300, 500)  # two tiles east of tile (0,0)
    pt(20, 500, 500, {"amenity": "bench"})  # tagged node
    pt(30, -50000, -50000)  # outside the island bbox
    pt(31, 400, 1700)  # a relation member way crossing out
    pt(32, 450, 1700)
    pt(33, 450, 1750)
    ways = {100: ([1, 2, 3, 4, 1], {"building": "yes"}),
            101: ([10, 11], {"highway": "primary"}),
            102: ([31, 32, 33, 31], {}),  # untagged ring of a multipolygon
            103: ([30, 30], {"building": "yes"})}
    rels = {200: ([("w", 102, "outer")], {"type": "multipolygon", "natural": "water"}),
            201: ([("w", 101, "")], {"type": "route", "route": "bus"}),
            202: ([("w", 100, "")], {"type": "boundary", "boundary": "administrative"})}
    path = tmp_path / "tiny.osm.pbf"
    _write(path, nodes, ways, rels)
    return path


def test_extract_tiles(tiny, tmp_path):
    out = tmp_path / "tiles"
    meta = pbf.extract(tiny, out, tmp_path / "meta.json", margin=50)
    names = {f.stem for f in out.glob("*.json")}
    assert {"t_ep00_np00", "t_ep01_np00", "t_ep02_np00", "t_ep00_np01"} <= names
    t0 = json.loads((out / "t_ep00_np00.json").read_text())["elements"]
    ids = {(e["type"], e["id"]) for e in t0}
    assert ("way", 100) in ids and ("way", 101) in ids and ("node", 20) in ids
    assert ("node", 30) not in ids and ("way", 103) not in ids
    # the road's nodes come with it, even those in another tile
    assert ("node", 11) in ids
    way = next(e for e in t0 if e["type"] == "way" and e["id"] == 100)
    assert way["nodes"] == [1, 2, 3, 4, 1] and way["tags"] == {"building": "yes"}
    node = next(e for e in t0 if e["id"] == 20)
    assert node["tags"] == {"amenity": "bench"} and {"lat", "lon"} <= set(node)
    # the multipolygon and its untagged ring are in the tile it crosses, with members
    t1 = json.loads((out / "t_ep00_np01.json").read_text())["elements"]
    rel = next(e for e in t1 if e["type"] == "relation")
    assert rel["members"] == [{"type": "way", "ref": 102, "role": "outer"}]
    assert ("way", 102) in {(e["type"], e["id"]) for e in t1}
    # route and administrative boundary relations are skipped
    assert not any(e["type"] == "relation" and e["id"] in (201, 202) for e in t0 + t1)
    m = json.loads((tmp_path / "meta.json").read_text())
    assert m == meta and m["tiles"] == len(names) and m["unique"]["relations"] == 1


def test_margin_puts_element_in_neighbour(tiny, tmp_path):
    # building 100 is at x 100..140: within 50 m of the west edge of tile (0,0) only if margin >= 100
    out = tmp_path / "t"
    pbf.extract(tiny, out, tmp_path / "m.json", margin=150)
    assert (out / "t_em01_np00.json").exists()
    out2 = tmp_path / "t2"
    pbf.extract(tiny, out2, tmp_path / "m2.json", margin=50)
    assert not (out2 / "t_em01_np00.json").exists()


def test_load_tiles_dedupes(tiny, tmp_path):
    pbf.extract(tiny, tmp_path / "area", tmp_path / "area.meta.json")
    data = pbf.load_tiles("area", tmp_path)
    keys = [(e["type"], e["id"]) for e in data["elements"]]
    assert len(keys) == len(set(keys)) and ("way", 101) in keys
    assert pbf.load_tiles("nope", tmp_path) is None


def test_skip_relation():
    assert pbf.skip_relation({"type": "route"})
    assert pbf.skip_relation({"type": "boundary", "boundary": "administrative"})
    assert not pbf.skip_relation({"type": "multipolygon", "landuse": "forest"})
    assert not pbf.skip_relation({"type": "boundary", "boundary": "protected_area"})


def test_scan_cache_and_island_clip(tiny, tmp_path):
    cache = tmp_path / "scan.pkl"
    a = pbf.extract(tiny, tmp_path / "a", tmp_path / "a.json", scan_cache=cache)
    assert cache.exists()
    b = pbf.extract(tiny, tmp_path / "b", tmp_path / "b.json", scan_cache=cache)  # second run reuses the scan
    assert a["tiles"] == b["tiles"] and a["unique"] == b["unique"]
    assert all(grid.parse_tile_name(f.stem) in set(grid.tiles_in_bbox(grid.ISLAND_BBOX)) for f in (tmp_path / "a").glob("*.json"))
