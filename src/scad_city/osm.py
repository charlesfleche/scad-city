"""OpenStreetMap access: Overpass fetch (cached) and geometry assembly with shapely."""

from __future__ import annotations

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


def build_query(statements: list[str], bbox: tuple[float, float, float, float]) -> str:
    """Union of all statements restricted to bbox (south, west, north, east)."""
    b = ",".join(str(v) for v in bbox)
    body = "\n".join(f"  {s}({b});" for s in statements)
    return f"[out:json][timeout:120];\n(\n{body}\n);\nout body;\n>;\nout skel qt;\n"


def fetch(bbox, statements: list[str], cache: str | Path, force: bool = False) -> dict:
    """Run the query (or reuse the cache file). The result gets a `scad_city` key with the bbox."""
    cache = Path(cache)
    if cache.exists() and not force:
        return json.loads(cache.read_text())
    query = build_query(statements, bbox)
    data = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for url in OVERPASS_URLS:
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=180) as r:
                    result = json.loads(r.read())
                result["scad_city"] = {"bbox": list(bbox), "query": query}
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(result))
                return result
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                last = e
                time.sleep(2 + 4 * attempt)
    raise RuntimeError(f"Overpass fetch failed: {last}")


class OsmData:
    """Indexed Overpass JSON with helpers producing shapely geometry in local meters."""

    def __init__(self, data: dict):
        self.data = data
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
