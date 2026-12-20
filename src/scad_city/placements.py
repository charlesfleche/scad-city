"""The manual-placement layer: `scenes/placements.usda`, hand-editable, shared by every area.

It is the strongest layer of the composed stage (`guide.read_scene` puts it in the session layer, `usdio.write_scene`
makes it the first sublayer of the final scene). It holds

  * hand-placed objects, one prim per object, under the tile that contains it:
        /World/tiles/<tile>/landmarks/<name>   city:asset, city:variant, city:angle (heading, deg), city:scale,
                                               xformOp:translate (tile-local meters; z = 0 means "on the terrain"),
                                               optional city:z (absolute height) and customData scad_city:lat/lon
  * `over`s on OSM prims (deactivate a building a landmark replaces, or change its `city:asset`, its height...).

Areas that do not contain a tile simply ignore the placements in it. Edit the file in a text editor, or let
`scad-city place` write the prims."""

from __future__ import annotations

import math
from pathlib import Path

from pxr import Gf, Sdf, Usd

from . import grid, registry, tiles, usdio

DEFAULT_PATH = Path("scenes/placements.usda")
LAYER = "landmarks"


def path_for(scene_file: str | Path) -> Path:
    """The placement layer of an area: `scenes/placements.usda`, next to the area folders."""
    return Path(scene_file).resolve().parent.parent / "placements.usda"


def open_layer(path: str | Path = DEFAULT_PATH, create: bool = True) -> Sdf.Layer | None:
    path = Path(path)
    if path.exists():
        return Sdf.Layer.FindOrOpen(str(path))
    if not create:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    lay = Sdf.Layer.CreateNew(str(path))
    lay.defaultPrim = "World"
    lay.pseudoRoot.SetInfo("upAxis", "Z")
    lay.pseudoRoot.SetInfo("metersPerUnit", 1.0)
    lay.documentation = ("Manual placement layer (shared by every area): hand-placed landmarks and overs on the OSM "
                         "prims they replace. Strongest layer of the scene; edit by hand or with `scad-city place`.")
    return lay


def session_layer_for(scene_file: str | Path) -> Sdf.Layer | None:
    """An anonymous session layer sublayering the placement layer (None when the file does not exist): opened with the
    selection layer as `Usd.Stage.Open(root, session)`, the placements win over the selection and the OSM layers."""
    p = path_for(scene_file)
    if not p.exists():
        return None
    sess = Sdf.Layer.CreateAnonymous("placements-session")
    sess.subLayerPaths.append(str(p))
    return sess


def ground_height(x: float, y: float, terrain_file: str | Path | None = None) -> float | None:
    """Terrain height at island point (x, y), None when there is no DEM."""
    from . import terrain

    f = Path(terrain_file) if terrain_file else terrain.DEFAULT_PATH
    if not f.exists():
        return None
    return float(terrain.Terrain.load(f).height(x, y))


def place(asset: str, name: str, lat: float, lon: float, heading: float = 0.0, scale: float = 1.0,
          variant: str | None = None, z: float | None = None, path: str | Path = DEFAULT_PATH,
          layer_name: str = LAYER) -> str:
    """Write (or replace) the prim `/World/tiles/<tile>/landmarks/<name>` in the placement layer. `asset` is a registered
    asset type (`scad-city assets list`); the planner puts the object on the terrain unless `z` is given (absolute).
    Returns the prim path."""
    t = registry.get(asset)
    x, y = grid.projection().to_local(lat, lon)
    tile = grid.tile_name_of(x, y)
    ox, oy = grid.origin_of_name(tile)
    lay = open_layer(path)
    # drop the prim of the same name in another tile (the object moved)
    for p in list(lay.GetPrimAtPath("/World/tiles").nameChildren if lay.GetPrimAtPath("/World/tiles") else []):
        old = lay.GetPrimAtPath(f"{p.path}/{layer_name}/{name}")
        if old and p.name != tile:
            parent = lay.GetPrimAtPath(f"{p.path}/{layer_name}")
            del parent.nameChildren[name]
    tiles.define_tile(lay, tile)
    tiles.define_layer_prim(lay, tile, layer_name)
    prim_path = f"{grid.tile_prim_path(tile)}/{layer_name}/{name}"
    if lay.GetPrimAtPath(prim_path):
        del lay.GetPrimAtPath(f"{grid.tile_prim_path(tile)}/{layer_name}").nameChildren[name]
    spec = usdio.sdf_prim(lay, prim_path, "Xform")
    spec.kind = "component"
    A = Sdf.ValueTypeNames
    usdio.sdf_attr(spec, "city:asset", A.Token, t.name, custom=True)
    if variant:
        usdio.sdf_attr(spec, "city:variant", A.String, variant, custom=True)
    if heading:
        usdio.sdf_attr(spec, "city:angle", A.Double, float(heading), custom=True)
    if abs(scale - 1.0) > 1e-9:
        usdio.sdf_attr(spec, "city:scale", A.Double, float(scale), custom=True)
    if z is not None:
        usdio.sdf_attr(spec, "city:z", A.Double, float(z), custom=True)
    usdio.sdf_attr(spec, "xformOp:translate", A.Double3, Gf.Vec3d(round(x - ox, 3), round(y - oy, 3), 0.0))
    usdio.sdf_attr(spec, "xformOpOrder", A.TokenArray, ["xformOp:translate"], uniform=True)
    spec.customData = {"scad_city": {"lat": float(lat), "lon": float(lon)}}
    guide = usdio.sdf_prim(lay, f"{prim_path}/guide", "Sphere")  # a hidden marker, like the OSM point guides
    usdio.sdf_attr(guide, "radius", A.Double, 2.0)
    usdio.sdf_attr(guide, "purpose", A.Token, "guide", uniform=True)
    lay.Save()
    return prim_path


def deactivate(prim_path: str, path: str | Path = DEFAULT_PATH, active: bool = False) -> None:
    """`over` an OSM prim with `active = false` (a building replaced by a hand-made landmark)."""
    lay = open_layer(path)
    spec = Sdf.CreatePrimInLayer(lay, prim_path)  # ancestors are `over`s
    spec.active = active
    lay.Save()


def list_placements(path: str | Path = DEFAULT_PATH) -> list[dict]:
    """[{prim, asset, variant, angle, scale, lat, lon}] of the hand-placed objects."""
    lay = open_layer(path, create=False)
    out: list[dict] = []
    if lay is None:
        return out
    stage = Usd.Stage.Open(lay)
    for prim in stage.Traverse():
        a = prim.GetAttribute("city:asset")
        if a and a.Get():
            md = prim.GetCustomDataByKey("scad_city") or {}
            out.append({"prim": str(prim.GetPath()), "asset": a.Get(),
                        "variant": (prim.GetAttribute("city:variant").Get() if prim.GetAttribute("city:variant") else None),
                        "angle": (prim.GetAttribute("city:angle").Get() or 0.0) if prim.GetAttribute("city:angle") else 0.0,
                        "scale": (prim.GetAttribute("city:scale").Get() or 1.0) if prim.GetAttribute("city:scale") else 1.0,
                        "lat": md.get("lat"), "lon": md.get("lon")})
    return out


def find_osm_prim(area: str, name: str) -> str:
    """Path of the OSM prim `way_123` (or `way/123`) in the area's composed OSM layer."""
    name = name.replace("/", "_").replace("relation_", "rel_")
    stage = Usd.Stage.Open(f"scenes/{area}/osm.usda")
    for prim in stage.Traverse():
        if prim.GetName() == name and prim.GetAttribute("city:asset"):
            return str(prim.GetPath())
    raise KeyError(f"no OSM prim {name!r} in scenes/{area}/osm.usda")


def override(prim_path: str, asset: str | None = None, active: bool | None = None, params: dict | None = None,
             path: str | Path = DEFAULT_PATH) -> None:
    """`over` an OSM prim in the placement layer: swap its asset type (a hero building), deactivate it or override
    `city:<param>`s. Nothing is deleted: remove the over to get the OSM building back."""
    lay = open_layer(path)
    spec = Sdf.CreatePrimInLayer(lay, prim_path)
    A = Sdf.ValueTypeNames
    if active is not None:
        spec.active = active
    if asset:
        registry.get(asset)
        usdio.sdf_attr(spec, "city:asset", A.Token, asset, custom=True)
    for k, v in (params or {}).items():
        t = {bool: A.Bool, int: A.Int, float: A.Double}.get(type(v), A.String)
        usdio.sdf_attr(spec, f"city:{k}", t, v, custom=True)
    lay.Save()


def place_along(asset: str, name: str, area: str | None, street: str, start: tuple[float, float], end: tuple[float, float],
                spacing: float, variants: list[str] | None = None, path: str | Path = DEFAULT_PATH,
                cache: str = "build/osm/montreal") -> list[str]:
    """Place `asset` every `spacing` m along the OSM street(s) named `street` between two lat/lon points, heading along the
    street, variants cycling through `variants` in the order given (west to east, say). Reads the island tile JSONs."""
    import glob
    import json

    from shapely.geometry import LineString, Point
    from shapely.ops import linemerge

    proj = grid.projection()
    a, b = proj.to_local(*start), proj.to_local(*end)
    lines = []
    for f in glob.glob(f"{cache}/t_*.json"):
        els = json.load(open(f))["elements"]
        nodes = {e["id"]: e for e in els if e["type"] == "node" and "lat" in e}
        for e in els:
            if e["type"] == "way" and e.get("tags", {}).get("name") == street and "highway" in e.get("tags", {}):
                pts = [proj.to_local(nodes[n]["lat"], nodes[n]["lon"]) for n in e["nodes"] if n in nodes]
                if len(pts) > 1:
                    lines.append(LineString(pts))
    if not lines:
        raise KeyError(f"no street named {street!r} in {cache}")
    merged = linemerge(lines)
    segs = list(getattr(merged, "geoms", [merged]))
    best = min(segs, key=lambda g: g.distance(Point(*a)) + g.distance(Point(*b)))
    s0, s1 = sorted((best.project(Point(*a)), best.project(Point(*b))))
    flip = best.project(Point(*a)) > best.project(Point(*b))
    names = []
    n = max(1, int((s1 - s0) // spacing))
    for i in range(n):
        s = s0 + (i + 0.5) * (s1 - s0) / n
        p, q = best.interpolate(s), best.interpolate(min(best.length, s + 2.0))
        d = (q.x - p.x, q.y - p.y)
        heading = math.degrees(math.atan2(d[1], d[0])) - 90.0  # the +Y of the asset runs along the street
        k = i if not flip else n - 1 - i
        lat, lon = proj.to_latlon(p.x, p.y)
        variant = variants[k * len(variants) // n] if variants else None
        place(asset, f"{name}_{i:02d}", lat, lon, heading=round(heading % 360, 1), variant=variant, path=path)
        names.append(f"{name}_{i:02d}")
    return names
