"""Build USD asset files from a param spec (what `scad-city asset/library/generate` run)."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from . import ground_ctx, registry, usdio
from .assets.base import AssetType, Part
from .mesh import Mesh, tessellate
from .util import make_rng


def argv() -> list[str]:
    return list(sys.argv[1:])


def build_mesh(t: AssetType, spec: dict, variant: int) -> Mesh:
    """Geometry of one variant described by `spec` (see plan.py for the format)."""
    rng = make_rng(spec["seed"], t.name, spec["key"], variant)
    vps = spec.get("variant_params")
    params = vps[variant] if vps else spec.get("params", {})
    ground = None
    ground_ctx.clear()
    if spec.get("terrain"):  # aggregates of a scene on the terrain: tile-local geometry, world heights
        from .terrain import Terrain
        raw = Terrain.load(spec["raw_terrain"]) if spec.get("raw_terrain") else None
        ground_ctx.set_terrain(Terrain.load(spec["terrain"]), *spec["tile_origin"], raw=raw)
        ground = ground_ctx.height
    if t.kind == "aggregate":
        parts = t.build_aggregate(spec["shapes"], params, variant, rng, spec["extent"],
                                  spec.get("water", []))
        if ground is not None and t.drape:
            parts = ground_ctx.drape_parts(parts, t.tolerance, t.angular, lift=t.drape_lift)
    else:
        parts = t.build(params, variant, rng)
        if spec.get("plinth", 0) > 0.05 and params.get("footprint"):  # building on a slope: foundation down to the lowest corner
            parts += plinth_parts(params["footprint"], float(spec["plinth"]))
    mesh = tessellate(parts, t.tolerance, t.angular, ground=ground)
    ground_ctx.clear()
    return mesh


PLINTH_COLOR = (0.54, 0.52, 0.47)


def plinth_parts(footprint, depth: float) -> list[Part]:
    """Foundation walls (no top, no bottom) of a footprint from `-depth` up to the floor."""
    from shapely.geometry import Polygon
    from .trim import extrude_geom_nb

    poly = Polygon(footprint[0], footprint[1:])
    if not poly.is_valid:
        poly = poly.buffer(0)
    return [Part(s, PLINTH_COLOR) for s in extrude_geom_nb(poly, -depth, 0.0, top=False)]


def build_asset(spec: dict, out: str | Path, command: list[str]):
    """Write `<out>.usda` + one `.vN.usdc` per variant."""
    t = registry.get(spec["type"])
    if hasattr(t, "write_library"):  # third-party file formats: the type writes its own library (no tessellation)
        t.write_library(out, spec, command)
        return []
    meshes = [build_mesh(t, spec, v) for v in range(spec["variants"])]
    brief = {k: v for k, v in spec.get("params", {}).items() if k not in ("footprint",)}
    meta = {"command": command, "type": t.name, "key": spec["key"], "seed": spec["seed"],
            "kind": t.kind, "params": brief}
    vmeta = [{"params": (spec["variant_params"][i] if spec.get("variant_params") else brief),
              "triangles": m.triangle_count} for i, m in enumerate(meshes)]
    usdio.write_asset(out, spec["key"], meshes, meta, vmeta, t.get_variant_names())
    return meshes


def sample_footprints(scale: float) -> list[list[tuple[float, float]]]:
    """A few typical building footprints (centered), used by sheets and `generate`."""
    s = scale
    return [
        [(-5 * s, -8 * s), (5 * s, -8 * s), (5 * s, 8 * s), (-5 * s, 8 * s)],
        [(-6 * s, -7 * s), (6 * s, -7 * s), (6 * s, 1 * s), (1 * s, 1 * s), (1 * s, 7 * s), (-6 * s, 7 * s)],
        [(-9 * s, -5 * s), (9 * s, -5 * s), (9 * s, 5 * s), (-9 * s, 5 * s)],
        [(-4 * s, -5 * s), (4 * s, -5 * s), (6 * s, 0), (4 * s, 5 * s), (-4 * s, 5 * s), (-6 * s, 0)],
    ]


def sample_spec(t: AssetType, seed: int, overrides: dict | None = None, index: int = 0) -> dict:
    """A spec for a standalone sample of `t` (random params, sample footprint/shapes)."""
    rng = make_rng(seed, t.name, "sample", index)
    spec = {"type": t.name, "key": t.name, "kind": t.kind, "seed": seed, "variants": t.variant_count}
    if t.kind == "aggregate":
        spec["shapes"], extent_ring, spec["water"] = t.sample(rng)
        spec["extent"] = [extent_ring]
        spec["params"] = t.randomize(overrides or {}, rng)
    elif t.kind == "footprint":
        fp = sample_footprints(t.sample_scale)[index % 4]
        spec["params"] = t.randomize(overrides or {}, rng)
        spec["params"]["footprint"] = [fp]
    else:
        spec["variant_params"] = [t.randomize(overrides or {}, make_rng(seed, t.name, "vp", v))
                                  for v in range(t.variant_count)]
    return spec


def load_spec(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())
