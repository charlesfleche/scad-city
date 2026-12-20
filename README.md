# scad-city

Procedural 3D city blocks from OpenStreetMap, assembled as an OpenUSD scene
(toy-diorama look, vertex colors only, Z-up, meters). Design notes: `docs/DESIGN.md`.
Writing your own asset types: `docs/ADDING_AN_ASSET_TYPE.md`.

```
scad-city fetch   -> build/osm/<area>.json        (Overpass cache, not committed)
scad-city svg     -> scenes/<area>/scene.svg      (committed, human-editable source of truth)
uvx ninja         -> build/psc/scene/scene.usda       (+ contact sheets and renders)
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

Outputs (test block, in `build/psc/`): `scene/scene.usda` (open it in usdview), `renders/scene.png`,
`renders/scene_top.png`, `sheets/<type>.{usda,png}`, `stats.txt`. The full area is
`uvx ninja -f full.ninja` -> `build/psc-full/`.
Edit `scenes/psc/scene.svg` in Inkscape (move/delete shapes, change `city:p-*` attributes,
resize the red `cull` layer shape) and run `uvx ninja` again: only what changed is rebuilt.

Tests (offline, a few seconds): `uv run pytest`.

### Another area

Every area has its own build dir, `build/<area>/` (`<area>` = the SVG's `city:area`, else its
folder name), so areas never overwrite each other. `fetch` + `svg` with a new `--area name`, then:

```sh
uv run scad-city plan scenes/<name>/scene.svg     # writes build/<name>/scene.ninja + params/**
uvx ninja -f build/<name>/scene.ninja             # assets, layers, scene, sheets, renders
```

or copy `full.ninja` (it only sets `area = <name>`) and run `uvx ninja -f <copy>.ninja`.

### The whole of north Pointe-Saint-Charles (canal to railway)

The cull polygon below follows the south bank of the Lachine Canal (north-west side), the
CN railway (Subdivision Montréal and the line to the apex near the canal, south-east side) and
Autoroute 15 / Rue Wellington end (south-west). It was checked on a rendering of the SVG.
Expect on the order of 3,500 residential buildings, 9,000 trees and 4,500 road segments:
a big build, so run `scad-city stats build/psc-full/scene/scene.usda` afterwards to check the triangle
budget before trying it on a Switch.

```sh
uv run scad-city fetch --area psc-full --bbox 45.4745,-73.5760,45.4925,-73.5440

uv run scad-city svg --area psc-full --cull "45.4774,-73.5755 45.4815,-73.5698 45.4860,-73.5632 45.4886,-73.5582 45.4901,-73.5567 45.4871,-73.5564 45.4844,-73.5567 45.4823,-73.5579 45.4806,-73.5602 45.4790,-73.5629 45.4772,-73.5660 45.4763,-73.5701 45.4759,-73.5755"
# -> scenes/psc-full/scene.svg  (open it in Inkscape to adjust the red cull shape)

uvx ninja -f full.ninja        # plan + build everything into build/psc-full/ (scenes/psc-full/scene.svg is committed)
```

The south-west end is clipped by the bbox; widen the western longitude to extend towards
Rue Saint-Patrick / Côte-Saint-Paul.

## Commands

`scad-city --help` lists them; each one has its own `--help`.

| command | purpose |
|---|---|
| `assets list` | registered asset types, in OSM matching order, with layer and kind |
| `assets describe TYPE` | params, layer, kind, OSM queries of an asset type |
| `fetch --bbox S,W,N,E [--area NAME] [-o FILE] [--force]` | download OSM data (Overpass) for all registered types into a cache file (default `build/osm/<area>.json`) |
| `svg [--osm FILE] [--area NAME] [-o FILE] [--cull "lat,lon ..."] [--seed N]` | build the editable scene SVG (default `scenes/<area>/scene.svg`); keeps the existing cull layer and origin |
| `plan SVG [-o build/<area>/scene.ninja] [--depfile F]` | cull, randomize params, write `build/<area>/params/**.json` and the inner ninja file |
| `asset SPEC.json... (-o X.usda \| --outdir DIR)` | build assets (all variants) from param specs; run by ninja |
| `library SPEC.json -o X.usda` | same as `asset`, for shared instanced libraries (trees, lamps, ...) |
| `layer MANIFEST.json -o X.usda` | write a scene layer (`/World/<layer>/...` referencing assets) |
| `scene SCENE.json LAYER... -o X.usda` | scene root: sublayers, cameras, lights |
| `generate TYPE [-p k=v]... [--seed N] -o X.usda` | one standalone sample asset |
| `sheet [TYPE] [-n 12] [--seed N] [-p k=v]... [-o X.usda] [--png X.png] [--update X.usda]` | contact sheet of randomized samples; `--update` regenerates a sheet from the parameters stored in it |
| `render STAGE -o X.png [--camera /World/cameras/iso] [-w 1280]` | render with `usdrecord` (Storm) |
| `regen FILE` | re-run the command stored in the file's layer metadata |
| `stats STAGE` | triangle count per scene layer |

Typical development loop for an asset type:

```sh
uv run scad-city sheet tree -n 12 --seed 1 --png build/sheets/tree.png   # look at it
uv run scad-city sheet --update build/sheets/tree.usda -p height=11       # tweak, same sheet
uv run scad-city sheet tree --seed 2 -o build/sheets/tree.usda            # new random draw
```

## USD structure

```
build/<area>/assets/<type>/<key>.usda        interface layer: /<key> (kind = component) with a `variant`
                                      variant set (v0, v1, ...); each variant payloads <key>.vN.usdc
build/<area>/assets/<type>/<key>.vN.usdc     geometry of variant N: /geo/mesh (vertex colors, no materials)
build/<area>/scene/layers/<layer>.usda       /World/<layer>/<prim> references to the assets above
build/<area>/scene/scene.usda                sublayers all layers; /World/cameras/{iso,top}, lights, backdrop
build/<area>/sheets/<type>.usda              contact sheet: /World/items/<label>, labels and cameras
```

- **Asset kinds.** *footprint* (buildings): one asset per footprint, variants are alternative
  styles on the same ground shape. *instanced* (tree, street_lamp, bench): one shared library
  per type; every scene prim references it (`instanceable`) and picks a variant.
  *aggregate* (ground, water, road, railway): one mesh for the whole layer.
- **Scene layers**: ground, water, railway, roads, civic, industrial, commercial, residential,
  vegetation, street_furniture. One USD layer each, so they can be muted/replaced independently.
- **Variants.** In usdview, select a tree prim and change its `variant` variant set: the
  geometry switches live. For a building, the variants share the same ground footprint.
- **Metadata** (so a stage can rebuild itself): asset root prims carry
  `customData["scad_city"] = {type, key, params, seed, ...}` (and per-variant params on
  `/<key>/geo`); scene prims carry the OSM id and params; every generated layer carries
  `customLayerData["scad_city"] = {command: [argv...], ...}`.
  `scad-city regen FILE` replays the stored command, `scad-city sheet --update FILE` rebuilds a
  sheet from its stored type / n / seed / overrides.

## Adding an asset type

See `docs/ADDING_AN_ASSET_TYPE.md` (anatomy, SVG params, contact sheet loop, registration as a
built-in or as a separate package through the `scad_city.assets` entry point, triangle budget).
A complete external plugin lives in `examples/scad-city-mailbox/`:

```sh
uv run --with ./examples/scad-city-mailbox scad-city assets list
uv run --with ./examples/scad-city-mailbox scad-city sheet post_box -n 4 -o build/dev-plugin/post_box.usda --png build/dev-plugin/post_box.png
```
