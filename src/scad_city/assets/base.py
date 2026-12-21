"""Asset type plugin interface: `Param`, `Shape`, `Part` and the `AssetType` base class.

To add an asset type: subclass `AssetType`, fill in `name`, `layer`, `kind`, `params`,
`overpass()`/`match()`/`osm_params()` (OSM -> flat guide shapes) and `build()` (params -> geometry),
then register it in `scad_city.registry.BUILTIN` or via the `scad_city.assets` entry point.
"""

from __future__ import annotations

import random
import re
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
    from_svg: bool = False  # True: known from OSM (written to osm.usda as `city:<name>`); alias: from_osm
    from_osm: bool = False  # same meaning as from_svg (new name); either flag works
    placement: bool = False  # per-instance placement param (angle, scale), not shape geometry

    @property
    def known_from_osm(self) -> bool:
        return self.from_svg or self.from_osm

    def parse(self, value) -> Any:
        """Convert a string (from USD/CLI) to the param type."""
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
    """In-memory record of one OSM element (or generated element) before it becomes a guide
    prim in osm.usda, and what `plan` reads back from the composed stage. Coordinates are local meters (x east, y north).

    polygon: rings[0] is the exterior, the others are holes.
    polyline: rings[0] is the line. point: rings[0][0] is the position.
    """

    kind: str  # "polygon" | "polyline" | "point"
    rings: list[list[tuple[float, float]]]
    params: dict = field(default_factory=dict)  # only the params OSM knows (`city:<name>` attributes)
    id: str = ""
    asset: str = ""
    tags: dict = field(default_factory=dict)  # raw OSM tags (kept in the prim's customData)
    prim: str = ""  # USD prim path (set when read back from a composed stage)


@dataclass
class Part:
    """A build123d shape with a flat color (0-1 RGB)."""

    shape: Any
    color: tuple[float, float, float]
    lit: bool = False  # emissive night-light geometry (written to the separate `lit_windows` mesh)
    fixed: bool = False  # aggregates: already in final (terrain) coordinates, not draped by `ground_ctx.drape_parts`
    wall: tuple | None = None  # aggregates: (bottom, top_min) quay wall, see `ground_ctx.drape_parts`


class AssetType:
    """Base class of all asset types (see docs/DESIGN.md)."""

    name: str = ""
    layer: str = ""
    kind: str = "footprint"  # "footprint" | "instanced" | "aggregate"
    geometry: str = "polygon"  # OSM geometry wanted: polygon | line | point
    params: list[Param] = []
    variant_count: int = 3
    variant_names: list[str] = []  # human-readable variant names, one per variant (USD variant set)
    guide_color: str | None = None  # displayColor of the flat guide polygons (hex); default grey
    guide_radius: float = 2.0  # radius (m) of the disc drawn for point proxies
    drape: bool = True  # aggregates: the built mesh follows the terrain (False: the type places its own z, e.g. wires)
    drape_lift: float = 0.08  # m above the terrain surface when draped (the ground itself: 0)
    tile_clip: bool = True  # aggregates: shapes are clipped to each tile (False: kept whole in the tile that owns them, e.g. wires)
    unique: bool = False  # instanced: a hand-placed landmark (one `render` prim per placement, see placements.py), not a PointInstancer
    detail: bool = False  # generated fine detail (back gardens...): an island import (`showcase.txt` exists) only invents it in the showcase tiles
    on_water: bool = False  # True: instanced props that float (boats, ducks); `plan` drops them when not inside an active water polygon
    sample_scale: float = 1.0  # size of the sample footprints used by contact sheets
    tolerance: float = 0.12  # tessellation tolerance (m) and angular tolerance (rad)
    angular: float = 0.55

    # ---- OSM -> guide -----------------------------------------------------------
    def shape_color(self, shape: Shape) -> str:
        """Hex displayColor of a guide (override for per-shape colors, e.g. landuse)."""
        return self.guide_color or getattr(self, "svg_color", None) or "#cccccc"

    def get_variant_names(self) -> list[str]:
        """`variant_names`, or derived names (`variant_0`...) when a type does not define them."""
        names = list(self.variant_names)
        if (len(names) != self.variant_count or len(set(names)) != len(names)
                or not all(re.fullmatch(r"[A-Za-z_]\w*", n) for n in names)):
            names = [f"variant_{i}" for i in range(self.variant_count)]
        return names

    def overpass(self) -> list[str]:
        """Overpass QL statements (no bbox, no trailing `;`), e.g. `way["building"]`."""
        return []

    def match(self, tags: dict) -> bool:
        """Does an OSM element with these tags belong to this type?"""
        return False

    def osm_params(self, tags: dict) -> dict:
        """Params OSM knows, from the element tags: written as `city:<name>` attributes in
        osm.usda and fed to `randomize()`. Only put what OSM actually says (no random choices)."""
        return self.svg_params(tags)

    def svg_params(self, tags: dict) -> dict:  # legacy name of osm_params (kept for old types)
        return {}

    def to_guide(self, el: dict, osm, proj) -> list[Shape]:
        """Turn an OSM element into `Shape`s (one guide prim each). Default: geometry from
        `self.geometry` + `osm_params()`. Override for special cases (filtering, one shape per segment)."""
        return self.to_svg(el, osm, proj)

    def to_svg(self, el: dict, osm, proj) -> list[Shape]:  # legacy name of to_guide (kept for old types)
        geom = osm.geometry(el, self.geometry, proj)
        if geom is None or geom.is_empty:
            return []
        params = self.osm_params(el.get("tags", {}))
        out = []
        for i, g in enumerate(getattr(geom, "geoms", [geom])):
            sid = f"{el['type']}/{el['id']}" + (f"#{i}" if i else "")
            out.append(shape_from_geom(g, self.geometry, params, sid, self.name))
        return [s for s in out if s]

    def prepare(self, by_type: dict[str, list[Shape]]) -> None:
        """Plan-time hook, called once with the active shapes of every type (before they are clipped to tiles): derive
        params that need whole, unclipped elements (e.g. which ends of a viaduct touch the ground). Mutate `shape.params`."""

    def generate(self, shapes_by_asset: dict[str, list[Shape]], seed) -> list[Shape]:
        """Optionally invent extra shapes from the other layers (e.g. trees in parks). Called by
        `fetch`; the shapes are written to osm.usda as `gen_<asset>_<hash>` prims (deterministic),
        so they can be deselected like any OSM element. Give each one a stable `id`."""
        return []

    # ---- randomization / geometry ----------------------------------------------
    def randomize(self, osm_params: dict, rng: random.Random) -> dict:
        """Full parameter set: OSM / override values win, the rest is randomized."""
        out = {}
        for p in self.params:
            if p.name in osm_params:
                out[p.name] = p.parse(osm_params[p.name])
            else:
                out[p.name] = p.random(rng)
        return out

    def default_variant(self, osm_params: dict, rng: random.Random) -> int:
        """Variant index drawn by `plan` when no `city:variant` forces one (override to follow OSM tags)."""
        return rng.randrange(self.variant_count)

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
            if p.known_from_osm:
                extra.append("from-osm")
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
