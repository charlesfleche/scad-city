"""Asset type plugin interface: `Param`, `Shape`, `Part` and the `AssetType` base class.

To add an asset type: subclass `AssetType`, fill in `name`, `layer`, `kind`, `params`,
`overpass()`/`match()`/`to_svg()` (OSM -> SVG shapes) and `build()` (params -> geometry),
then register it in `scad_city.registry.BUILTIN` or via the `scad_city.assets` entry point.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Param:
    """One procedural parameter of an asset type."""

    name: str
    type: type
    default: Any
    help: str
    choices: list | None = None
    range: tuple | None = None  # (min, max), used for randomization
    from_svg: bool = False  # True: the SVG stage may set it from OSM data
    placement: bool = False  # per-instance placement param (angle, scale), not shape geometry

    def parse(self, value) -> Any:
        """Convert a string (from SVG/CLI) to the param type."""
        if self.type is bool:
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes")
        return self.type(value)

    def random(self, rng: random.Random) -> Any:
        if self.choices:
            return rng.choice(self.choices)
        if self.range and self.type is int:
            return rng.randint(int(self.range[0]), int(self.range[1]))
        if self.range:
            return round(rng.uniform(*self.range), 2)
        return self.default


@dataclass
class Shape:
    """A geometry in the scene SVG. Coordinates are local meters (x east, y north).

    polygon: rings[0] is the exterior, the others are holes.
    polyline: rings[0] is the line. point: rings[0][0] is the position.
    """

    kind: str  # "polygon" | "polyline" | "point"
    rings: list[list[tuple[float, float]]]
    params: dict = field(default_factory=dict)  # only SVG-known params
    id: str = ""
    asset: str = ""


@dataclass
class Part:
    """A build123d shape with a flat color (0-1 RGB)."""

    shape: Any
    color: tuple[float, float, float]


class AssetType:
    """Base class of all asset types (see docs/DESIGN.md)."""

    name: str = ""
    layer: str = ""
    kind: str = "footprint"  # "footprint" | "instanced" | "aggregate"
    geometry: str = "polygon"  # OSM geometry wanted: polygon | line | point
    params: list[Param] = []
    variant_count: int = 3
    svg_color: str = "#cccccc"  # human-facing color in the SVG
    svg_radius: float = 2.0  # radius of point markers in the SVG
    sample_scale: float = 1.0  # size of the sample footprints used by contact sheets
    tolerance: float = 0.12  # tessellation tolerance (m) and angular tolerance (rad)
    angular: float = 0.55

    # ---- OSM -> SVG -------------------------------------------------------------
    def svg_style(self, shape: Shape) -> str:
        """CSS style for the human-facing SVG (never used by the 3D pipeline)."""
        c = self.svg_color
        if shape.kind == "polygon":
            return f"fill:{c};fill-opacity:0.8;stroke:#333333;stroke-width:0.25"
        if shape.kind == "polyline":
            w = shape.params.get("width", 2)
            return f"fill:none;stroke:{c};stroke-width:{w};stroke-linecap:butt;stroke-opacity:0.8"
        return f"fill:{c};stroke:#222222;stroke-width:0.3"

    def overpass(self) -> list[str]:
        """Overpass QL statements (no bbox, no trailing `;`), e.g. `way["building"]`."""
        return []

    def match(self, tags: dict) -> bool:
        """Does an OSM element with these tags belong to this type?"""
        return False

    def svg_params(self, tags: dict) -> dict:
        """SVG-known params extracted from OSM tags."""
        return {}

    def to_svg(self, el: dict, osm, proj) -> list[Shape]:
        """Turn an OSM element into SVG shapes with the params the SVG knows."""
        geom = osm.geometry(el, self.geometry, proj)
        if geom is None or geom.is_empty:
            return []
        params = self.svg_params(el.get("tags", {}))
        out = []
        for i, g in enumerate(getattr(geom, "geoms", [geom])):
            sid = f"{el['type']}/{el['id']}" + (f"#{i}" if i else "")
            out.append(shape_from_geom(g, self.geometry, params, sid, self.name))
        return [s for s in out if s]

    def generate(self, shapes_by_asset: dict[str, list[Shape]], seed) -> list[Shape]:
        """Optionally invent extra shapes from the other layers (e.g. trees in parks)."""
        return []

    # ---- randomization / geometry ----------------------------------------------
    def randomize(self, svg_params: dict, rng: random.Random) -> dict:
        """Full parameter set: SVG values win, the rest is randomized."""
        out = {}
        for p in self.params:
            if p.name in svg_params:
                out[p.name] = p.parse(svg_params[p.name])
            else:
                out[p.name] = p.random(rng)
        return out

    def build(self, params: dict, variant: int, rng: random.Random) -> list[Part]:
        """Footprint/instanced types: geometry centred on the origin (z up)."""
        raise NotImplementedError

    def build_aggregate(self, shapes: list[dict], params: dict, variant: int,
                        rng: random.Random, extent, water) -> list[Part]:
        """Aggregate types: one geometry from many shapes (dicts with kind/rings/params)."""
        raise NotImplementedError

    def sample(self, rng: random.Random):
        """Aggregate types: (shapes, extent, water) used for contact sheets."""
        return [], [[(-30, -30), (30, -30), (30, 30), (-30, 30)]], []

    def describe(self) -> str:
        lines = [f"{self.name}: layer={self.layer} kind={self.kind} variants={self.variant_count}",
                 "  OSM queries: " + ("; ".join(self.overpass()) or "(none)"),
                 "  params:"]
        for p in self.params:
            extra = []
            if p.choices:
                extra.append(f"choices={p.choices}")
            if p.range:
                extra.append(f"range={p.range}")
            if p.from_svg:
                extra.append("from-svg")
            lines.append(f"    {p.name} ({p.type.__name__}, default={p.default!r}) {p.help} "
                         + " ".join(extra))
        return "\n".join(lines)


def shape_from_geom(g, geometry: str, params: dict, sid: str, asset: str) -> Shape | None:
    """Convert a shapely geometry to a `Shape` (None if empty/degenerate)."""
    if geometry == "polygon":
        if g.geom_type != "Polygon" or g.is_empty:
            return None
        rings = [list(g.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in g.interiors]
        return Shape("polygon", rings, dict(params), sid, asset)
    if geometry == "line":
        if g.geom_type != "LineString" or g.is_empty:
            return None
        return Shape("polyline", [list(g.coords)], dict(params), sid, asset)
    if g.geom_type != "Point":
        return None
    return Shape("point", [[(g.x, g.y)]], dict(params), sid, asset)


def script_main(asset_type: AssetType):
    """Make an asset module runnable: `python -m scad_city.assets.tree --param height=9 -o out.usda`."""
    import sys

    from ..cli import main

    main(["generate", asset_type.name, *sys.argv[1:]])
