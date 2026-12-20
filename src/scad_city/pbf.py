"""Cut an OSM PBF extract (Geofabrik) into per-tile Overpass-JSON files for the island grid.

`extract(pbf, out_dir)` writes `<out_dir>/<tile>.json`, one per grid tile (see grid.py) that holds data, in the
same `{"elements": [...]}` format as an Overpass `out body` answer, so osm.OsmData reads them unchanged.
A tile file holds every element whose geometry touches the tile grown by MARGIN meters, the nodes of those ways,
and the member ways (with their nodes) of those relations, even when they lie outside the tile, so polygons stay
complete. Elements repeat across tiles; the importer dedupes and assigns ownership by centroid.

Passes over the PBF (pyosmium reads in parallel, entity types are skipped at the source):
  1. nodes: keep the ones inside the island bbox (location, tags).
  2. ways + relations: keep ways with a node in the bbox, and relations with a member that is kept.
  2b. ways again, only for the member ways of kept relations that lie outside the bbox.
  3. nodes again, only for the nodes of kept ways that lie outside the bbox.
"""

from __future__ import annotations

import datetime
import json
import math
import sys
from pathlib import Path

import numpy as np
import osmium
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from . import grid

BIG_RELATION_NODES = 20000  # above this many member nodes, a tile only gets the member ways that touch it
MARGIN = 50.0  # meters a tile is grown by when selecting elements
OUT_DIR = Path("build/osm/montreal")
META = Path("build/osm/montreal.meta.json")
ENT = osmium.osm.osm_entity_bits

# relation types that only bloat the tiles (bus routes, turn restrictions...) and every boundary but parks
SKIP_REL_TYPES = {"route", "route_master", "restriction", "public_transport", "destination_sign", "enforcement",
                  "site", "associatedStreet", "street", "network", "superroute"}
KEEP_BOUNDARIES = {"protected_area", "national_park"}


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def skip_relation(tags: dict) -> bool:
    t = tags.get("type")
    if t in SKIP_REL_TYPES:
        return True
    if t == "boundary" or "boundary" in tags:
        return tags.get("boundary") not in KEEP_BOUNDARIES
    return False


def _tags(o) -> dict:
    return {t.k: t.v for t in o.tags}


class Scan:
    """What the passes collect."""

    def __init__(self, bbox):
        self.bbox = tuple(bbox)
        self.s, self.w, self.n, self.e = bbox
        self.loc: dict[int, tuple[float, float]] = {}
        self.ntags: dict[int, dict] = {}  # tagged nodes inside the bbox
        self.ways: dict[int, tuple[list[int], dict]] = {}
        self.rels: dict[int, tuple[list[tuple[str, int, str]], dict]] = {}
        self.big: set[int] = set()
        self.stats = {"nodes_scanned": 0, "ways_scanned": 0, "relations_scanned": 0}

    def inside(self, lat, lon) -> bool:
        return self.s <= lat <= self.n and self.w <= lon <= self.e


def scan(pbf: str | Path, bbox=grid.ISLAND_BBOX) -> Scan:
    sc = Scan(bbox)
    s, w, n, e = bbox
    # pass 1: nodes inside the bbox
    loc, ntags, count = sc.loc, sc.ntags, 0
    for o in osmium.FileProcessor(str(pbf), ENT.NODE):
        count += 1
        l = o.location
        if not l.valid():
            continue
        lat, lon = l.lat, l.lon
        if s <= lat <= n and w <= lon <= e:
            loc[o.id] = (lat, lon)
            if o.tags:
                ntags[o.id] = _tags(o)
    sc.stats["nodes_scanned"] = count
    _log(f"pass 1: {count} nodes scanned, {len(loc)} in the bbox ({len(ntags)} tagged)")

    # pass 2: ways touching the bbox, relations with a kept member
    ways, rels = sc.ways, sc.rels
    count = rcount = 0
    for o in osmium.FileProcessor(str(pbf), ENT.WAY | ENT.RELATION):
        if isinstance(o, osmium.osm.Way):
            count += 1
            refs = [r.ref for r in o.nodes]
            if any(r in loc for r in refs):
                ways[o.id] = (refs, _tags(o))
        else:
            rcount += 1
            tags = _tags(o)
            if skip_relation(tags):
                continue
            members = [(m.type, m.ref, m.role) for m in o.members if m.type in ("n", "w")]
            if any((t == "w" and r in ways) or (t == "n" and r in loc) for t, r, _ in members):
                rels[o.id] = (members, tags)
    sc.stats["ways_scanned"], sc.stats["relations_scanned"] = count, rcount
    _log(f"pass 2: {count} ways, {rcount} relations scanned; kept {len(ways)} ways, {len(rels)} relations")

    # pass 2b: member ways outside the bbox
    missing = {r for members, _ in rels.values() for t, r, _ in members if t == "w" and r not in ways}
    if missing:
        top = max(missing)
        for o in osmium.FileProcessor(str(pbf), ENT.WAY):
            if o.id in missing:
                ways[o.id] = ([r.ref for r in o.nodes], _tags(o))
                missing.discard(o.id)
                if not missing:
                    break
            elif o.id > top:
                break
        _log(f"pass 2b: {len(ways)} ways after adding relation members")

    # pass 3: nodes of kept ways outside the bbox
    need = {r for refs, _ in ways.values() for r in refs if r not in loc}
    if need:
        top = max(need)
        for o in osmium.FileProcessor(str(pbf), ENT.NODE):
            if o.id in need:
                loc[o.id] = (o.location.lat, o.location.lon)
                need.discard(o.id)
                if not need:
                    break
            elif o.id > top:
                break
        _log(f"pass 3: {len(loc)} node locations")
    return sc


class Tiler:
    """Which grid tiles each element touches (tiles grown by `margin`)."""

    def __init__(self, sc: Scan, margin: float = MARGIN):
        self.sc, self.margin = sc, margin
        self.proj = grid.projection()
        ts = grid.tiles_in_bbox(sc.bbox)
        self.island = (min(i for i, _ in ts), min(j for _, j in ts), max(i for i, _ in ts), max(j for _, j in ts))
        self.ky, self.kx, self.lat0, self.lon0 = self.proj.ky, self.proj.kx, grid.ORIGIN_LAT, grid.ORIGIN_LON

    def local(self, lat, lon):
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)

    def _range(self, minx, miny, maxx, maxy):
        m, S = self.margin, grid.SIZE
        a, b, c, d = self.island  # clip to the island: a river that runs 500 km on must not make 500 km of tiles
        return (max(a, math.floor((minx - m) / S)), max(b, math.floor((miny - m) / S)),
                min(c, math.floor((maxx + m) / S)), min(d, math.floor((maxy + m) / S)))

    def tiles_of_geom(self, geom) -> list[tuple[int, int]]:
        """Tiles whose margin-grown square intersects the shapely geometry."""
        i0, j0, i1, j1 = self._range(*geom.bounds)
        if i0 > i1 or j0 > j1:
            return []
        if i0 == i1 and j0 == j1:
            return [(i0, j0)]
        cand = [(i, j) for j in range(j0, j1 + 1) for i in range(i0, i1 + 1)]
        m, S = self.margin, grid.SIZE
        boxes = shapely.box(*np.array([(i * S - m, j * S - m, (i + 1) * S + m, (j + 1) * S + m) for i, j in cand]).T)
        shapely.prepare(geom)
        hit = shapely.intersects(geom, boxes)
        return [c for c, h in zip(cand, hit) if h]

    def way_geom(self, refs):
        pts = [self.local(*self.sc.loc[r]) for r in refs if r in self.sc.loc]
        if not pts:
            return None
        if len(pts) == 1:
            return Point(pts[0])
        line = LineString(pts)
        if len(pts) >= 4 and pts[0] == pts[-1]:
            try:
                poly = Polygon(pts)
                if poly.is_valid and poly.area > 0:
                    return poly
            except Exception:  # noqa: BLE001
                pass
        return line

    def tiles_of_way(self, refs) -> list[tuple[int, int]]:
        g = self.way_geom(refs)
        return self.tiles_of_geom(g) if g is not None else []

    def tiles_of_relation(self, members) -> list[tuple[int, int]]:
        lines, tiles = [], set()
        for t, r, _ in members:
            if t == "w" and r in self.sc.ways:
                g = self.way_geom(self.sc.ways[r][0])
                if g is not None:
                    lines.append(LineString(g.exterior.coords) if g.geom_type == "Polygon" else g)
            elif t == "n" and r in self.sc.loc:
                tiles.update(self.tiles_of_geom(Point(self.local(*self.sc.loc[r]))))
        if lines:
            u = unary_union([ln for ln in lines if ln.geom_type == "LineString"])
            polys = list(polygonize(getattr(u, "geoms", [u])))
            g = unary_union(polys) if polys else u
            if not g.is_empty:
                tiles.update(self.tiles_of_geom(g))
            if polys:  # rings that are not closed by the extract still count where their lines are
                tiles.update(self.tiles_of_geom(u))
        return sorted(tiles)


def assign(sc: Scan, margin: float = MARGIN) -> dict[tuple[int, int], dict]:
    """tile -> {"nodes": set, "ways": set, "rels": set} of element ids (before closing over members)."""
    tl = Tiler(sc, margin)
    out: dict[tuple[int, int], dict] = {}

    def slot(t):
        return out.setdefault(t, {"nodes": set(), "ways": set(), "rels": set(), "part": set()})

    member_ways = {r for members, _ in sc.rels.values() for t, r, _ in members if t == "w"}
    for nid in sc.ntags:
        for t in tl.tiles_of_geom(Point(tl.local(*sc.loc[nid]))):
            slot(t)["nodes"].add(nid)
    for wid, (refs, tags) in sc.ways.items():
        if not tags and wid not in member_ways:
            continue  # an untagged way that no relation uses draws nothing
        for t in tl.tiles_of_way(refs):
            slot(t)["ways"].add(wid)
    for rid, (members, tags) in sc.rels.items():
        tiles = tl.tiles_of_relation(members)
        for t in tiles:
            slot(t)["rels"].add(rid)
        if sum(len(sc.ways[r][0]) for k, r, _ in members if k == "w" and r in sc.ways) > BIG_RELATION_NODES:
            sc.big.add(rid)  # a river or a huge park: only the member ways that touch the tile go in
            for k, r, _ in members:
                if k == "w" and r in sc.ways:
                    for t in tl.tiles_of_way(sc.ways[r][0]):
                        slot(t)["part"].add(r)
    return out


def _node_el(sc: Scan, nid: int) -> dict:
    lat, lon = sc.loc[nid]
    el = {"type": "node", "id": nid, "lat": round(lat, 7), "lon": round(lon, 7)}
    if nid in sc.ntags:
        el["tags"] = sc.ntags[nid]
    return el


def tile_elements(sc: Scan, ids: dict) -> list[dict]:
    """Close a tile's ids over relation members, then build the Overpass-style element list."""
    ways = set(ids["ways"])
    nodes = set(ids["nodes"])
    for rid in ids["rels"]:
        for t, r, _ in sc.rels[rid][0]:
            if t == "w" and r in sc.ways:
                if rid not in sc.big or r in ids["part"]:
                    ways.add(r)
            elif t == "n" and r in sc.loc:
                nodes.add(r)
    for wid in ways:
        nodes.update(r for r in sc.ways[wid][0] if r in sc.loc)
    els = [_node_el(sc, n) for n in sorted(nodes)]
    for wid in sorted(ways):
        refs, tags = sc.ways[wid]
        el = {"type": "way", "id": wid, "nodes": [r for r in refs if r in sc.loc]}
        if tags:
            el["tags"] = tags
        els.append(el)
    for rid in sorted(ids["rels"]):
        members, tags = sc.rels[rid]
        els.append({"type": "relation", "id": rid, "members": [
            {"type": {"n": "node", "w": "way"}[t], "ref": r, "role": role} for t, r, role in members
            if (t == "w" and r in ways) or (t == "n" and r in sc.loc)], "tags": tags})
    return els


def extract(pbf: str | Path, out_dir: str | Path = OUT_DIR, meta_path: str | Path = META,
            bbox=grid.ISLAND_BBOX, margin: float = MARGIN, scan_cache=None) -> dict:
    """Cut `pbf` into tile files; returns the meta dict that is also written to `meta_path`."""
    pbf, out_dir = Path(pbf), Path(out_dir)
    sc = None
    if scan_cache and Path(scan_cache).exists() and Path(scan_cache).stat().st_mtime > pbf.stat().st_mtime:
        import pickle
        sc = pickle.loads(Path(scan_cache).read_bytes())
        if sc.bbox != tuple(bbox):
            sc = None
        else:
            _log(f"reusing the scan {scan_cache}")
    if sc is None:
        sc = scan(pbf, bbox)
        if scan_cache:
            import pickle
            Path(scan_cache).write_bytes(pickle.dumps(sc, protocol=5))
    _log("assigning elements to tiles")
    tiles = assign(sc, margin)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("t_e*.json"):
        old.unlink()
    totals = {"node": 0, "way": 0, "relation": 0}
    size = 0
    files = {}
    island = set(grid.tiles_in_bbox(bbox))  # long ways and relations reach tiles far outside the island
    for (i, j), ids in sorted(tiles.items()):
        if (i, j) not in island:
            continue
        els = tile_elements(sc, ids)
        counts = {t: sum(e["type"] == t for e in els) for t in totals}
        if not (counts["way"] or counts["relation"] or ids["nodes"]):
            continue
        path = out_dir / f"{grid.tile_name(i, j)}.json"
        with path.open("w") as f:
            f.write('{"elements":[\n')
            f.write(",\n".join(json.dumps(e, separators=(",", ":")) for e in els))
            f.write("\n]}\n")
        for t in totals:
            totals[t] += counts[t]
        size += path.stat().st_size
        files[path.stem] = counts
    meta = {"source_pbf": str(pbf), "pbf_bytes": pbf.stat().st_size,
            "pbf_mtime": datetime.datetime.fromtimestamp(pbf.stat().st_mtime, datetime.timezone.utc).isoformat(timespec="seconds"),
            "extracted": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "bbox": list(bbox), "margin_m": margin, "tile_size_m": grid.SIZE,
            "tiles": len(files), "bytes": size, "element_entries": totals,
            "unique": {"nodes": len(sc.loc), "ways": len(sc.ways), "relations": len(sc.rels),
                       "tagged_nodes": len(sc.ntags)},
            "scanned": sc.stats, "per_tile": files}
    Path(meta_path).parent.mkdir(parents=True, exist_ok=True)
    Path(meta_path).write_text(json.dumps(meta, indent=1))
    return meta


def load_tiles(area: str, root: str | Path = "build/osm") -> dict | None:
    """All the tile files of `<root>/<area>/` merged into one Overpass-style dict (one element per id)."""
    folder = Path(root) / area
    files = sorted(folder.glob("t_e*.json")) if folder.is_dir() else []
    if not files:
        return None
    best: dict = {}
    for f in files:
        for e in json.loads(f.read_text())["elements"]:
            best[(e["type"], e["id"])] = e
    return {"elements": list(best.values()), "scad_city": {"bbox": list(grid.ISLAND_BBOX), "tiles": len(files)}}
