"""`scad-city analyze`: which registered asset type handles each OSM element, and what is left."""

from __future__ import annotations

from collections import defaultdict

from . import registry
from .osm import OsmData

# tag keys that say what an element *is*, most telling first
MAIN_KEYS = ["building", "highway", "railway", "waterway", "natural", "landuse", "leisure", "amenity", "man_made",
             "power", "barrier", "shop", "tourism", "historic", "sport", "public_transport", "emergency",
             "advertising", "street_cabinet", "office", "craft", "place", "boundary", "route", "type", "traffic_calming",
             "entrance", "door", "crossing", "kerb", "cycleway", "bicycle", "parking", "surface"]
# keys that never describe the kind of object
NOISE = ("name", "source", "addr:", "ref", "note", "fixme", "check_date", "created_by", "wikidata", "wikipedia",
         "operator", "opening_hours", "phone", "website", "email", "description", "alt_name", "old_name", "brand",
         "start_date", "layer", "level", "image", "mapillary", "survey", "contact:", "name:", "ref:", "source:")


def main_tag(tags: dict) -> str:
    for k in MAIN_KEYS:
        if k in tags:
            return f"{k}={tags[k]}"
    for k in sorted(tags):
        if not k.startswith(NOISE) and k not in NOISE:
            return f"{k}={tags[k]}"
    return "(only descriptive tags)"


def geometry_kind(el: dict) -> str:
    if el["type"] == "node":
        return "node"
    if el["type"] == "relation":
        return "relation"
    n = el.get("nodes", [])
    return "area" if len(n) >= 4 and n[0] == n[-1] else "way"


def _center(el, osm: OsmData):
    if el["type"] == "node":
        return el["lat"], el["lon"]
    if el["type"] == "way":
        pts = [osm.nodes[n] for n in el.get("nodes", []) if n in osm.nodes]
    else:
        pts = []
        for m in el.get("members", []):
            if m["type"] == "way" and m["ref"] in osm.ways:
                pts += [osm.nodes[n] for n in osm.ways[m["ref"]].get("nodes", []) if n in osm.nodes]
    if not pts:
        return None
    return sum(p["lat"] for p in pts) / len(pts), sum(p["lon"] for p in pts) / len(pts)


def _area_m2(el: dict, osm: OsmData, proj) -> float:
    """Polygon area in m2 of an area way or multipolygon relation (0 if it has none)."""
    if geometry_kind(el) not in ("area", "relation"):
        return 0.0
    try:
        g = osm.geometry(el, "polygon", proj)
    except Exception:  # noqa: BLE001  broken rings
        return 0.0
    return g.area if g is not None else 0.0


def analyze(data: dict, samples: int = 3) -> dict:
    from . import grid

    osm = OsmData(data)
    proj = grid.projection()
    types = registry.all_types()
    handled: dict[str, int] = {n: 0 for n in types}
    groups: dict[str, dict] = {}
    tagged = 0
    for el in osm.tagged_elements():
        tagged += 1
        tags = el["tags"]
        for t in types.values():
            if t.match(tags):
                handled[t.name] += 1
                break
        else:
            g = groups.setdefault(main_tag(tags), {"tag": main_tag(tags), "count": 0, "kinds": defaultdict(int),
                                                    "samples": [], "lats": [], "lons": [], "other_keys": defaultdict(int),
                                                    "area_m2": 0.0})
            g["count"] += 1
            g["area_m2"] += _area_m2(el, osm, proj)
            g["kinds"][geometry_kind(el)] += 1
            c = _center(el, osm)
            if c:
                g["lats"].append(c[0])
                g["lons"].append(c[1])
            for k in tags:
                if not k.startswith(NOISE) and k not in NOISE:
                    g["other_keys"][k] += 1
            if len(g["samples"]) < samples:
                g["samples"].append({"id": f"{el['type']}/{el['id']}", "tags": tags,
                                     "at": [round(v, 6) for v in c] if c else None})
    unhandled = []
    for g in sorted(groups.values(), key=lambda g: (-g["count"], g["tag"])):
        la, lo = g.pop("lats"), g.pop("lons")
        g["kinds"] = dict(g["kinds"])
        g["area_m2"] = round(g["area_m2"])
        g["other_keys"] = dict(sorted(g["other_keys"].items(), key=lambda kv: -kv[1])[:8])
        g["area"] = ({"lat": [round(min(la), 5), round(max(la), 5)], "lon": [round(min(lo), 5), round(max(lo), 5)],
                      "mean": [round(sum(la) / len(la), 5), round(sum(lo) / len(lo), 5)]} if la else None)
        unhandled.append(g)
    return {"bbox": osm.bbox, "elements": len(data["elements"]), "tagged": tagged,
            "handled": handled, "handled_total": sum(handled.values()),
            "unhandled_total": sum(g["count"] for g in unhandled), "unhandled": unhandled,
            "unhandled_by_area": sorted(((g["tag"], g["area_m2"]) for g in unhandled if g["area_m2"]), key=lambda t: -t[1])}


def format_text(r: dict, top: int | None = None) -> str:
    out = [f"bbox {r['bbox']}: {r['elements']} elements, {r['tagged']} tagged; "
           f"{r['handled_total']} handled, {r['unhandled_total']} unhandled", "", "HANDLED (first matching type)"]
    out += [f"  {n:22} {c:6}" for n, c in r["handled"].items() if c]
    out += ["", "UNHANDLED polygons ranked by area (km2)"]
    out += [f"{a / 1e6:9.2f}  {t}" for t, a in r.get("unhandled_by_area", [])[:60]]
    out += ["", "UNHANDLED (main tag, count, geometry kinds)"]
    for g in r["unhandled"][:top]:
        kinds = " ".join(f"{k}:{v}" for k, v in g["kinds"].items())
        out.append(f"{g['count']:6}  {g['tag']:42} {kinds}" + (f"  {g['area_m2'] / 1e6:.2f} km2" if g.get("area_m2") else ""))
        extra = " ".join(f"{k}({v})" for k, v in g["other_keys"].items() if not g["tag"].startswith(k + "="))
        if extra:
            out.append(f"        also: {extra}")
        if g["area"]:
            out.append(f"        around lat,lon {g['area']['mean'][0]},{g['area']['mean'][1]} "
                       f"(lat {g['area']['lat'][0]}..{g['area']['lat'][1]}, lon {g['area']['lon'][0]}..{g['area']['lon'][1]})")
        for s in g["samples"]:
            tg = ", ".join(f"{k}={v}" for k, v in list(s["tags"].items())[:6])
            out.append(f"        e.g. {s['id']} @{s['at']}: {tg}")
    return "\n".join(out)
