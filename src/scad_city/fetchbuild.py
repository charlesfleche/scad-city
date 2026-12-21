"""OSM data -> `scenes/<area>/osm.usda` + `osm/<tile>.usdc` (the `scad-city import` command).

Input is either one Overpass JSON (`build/osm/<area>.json`, psc and psc-full) or a folder of per-tile
Overpass-format files (`build/osm/<area>/<tile>.json`, the island: see `pbf.py`). Both end the same way:
every element belongs to the tile holding its centroid, and each tile gets its own OSM layer.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from pxr import Sdf

from . import grid, guide, registry, usdio
from .geo import Projection
from .osm import OsmData


def existing_osm_layer(folder: Path) -> Path | None:
    """scenes/<area>/osm.usda (the root that sublayers the tile layers), if it exists."""
    f = Path(folder) / "osm.usda"
    return f if f.exists() else None


def previous_meta(folder: Path) -> dict:
    """Metadata of an existing OSM layer (keeps the seed stable across re-imports)."""
    old = existing_osm_layer(folder)
    layer = Sdf.Layer.FindOrOpen(str(old)) if old else None
    return usdio._from_usd(layer.customLayerData.get(usdio.META_KEY, {})) if layer else {}


def tile_files(area: str, root: str | Path = "build/osm") -> list[Path]:
    """The per-tile Overpass files `<root>/<area>/t_e*.json` (empty when the area is a single JSON)."""
    folder = Path(root) / area
    return sorted(folder.glob("t_e*.json")) if folder.is_dir() else []


def collect_shapes(osm: OsmData, proj: Projection, seed: int, detail: bool = True) -> dict[str, list]:
    """Every element matched by an asset type (first match wins), then the invented ones
    (`AssetType.generate`: scattered trees, lamps along roads...). Island meters. `detail` False skips the generated fine
    detail (`AssetType.detail`: back gardens...), which an island only wants in its showcase tiles."""
    types = registry.all_types()
    by_asset: dict[str, list] = {n: [] for n in types}
    for el in osm.tagged_elements():
        tags = el["tags"]
        for t in types.values():
            if t.match(tags):
                shapes = t.to_guide(el, osm, proj)
                for s in shapes:
                    s.tags = dict(tags)
                    by_asset.get(s.asset, by_asset[t.name]).append(s)  # a type may hand a small element back to another type
                break
    for t in types.values():
        if detail or not t.detail:
            by_asset[t.name].extend(t.generate(by_asset, seed))
    return by_asset


def _one_tile(args) -> tuple[str, dict[str, int]]:
    """Worker: one tile JSON -> `<folder>/osm/<tile>.<ext>` (only the elements this tile owns)."""
    src, out, seed, detail = args
    tile = Path(src).stem
    data = json.loads(Path(src).read_text())
    data.setdefault("scad_city", {})["bbox"] = list(grid.tile_bbox_latlon(*grid.parse_tile_name(tile)))
    from .assets import scatter
    scatter.set_clip(grid.tile_bounds(*grid.parse_tile_name(tile)))  # scatter generators only fill this tile
    try:
        shapes = collect_shapes(OsmData(data), grid.projection(), seed, detail)
    finally:
        scatter.set_clip(None)
    owned = {a: [s for s in items if guide.owner_tile(s) == tile] for a, items in shapes.items()}
    owned = {a: v for a, v in owned.items() if v}
    return tile, guide.write_tile_layer(out, tile, owned) if owned else {}  # no layer for a tile that owns nothing


def build_osm_layer(osm_data: dict | None, folder: str | Path, area: str, seed: int | None = None,
                    command: list[str] | None = None, fmt: str = "auto",
                    tile_jsons: list[Path] | None = None) -> tuple[Path, dict[str, int]]:
    """Write `<folder>/osm.usda` + `<folder>/osm/<tile>.usdc` (`fmt` usda: text tile layers) from one Overpass dict
    or, when `tile_jsons` is given, from per-tile files. Returns (osm.usda, prim count per asset type)."""
    import shutil

    folder = Path(folder)
    ext = "usda" if fmt == "usda" else "usdc"
    old = previous_meta(folder)
    seed = int(old.get("seed", 0)) if seed is None else seed
    counts: dict[str, int] = {n: 0 for n in registry.all_types()}
    files: list[Path] = []
    if tile_jsons:
        shutil.rmtree(folder / "osm", ignore_errors=True)
        sc = folder / "showcase.txt"  # an island: fine detail (gardens) only in the showcase tiles
        showcase = {ln.split("#")[0].strip() for ln in sc.read_text().splitlines()} if sc.exists() else None
        jobs = [(str(f), str(folder / "osm" / f"{f.stem}.{ext}"), seed, showcase is None or f.stem in showcase) for f in tile_jsons]
        if len(jobs) > 4:
            with ProcessPoolExecutor(max_workers=os.cpu_count()) as pool:
                results = list(pool.map(_one_tile, jobs, chunksize=4))
        else:
            results = [_one_tile(j) for j in jobs]
        for (_, out, _, _), (_, c) in zip(jobs, results):
            if c:
                files.append(Path(out))
            for n, v in c.items():
                counts[n] += v
        boxes = [grid.tile_bbox_latlon(*grid.parse_tile_name(f.stem)) for f in tile_jsons]
        bbox = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
    else:
        osm = OsmData(osm_data)
        if osm.bbox is None:
            raise ValueError("OSM json has no bbox (re-run `scad-city import`)")
        bbox = list(osm.bbox)
        shapes = collect_shapes(osm, grid.projection(), seed)
        shutil.rmtree(folder / "osm", ignore_errors=True)
        for tile, per_asset in sorted(guide.by_tile(shapes).items()):
            f = folder / "osm" / f"{tile}.{ext}"
            for n, c in guide.write_tile_layer(f, tile, per_asset).items():
                counts[n] += c
            files.append(f)
    meta = {"area": area, "origin": [grid.ORIGIN_LAT, grid.ORIGIN_LON], "bbox": bbox, "seed": seed,
            "tile_size": grid.SIZE, "tiles": len(files), "command": command or [],
            "units": "meters, Z-up, x=east y=north around origin; tile layers are local to their tile corner"}
    out = guide.write_osm_root(folder, files, meta)
    return out, counts
