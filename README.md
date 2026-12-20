# scad-city

Procedural 3D city blocks from OpenStreetMap, assembled as an OpenUSD scene
(toy-diorama look, vertex colors only, Z-up, meters). See `docs/DESIGN.md`.

```
scad-city fetch   -> build/osm/<area>.json        (Overpass cache, not committed)
scad-city svg     -> scenes/<area>/scene.svg      (committed, human-editable source of truth)
uvx ninja         -> build/scene/scene.usda       (+ contact sheets and renders)
```

No 3D asset is committed: everything under `build/` is generated.

## Quick start

Requirements: [`uv`](https://docs.astral.sh/uv/). To render PNGs you also need a USD build
with `usdrecord`: set `usd_root = "/path/to/OpenUSD"` in `.scad-city.local.toml` (git-ignored)
or `SCAD_CITY_USD_ROOT`. Without it, rendering is skipped with a warning.

```sh
# 1. Fetch OSM data (Overpass) for a bounding box: south,west,north,east
uv run scad-city fetch --area psc --bbox 45.4812,-73.5695,45.4888,-73.5555

# 2. Build the SVG. --cull draws the cull layer (area to build); re-running `svg`
#    without --cull keeps the existing cull layer (and the origin) of the SVG.
uv run scad-city svg --area psc \
  --cull "45.4826,-73.5668 45.4870,-73.5668 45.4878,-73.5600 45.4860,-73.5578 45.4826,-73.5590"

# 3. Build everything (uv sync, plan, assets, layers, scene, contact sheets, renders)
uvx ninja
```

Outputs: `build/scene/scene.usda` (open it in usdview), `build/renders/scene.png`,
`build/renders/scene_top.png`, `build/sheets/<type>.{usda,png}`, `build/stats.txt`.
Edit `scenes/psc/scene.svg` in Inkscape (move/delete shapes, change `city:p-*` attributes,
resize the red `cull` layer shape) and run `uvx ninja` again: only what changed is rebuilt.

Another area: fetch + `svg` with a new `--area name`, then point `svg =` at the top of
`build.ninja` to `scenes/<name>/scene.svg`.

### The whole Pointe-Saint-Charles (the part between the canal and the railway)

```sh
uv run scad-city fetch --area psc_full --bbox 45.4700,-73.5800,45.4900,-73.5450
uv run scad-city svg --area psc_full
# then set `svg = scenes/psc_full/scene.svg` at the top of build.ninja and run:
uvx ninja
```

Draw (or pass with `--cull`) a cull shape if you want to restrict the build.

## Commands

| command | purpose |
|---|---|
| `assets list` / `assets describe <type>` | registered asset types, their params, layer, kind, OSM queries |
| `fetch`, `svg` | OSM -> SVG |
| `plan <svg>` | cull, randomize, write `build/params/**.json` and `build/scene.ninja` |
| `asset` / `library` / `layer` / `scene` | generation steps run by ninja |
| `generate <type> -p k=v --seed N -o x.usda` | one standalone sample asset |
| `sheet <type> -n 12 --seed 0 [-p k=v] [--png out.png]` | contact sheet of random samples |
| `sheet --update build/sheets/tree.usda -p height=11` | regenerate a sheet from its stored metadata |
| `regen <file.usda>` | re-run the command stored in the file's layer metadata |
| `render <stage> -o out.png [--camera /World/cameras/top]` | render with `usdrecord` |
| `stats <stage>` | triangles per scene layer |

Generation parameters are stored as layer metadata (`customLayerData["scad_city"]`) and prim
metadata (`customData["scad_city"]`), so a stage can be regenerated from itself.

## USD structure

- `build/assets/<type>/<key>.usda`: interface layer with a `variant` variant set; each
  variant payloads `<key>.vN.usdc`. Footprint types (buildings): one asset per footprint,
  variants = alternative styles on the same footprint. Instanced types (tree, lamp, bench):
  one shared library, scene prims reference it (`instanceable`) with a variant selection.
  Aggregate types (ground, water, road, railway): one mesh for the whole layer.
- `build/scene/layers/<layer>.usda`: `/World/<layer>/...`, `build/scene/scene.usda` sublayers
  them and adds cameras (`/World/cameras/iso`, `/World/cameras/top`) and lights.
- Switch a variant live: in usdview, select a tree prim and change its `variant` set.

## Adding an asset type

1. Create `src/scad_city/assets/my_type.py` with a subclass of `AssetType`
   (`scad_city.assets.base`): `name`, `layer`, `kind` (`footprint`/`instanced`/`aggregate`),
   `params` (list of `Param`), `overpass()` (OSM statements), `match(tags)`, `svg_params(tags)`
   (params the SVG knows), `build(params, variant, rng)` returning `Part`s (build123d shape +
   color). Use the helpers in `scad_city.mesh` (`box`, `cylinder`, `extrude_polygon`, ...).
2. Register it: add it to `BUILTIN` in `registry.py` (order = OSM matching priority), or from
   another package declare an entry point:
   ```toml
   [project.entry-points."scad_city.assets"]
   my_type = "my_pkg.my_type:MyType"
   ```
3. `scad-city assets describe my_type`, then iterate on it with
   `scad-city sheet my_type -n 12 --png /tmp/my_type.png` (or `python -m scad_city.assets.my_type`
   with the `if __name__ == "__main__": script_main(...)` footer used by the built-ins).
4. Re-run `scad-city fetch` + `svg` so the SVG gets the new shapes, then `uvx ninja`.
   The ninja build creates its contact sheet automatically.
