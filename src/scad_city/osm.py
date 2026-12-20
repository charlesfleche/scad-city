"""OpenStreetMap access: Overpass fetch (cached) and geometry assembly with shapely."""

from __future__ import annotations

import datetime
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import linemerge, polygonize, unary_union

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
USER_AGENT = "scad-city/0.1"


BROAD = ["nwr"]  # everything with a tag or without: analysis can then find unhandled objects
FILTER_KEYS = ["building", "highway", "railway", "landuse", "leisure", "amenity", "natural", "waterway", "man_made",
               "power", "barrier", "shop", "tourism", "historic", "sport", "public_transport", "emergency",
               "advertising", "street_cabinet"]


def filtered_statements(extra: list[str]) -> list[str]:
    """Fallback when the broad query is too big: ways/relations with a known key, every tagged node,
    plus the statements of the registered asset types."""
    st = [f'{k}["{key}"]' for key in FILTER_KEYS for k in ("way", "rel")] + ['node[~"."~"."]']
    return st + [s for s in extra if s not in st]


def build_query(statements: list[str], bbox: tuple[float, float, float, float]) -> str:
    """Union of all statements restricted to bbox (south, west, north, east)."""
    b = ",".join(str(v) for v in bbox)
    body = "\n".join(f"  {s}({b});" for s in statements)
    return f"[out:json][timeout:180];\n(\n{body}\n);\nout body;\n>;\nout skel qt;\n"


def cache_paths(area: str, root: str | Path = "build/osm") -> tuple[Path, Path]:
    """(raw Overpass json, meta sidecar) of an area."""
    root = Path(root)
    return root / f"{area}.json", root / f"{area}.meta.json"


def load_cache(area: str, root: str | Path = "build/osm") -> dict | None:
    cache, _ = cache_paths(area, root)
    return json.loads(cache.read_text()) if cache.exists() else None


def cached_meta(area: str, root: str | Path = "build/osm") -> dict:
    _, meta = cache_paths(area, root)
    return json.loads(meta.read_text()) if meta.exists() else {}


def dedupe(elements: list[dict]) -> list[dict]:
    """Overpass prints nodes twice (`out body` then the `>` recursion as skeleton, without tags):
    keep one element per (type, id), the one with tags."""
    best: dict = {}
    for e in elements:
        k = (e["type"], e["id"])
        if k not in best or (e.get("tags") and not best[k].get("tags")):
            best[k] = e
    return list(best.values())


def _post(query: str, bbox, urls) -> tuple[dict, str]:
    data = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for url in urls:
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=240) as r:
                    result = json.loads(r.read())
                if "elements" not in result:
                    raise json.JSONDecodeError("no elements", "", 0)
                return result, url
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                last = e
                time.sleep(2 + 4 * attempt)
    raise RuntimeError(f"Overpass failed: {last}")


def download(area: str, bbox, extra_statements: list[str] = (), force: bool = False,
             root: str | Path = "build/osm", urls=None) -> tuple[dict, dict]:
    """Download the raw OSM data of a bbox into `<root>/<area>.json` + `<area>.meta.json`
    (bbox, area, time, endpoint, query, element counts). A present cache is reused unless `force`.
    Returns (data, meta)."""
    cache, metaf = cache_paths(area, root)
    if cache.exists() and not force:
        data = json.loads(cache.read_text())
        return data, cached_meta(area, root) or {"bbox": data.get("scad_city", {}).get("bbox")}
    bbox = tuple(float(v) for v in bbox)
    urls = urls or OVERPASS_URLS
    try:
        query = build_query(BROAD, bbox)
        result, url = _post(query, bbox, urls)
        mode = "broad"
    except RuntimeError as e:  # too big or timeout: known keys only
        print(f"broad Overpass query failed ({e}); using the filtered query")
        query = build_query(filtered_statements(list(extra_statements)), bbox)
        result, url = _post(query, bbox, urls)
        mode = "filtered"
    els = result["elements"] = dedupe(result["elements"])
    counts = {t: sum(e["type"] == t for e in els) for t in ("node", "way", "relation")}
    counts["tagged"] = sum(bool(e.get("tags")) for e in els)
    meta = {"area": area, "bbox": list(bbox), "downloaded": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "endpoint": url, "query_mode": mode, "query": query, "counts": counts,
            "osm_base": result.get("osm3s", {}).get("timestamp_osm_base")}
    result["scad_city"] = {"bbox": list(bbox), "query": query}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(result))
    metaf.write_text(json.dumps(meta, indent=1))
    return result, meta


class OsmData:
    """Indexed Overpass JSON with helpers producing shapely geometry in local meters."""

    def __init__(self, data: dict):
        self.data = data
        data = {**data, "elements": dedupe(data["elements"])}
        self.nodes = {e["id"]: e for e in data["elements"] if e["type"] == "node"}
        self.ways = {e["id"]: e for e in data["elements"] if e["type"] == "way"}
        self.relations = {e["id"]: e for e in data["elements"] if e["type"] == "relation"}
        self.bbox = data.get("scad_city", {}).get("bbox")

    def tagged_elements(self):
        """Elements with tags (nodes only if tagged; skeleton nodes are skipped)."""
        for group in (self.nodes, self.ways, self.relations):
            for el in group.values():
                if el.get("tags"):
                    yield el

    def way_points(self, way: dict, proj) -> list[tuple[float, float]]:
        pts = []
        for nid in way.get("nodes", []):
            n = self.nodes.get(nid)
            if n is not None:
                pts.append(proj.to_local(n["lat"], n["lon"]))
        return pts

    def geometry(self, el: dict, want: str, proj):
        """Shapely geometry for an element: want = polygon | line | point (None if impossible)."""
        t = el["type"]
        if t == "node":
            return Point(*proj.to_local(el["lat"], el["lon"])) if want == "point" else None
        if t == "way":
            pts = self.way_points(el, proj)
            if want == "line":
                return LineString(pts) if len(pts) >= 2 else None
            if want == "polygon" and len(pts) >= 4 and pts[0] == pts[-1]:
                return _clean(Polygon(pts))
            return None
        if t == "relation" and want == "polygon":
            return self._multipolygon(el, proj)
        return None

    def _multipolygon(self, rel: dict, proj):
        def rings(role):
            lines = []
            for m in rel.get("members", []):
                if m["type"] == "way" and m.get("role") == role and m["ref"] in self.ways:
                    pts = self.way_points(self.ways[m["ref"]], proj)
                    if len(pts) >= 2:
                        lines.append(LineString(pts))
            if not lines:
                return []
            u = unary_union(lines)
            if u.geom_type == "MultiLineString":
                u = linemerge(u)
            return list(polygonize(getattr(u, "geoms", [u])))

        outers = rings("outer")
        if not outers:
            return None
        geom = unary_union(outers)
        inners = rings("inner")
        if inners:
            geom = geom.difference(unary_union(inners))
        return _clean(geom)


def _clean(geom):
    """Fix invalid polygons and drop slivers."""
    if not geom.is_valid:
        geom = geom.buffer(0)
    if geom.is_empty or geom.area < 1.0:
        return None
    return geom if geom.geom_type in ("Polygon", "MultiPolygon") else None
