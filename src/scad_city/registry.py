"""Asset type registry: built-ins plus the `scad_city.assets` entry-point group.

Order matters for OSM matching: the first type whose `match()` accepts an element wins.
"""

from __future__ import annotations

import importlib
from importlib.metadata import entry_points

from .assets.base import AssetType

# (module, class) in matching order
BUILTIN = [
    ("water", "Water"),
    ("railway", "Railway"),
    ("road", "Road"),
    ("silo", "Silo"),
    ("building_civic", "CivicBuilding"),
    ("building_industrial", "IndustrialBuilding"),
    ("building_commercial", "CommercialBuilding"),
    ("building_residential", "ResidentialBuilding"),
    ("tree", "Tree"),
    ("street_lamp", "StreetLamp"),
    ("bench", "Bench"),
    ("furniture", "PostBox"),
    ("furniture", "Atm"),
    ("furniture", "FireHydrant"),
    ("furniture", "WasteBin"),
    ("furniture", "BikeRack"),
    ("furniture", "BixiStation"),
    ("furniture", "BusStop"),
    ("furniture", "StopSign"),
    ("utilities", "UtilityPole"),
    ("utilities", "PowerLine"),
    ("ground", "Ground"),
]

_cache: dict[str, AssetType] | None = None


def all_types() -> dict[str, AssetType]:
    """name -> AssetType instance, in matching order."""
    global _cache
    if _cache is None:
        _cache = {}
        for mod, cls in BUILTIN:
            t = getattr(importlib.import_module(f"scad_city.assets.{mod}"), cls)()
            _cache[t.name] = t
        for ep in entry_points(group="scad_city.assets"):
            obj = ep.load()
            t = obj() if isinstance(obj, type) else obj
            _cache[t.name] = t
    return _cache


def get(name: str) -> AssetType:
    try:
        return all_types()[name]
    except KeyError:
        raise KeyError(f"unknown asset type {name!r}; known: {', '.join(all_types())}") from None


def layers() -> list[str]:
    """Scene layer names in drawing order (ground first)."""
    out = []
    for t in sorted(all_types().values(), key=lambda t: 0 if t.name == "ground" else 1):
        if t.layer not in out:
            out.append(t.layer)
    return out


def source_files(t: AssetType) -> list[str]:
    """Python files an asset's output depends on (for ninja implicit deps)."""
    import inspect
    from pathlib import Path

    common = ["assets/base.py", "assets/building.py", "mesh.py", "usdio.py", "palette.py", "util.py", "sheet.py", "assetgen.py"]
    here = Path(__file__).parent
    files = [str(here / c) for c in common]
    f = inspect.getsourcefile(type(t))
    if f:
        files.append(f)
    cwd = Path.cwd()
    return [str(Path(f).relative_to(cwd)) if Path(f).is_relative_to(cwd) else f for f in files]


def core_files() -> list[str]:
    """Python files that affect scene/layer files (ninja implicit deps)."""
    from pathlib import Path

    here, cwd = Path(__file__).parent, Path.cwd()
    out = [here / n for n in ("cli.py", "usdio.py", "assetgen.py")]
    return [str(f.relative_to(cwd)) if f.is_relative_to(cwd) else str(f) for f in out]
