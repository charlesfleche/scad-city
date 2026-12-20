"""Build USD asset files from a param spec (what `scad-city asset/library/generate` run)."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from . import registry, usdio
from .assets.base import AssetType
from .mesh import Mesh, tessellate
from .util import make_rng


def argv() -> list[str]:
    return list(sys.argv[1:])


def build_mesh(t: AssetType, spec: dict, variant: int) -> Mesh:
    """Geometry of one variant described by `spec` (see plan.py for the format)."""
    rng = make_rng(spec["seed"], t.name, spec["key"], variant)
    vps = spec.get("variant_params")
    params = vps[variant] if vps else spec.get("params", {})
    if t.kind == "aggregate":
        parts = t.build_aggregate(spec["shapes"], params, variant, rng, spec["extent"],
                                  spec.get("water", []))
    else:
        parts = t.build(params, variant, rng)
    return tessellate(parts, t.tolerance, t.angular)


def build_asset(spec: dict, out: str | Path, command: list[str]):
    """Write `<out>.usda` + one `.vN.usdc` per variant."""
    t = registry.get(spec["type"])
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
