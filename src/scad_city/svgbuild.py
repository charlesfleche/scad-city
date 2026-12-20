"""OSM data -> scene SVG (the `scad-city svg` command)."""

from __future__ import annotations

from pathlib import Path

from . import registry, svgdoc
from .geo import Projection
from .osm import OsmData


def parse_cull(text: str, proj: Projection) -> list[tuple[float, float]]:
    """'lat,lon lat,lon ...' -> ring in local meters."""
    ring = []
    for tok in text.split():
        lat, lon = (float(v) for v in tok.split(","))
        ring.append(proj.to_local(lat, lon))
    if len(ring) < 3:
        raise ValueError("a cull polygon needs at least 3 points")
    return ring


def build_svg(osm_data: dict, out: str | Path, cull_text: str | None = None, seed: int = 0,
              area: str = "area") -> dict:
    """Write the SVG; returns a per-type shape count. Keeps an existing cull layer and origin."""
    out = Path(out)
    osm = OsmData(osm_data)
    bbox = osm.bbox
    if bbox is None:
        raise ValueError("OSM json has no bbox (re-run `scad-city fetch`)")
    south, west, north, east = bbox
    old = svgdoc.read_svg(out) if out.exists() else None
    lat0, lon0 = ((old.origin_lat, old.origin_lon) if old
                  else ((south + north) / 2, (west + east) / 2))
    proj = Projection(lat0, lon0)
    if old:
        seed, area = old.seed if seed is None else seed, old.area
    doc = svgdoc.SceneSvg(lat0, lon0, seed or 0, area)
    if cull_text:
        doc.cull_elements = [svgdoc.cull_element(parse_cull(cull_text, proj))]
    elif old:
        doc.cull_elements = old.cull_elements

    types = registry.all_types()
    by_asset: dict[str, list] = {n: [] for n in types}
    for el in osm.tagged_elements():
        tags = el["tags"]
        for t in types.values():
            if t.match(tags):
                by_asset[t.name].extend(t.to_svg(el, osm, proj))
                break
    for t in types.values():
        by_asset[t.name].extend(t.generate(by_asset, doc.seed))

    layers = []
    for layer in registry.layers():
        items = []
        for t in types.values():
            if t.layer == layer:
                items += [(s, t.svg_style(s), t.svg_radius) for s in by_asset[t.name]]
        layers.append((layer, items))
    x0, y0 = proj.to_local(south, west)
    x1, y1 = proj.to_local(north, east)
    svgdoc.write_svg(out, doc, (x0, y0, x1, y1), layers)
    return {n: len(s) for n, s in by_asset.items()}
