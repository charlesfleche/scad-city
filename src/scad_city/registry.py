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
    ("shore", "Stream"),
    ("shoreline_props", "Pier"),
    ("railway", "Railway"),
    ("road", "Road"),
    ("airport", "AirStrip"),
    ("silo", "Silo"),
    ("stadium", "Stadium"),
    ("stadium", "OlympicTower"),
    # land-use buildings that must win over the generic building types
    ("farmland", "Greenhouse"),
    ("airport", "AirBuilding"),
    ("port", "BulkTank"),
    ("building_tower", "BuildingTower"),
    ("building_large", "BuildingLarge"),
    ("building_civic", "CivicBuilding"),
    ("building_industrial", "IndustrialBuilding"),
    ("building_commercial", "CommercialBuilding"),
    ("building_residential", "ResidentialBuilding"),
    ("tree", "Tree"),
    ("forest", "ForestClump"),
    ("golf", "GolfProp"),
    ("farmland", "CropRow"),
    ("farmland", "OrchardTree"),
    ("farmland", "HayBale"),
    ("airport", "AirProp"),
    ("shoreline_props", "BeachProp"),
    ("shoreline_props", "ReedClump"),
    ("airport", "ParkedPlane"),
    ("port", "ContainerStack"),
    ("port", "GantryCrane"),
    ("port", "RailWagon"),
    ("cemetery", "Gravestone"),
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
    # new prop types (more specific tag tables first; all before the generic ground)
    ("powergrid", "HvLine"),
    ("utilities", "PowerLine"),
    ("utilities", "ServiceDrop"),
    ("powergrid", "PowerTower"),
    ("powergrid", "Substation"),
    ("traffic", "TrafficSignal"),
    ("traffic", "SpeedBump"),
    ("traffic", "Choker"),
    ("barriers", "Barrier"),
    ("barriers", "BarrierPost"),
    ("barriers", "Steps"),
    ("rail_props", "LevelCrossing"),
    ("rail_props", "BufferStop"),
    ("rail_props", "RailSignal"),
    ("shops", "LoadingDock"),
    ("shops", "ShopSign"),
    ("shops", "TerraceSet"),
    ("leisure", "PicnicTable"),
    ("leisure", "Lounger"),
    ("leisure", "Bleachers"),
    ("leisure", "PlaygroundEquipment"),
    ("leisure", "DogPark"),
    ("leisure", "SwimmingPool"),
    ("amenities", "DrinkingFountain"),
    ("amenities", "Fountain"),
    ("amenities", "ChargingStation"),
    ("amenities", "RecyclingStation"),
    ("amenities", "Telephone"),
    ("amenities", "BikeRepairStation"),
    ("amenities", "Flagpole"),
    ("amenities", "RadioMast"),
    ("amenities", "StorageTank"),
    ("amenities", "Artwork"),
    ("amenities", "InfoPanel"),
    ("ground", "Ground"),
    # invented objects (not in OSM); they come last so they see every other type's generated shapes
    ("vehicles", "Truck"),
    ("vehicles", "Car"),
    ("creatures", "Person"),
    ("creatures", "Squirrel"),
    ("creatures", "Cat"),
    ("boats", "Boat"),
    ("boats", "Duck"),
    ("shoreline_props", "Pontoon"),
    ("shoreline_props", "MooredBoat"),
    # Montreal critters, placed by neighbourhood (data/montreal_zones.json)
    ("cyclists", "BikeRider"),
    ("trucks", "CityTruck"),
    ("trucks", "Caleche"),
    ("people_montreal", "Busker"),
    ("people_montreal", "Hasidic"),
    ("people_montreal", "FrenchPlateau"),
    ("people_montreal", "Bohemian"),
    ("people_montreal", "Tourist"),
    # gardens (derived from residential land, see assets/garden.py)
    ("garden", "GardenGround"),
    ("garden", "Bush"),
    ("garden", "GrassTuft"),
    ("garden", "FlowerPatch"),
    ("garden", "YardTree"),
    ("garden", "GardenShed"),
    ("garden", "Clothesline"),
    ("garden", "PatioSet"),
    ("garden", "GardenArbor"),
    # hand-placed Montreal landmarks (assets/landmarks.py): never matched from OSM, placed by scenes/placements.usda
    ("landmarks", "FiveRoses"),
    ("landmarks", "MontRoyalCross"),
    ("landmarks", "CartierMonument"),
    ("landmarks", "ArchambaultSign"),
    ("landmarks", "RainbowBalls"),
    ("landmarks", "RainbowMasts"),
    ("landmarks", "PeckBuilding"),
    ("landmarks", "BeaverLakePavilion"),
    ("landmarks", "GardenGnome"),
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
    if t.kind == "aggregate":  # the terrain code only matters to the aggregates
        common += ["ground_ctx.py", "terrain.py", "assets/bridge.py", "assets/motorway.py", "assets/road.py"]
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
    out = [here / n for n in ("cli.py", "usdio.py", "assetgen.py", "proxy.py", "tiles.py", "grid.py", "ground_ctx.py", "terrain.py")]
    return [str(f.relative_to(cwd)) if f.is_relative_to(cwd) else str(f) for f in out]
