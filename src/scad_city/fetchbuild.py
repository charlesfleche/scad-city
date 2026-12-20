"""OSM data -> `scenes/<area>/osm.usda` (the `scad-city import` command)."""

from __future__ import annotations

from pathlib import Path

from pxr import Sdf

from . import guide, registry, usdio
from .geo import Projection
from .osm import OsmData


MAX_USDA_BYTES = 20_000_000  # bigger OSM layers are stored as binary osm.usdc
MIN_CRATE_BYTES = MAX_USDA_BYTES // 5  # a usdc above this is certainly > 20 MB as usda (usda is ~7x bigger): skip the export


def existing_osm_layer(folder: Path) -> Path | None:
    """scenes/<area>/osm.usda or osm.usdc, whichever exists."""
    for ext in ("usda", "usdc"):
        if (folder / f"osm.{ext}").exists():
            return folder / f"osm.{ext}"
    return None


def previous_meta(folder: Path) -> dict:
    """Metadata of an existing OSM layer (keeps the origin/seed stable across re-fetches, because
    the selection layer's boundary is stored in local meters)."""
    old = existing_osm_layer(folder)
    layer = Sdf.Layer.FindOrOpen(str(old)) if old else None
    return usdio._from_usd(layer.customLayerData.get(usdio.META_KEY, {})) if layer else {}


def collect_shapes(osm: OsmData, proj: Projection, seed: int) -> dict[str, list]:
    """Every element matched by an asset type (first match wins), then the invented ones
    (`AssetType.generate`: scattered trees, lamps along roads...)."""
    types = registry.all_types()
    by_asset: dict[str, list] = {n: [] for n in types}
    for el in osm.tagged_elements():
        tags = el["tags"]
        for t in types.values():
            if t.match(tags):
                shapes = t.to_guide(el, osm, proj)
                for s in shapes:
                    s.tags = dict(tags)
                by_asset[t.name].extend(shapes)
                break
    for t in types.values():
        by_asset[t.name].extend(t.generate(by_asset, seed))
    return by_asset


def build_osm_layer(osm_data: dict, folder: str | Path, area: str, seed: int | None = None,
                    command: list[str] | None = None, fmt: str = "auto") -> tuple[Path, dict[str, int]]:
    """Write `<folder>/osm.usda` (or osm.usdc: `fmt` usdc, or auto = usdc above 20 MB) and point
    the selection layer at it. Returns (file, prim count per asset type)."""
    folder = Path(folder)
    out = folder / "osm.usda"
    osm = OsmData(osm_data)
    if osm.bbox is None:
        raise ValueError("OSM json has no bbox (re-run `scad-city import`)")
    south, west, north, east = osm.bbox
    old = previous_meta(folder)
    lat0, lon0 = old.get("origin") or ((south + north) / 2, (west + east) / 2)
    seed = int(old.get("seed", 0)) if seed is None else seed
    proj = Projection(lat0, lon0)
    shapes = collect_shapes(osm, proj, seed)
    meta = {"area": area, "origin": [lat0, lon0], "bbox": list(osm.bbox), "seed": seed,
            "command": command or [], "units": "meters, Z-up, x=east y=north around origin"}
    stale = existing_osm_layer(folder)
    # Author straight into binary osm.usdc (fast to save), then export usda only when it is wanted:
    # text-saving a 100+ MB layer just to measure it and convert it was a large share of the import.
    crate = out.with_suffix(".usdc")
    counts = guide.write_osm_layer(crate, shapes, meta)
    out = crate
    if fmt == "usda" or (fmt == "auto" and crate.stat().st_size <= MIN_CRATE_BYTES):
        text = crate.with_suffix(".usda")
        layer = Sdf.Layer.FindOrOpen(str(crate))
        layer.Export(str(text))
        del layer
        if fmt == "usda" or text.stat().st_size <= MAX_USDA_BYTES:
            crate.unlink()
            out = text
        else:
            text.unlink()
    for other in (folder / "osm.usda", folder / "osm.usdc"):
        if other != out and other.exists():
            other.unlink()
    del stale
    point_selection_at(folder, out)
    return out, counts


def point_selection_at(folder: Path, osm_file: Path):
    """Fix the `./osm.usd[ac]` sublayer entry of an existing selection layer (the format may change)."""
    sel = folder / "scene.usda"
    if not sel.exists():
        return
    layer = Sdf.Layer.FindOrOpen(str(sel))
    paths = list(layer.subLayerPaths)
    new = [f"./{osm_file.name}" if p in ("./osm.usda", "./osm.usdc") else p for p in paths]
    if new != paths:
        layer.subLayerPaths[:] = new
        layer.Save()
