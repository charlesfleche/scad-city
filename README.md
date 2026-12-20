# scad-city

Procedural 3D city blocks from OpenStreetMap, assembled as an OpenUSD scene
(toy-diorama look, vertex colors only, Z-up, meters). Design notes: `docs/DESIGN.md`.
Writing your own asset types: `docs/ADDING_AN_ASSET_TYPE.md`.

```
scad-city download -> build/osm/<area>.json      (raw OSM data, everything in the bbox; not committed)
                      build/osm/<area>.meta.json (bbox, time, endpoint, query, counts)
scad-city analyze  -> report of the OSM objects no asset type handles yet (optional)
scad-city import   -> scenes/<area>/osm.usda     (flat "guide" polygons of every OSM element; committed;
                                                  downloads first if there is no cache)
scad-city select  -> scenes/<area>/scene.usda    (selection layer: sublayers osm.usda, deactivates what
                                                  you do not want, overrides params; committed)
uvx ninja         -> build/psc/scene/scene.usda  (+ contact sheets and renders)
```

No 3D asset is committed: everything under `build/` is generated. The *source of truth* is the
selection layer `scenes/<area>/scene.usda`; the build only reads it.

## Quick start

Requirements: [`uv`](https://docs.astral.sh/uv/). To render PNGs you also need a USD build
with `usdrecord`: set `usd_root = "/path/to/OpenUSD"` in `.scad-city.local.toml` (git-ignored)
or `SCAD_CITY_USD_ROOT`. Without it, rendering is skipped with a warning.

```sh
# 1. Download the OSM data (Overpass) of a bounding box (south,west,north,east) into build/osm/psc.json
#    (cached: nothing is downloaded again unless --force), then build scenes/psc/osm.usda from it.
uv run scad-city download --area psc --bbox 45.4812,-73.5695,45.4888,-73.5555
uv run scad-city import --area psc      # (`import --bbox ...` alone also downloads when there is no cache)

# 2. Select what to build: everything outside the polygon is deactivated (written to scenes/psc/scene.usda)
uv run scad-city select --area psc \
  --keep-polygon "45.4826,-73.5668 45.4870,-73.5668 45.4878,-73.5600 45.4860,-73.5578 45.4826,-73.5590"

# 3. Build everything (uv sync, plan, assets, layers, scene, contact sheets, renders)
uvx ninja
```

Outputs (test block, in `build/psc/`): `scene/scene.usda` (open it in usdview), `renders/scene.png`,
`renders/scene_top.png`, `renders/scene_close.png`, `renders/scene_close_street.png` (a residential street
with poles and wires), `renders/selection.png` (the selection layer seen from above with the flat guides on,
framed on the boundary: selected prims in full color, deactivated ones faded grey), `sheets/<type>.{usda,png}`,
`stats.txt`. The full area is `uvx ninja -f full.ninja` -> `build/psc-full/`.

### Selecting by hand (non-destructive)

Open `scenes/psc/scene.usda` in `usdview`: every OSM element is a flat polygon with purpose `guide`,
which is hidden by default: enable **Display > Display Purposes > Guide** to see the flat map.
(`scad-city render STAGE -o x.png --guides` renders guides too.) The final scene
`build/psc/scene/scene.usda` shows the generated geometry; its guides are still there but hidden.
Edit the selection with the CLI, which touches only the selection layer:

```sh
uv run scad-city select --area psc --deactivate way_47175603 --deactivate way/123   # prim name or OSM id (or a full prim path)
uv run scad-city select --area psc --activate way_47175603             # undo; also overrides the polygon
uv run scad-city select --area psc --set rel_5182708 levels=8 --set rel_5182708 height=33.6
uv run scad-city select --area psc --set node_10 variant=conifer_tall  # pick a named variant
uv run scad-city select --area psc --keep-polygon "lat,lon lat,lon ..."  # replaces the previous polygon only
```

or edit `scenes/psc/scene.usda` in a text editor (it is plain USD):

```usda
over "World" { over "residential" { over "way_123" ( active = false ) {} } }     # deselect
over "World" { over "industrial" { over "rel_5182708" { custom int city:levels = 8 } } }   # override
```

or deactivate prims in usdview and save the edit target (the selection layer). Hand-added prims work
too: an `Xform` with `custom token city:asset = "tree"` and a translate (points), or a `city:outline` /
child `guide` mesh for polygons. Then `uvx ninja`: only what changed is rebuilt. `--keep-polygon`
also writes `/World/boundary`, the polygon the diorama slab follows and the roads, ground, water and
railway are clipped to. Re-running `import` only rewrites `osm.usda`; your selection layer stays.

Tests (offline, a few seconds): `uv run pytest`.

### Hand-added prims (example: the Allez Up silos)

The Allez Up climbing silos are not in OpenStreetMap, so they live in the selection layer as hand-added
prims (`scenes/psc/scene.usda`, `/World/industrial/allez_up_silo_1..4`): four touching 9 m silos, 38 m tall,
against the canal-side wall of the gym (OSM way 54856753). A hand-added footprint is an `Xform` with
`custom token city:asset = "silo"`, `city:height` and a `city:outline` ring (plus a flat `guide` mesh to see
it); it has no `city:osmId`. `select --keep-polygon` never removes hand-added prims, and re-importing never
touches them. `uv run python examples/add_allez_up_silos.py psc` (or `psc-full`) authors them.

### Power lines and street furniture

`import` generates (when OSM has none nearby) wooden **utility poles** every ~36 m along one side of streets and
along back alleys (`utility_pole`: single_crossarm, double_crossarm, transformer, streetlight_arm) and the
**wires** (`power_line`, one aggregate for the layer `utilities`): one prim per span, 4 sagging wires attached
to the crossarm points of two consecutive poles of a run (`city:pole_a/pole_b` name the poles).
`select --deactivate <pole>` deactivates its spans too, and `--keep-polygon` keeps a span only if both poles
are inside. Street furniture (instanced, 3 named variants each): `post_box` (red_arched, red_cabinet,
community_grey), `atm`, `fire_hydrant`, `waste_bin`, `bike_rack`, `bixi_station`, `bus_stop`, `stop_sign`;
OSM nodes are used where they exist, else they are placed on sidewalk corners / along busy streets.

### Another area

Every area has its own build dir, `build/<area>/` (`<area>` = the folder name in `scenes/`):

```sh
uv run scad-city download --area name --bbox S,W,N,E
uv run scad-city import --area name
uv run scad-city select --area name --keep-polygon "..."
uv run scad-city plan scenes/<name>/scene.usda     # writes build/<name>/scene.ninja + params/**
uvx ninja -f build/<name>/scene.ninja              # assets, layers, scene, sheets, renders
```

or copy `full.ninja` (it only sets `area = <name>`) and run `uvx ninja -f <copy>.ninja`.

### The whole of north Pointe-Saint-Charles (canal to railway)

The polygon below follows the south bank of the Lachine Canal (north-west side), the
CN railway (Subdivision Montréal and the line to the apex near the canal, south-east side) and
Autoroute 15 / Rue Wellington end (south-west). Expect on the order of 3,500 residential buildings,
9,000 trees and 4,500 road segments: a big build, so run `scad-city stats build/psc-full/scene/scene.usda`
afterwards to check the triangle budget. This is the command to fetch and build the entire area
yourself:

```sh
uv run scad-city download --area psc-full --bbox 45.4745,-73.5760,45.4925,-73.5440   # ~36 MB cache, about a minute
uv run scad-city import --area psc-full
# -> scenes/psc-full/osm.usdc (binary when the layer exceeds 20 MB; osm.usda otherwise)

uv run scad-city select --area psc-full --keep-polygon "45.4774,-73.5755 45.4815,-73.5698 45.4864,-73.5632 45.4890,-73.5582 45.4901,-73.5567 45.4871,-73.5564 45.4844,-73.5567 45.4823,-73.5579 45.4806,-73.5602 45.4790,-73.5629 45.4772,-73.5660 45.4763,-73.5701 45.4759,-73.5755"
# -> scenes/psc-full/scene.usda (committed; the polygon is the red /World/boundary guide outline)

uvx ninja -f full.ninja        # plan + build everything into build/psc-full/
```

The south-west end is clipped by the bbox; widen the western longitude to extend towards
Rue Saint-Patrick / Côte-Saint-Paul.

## Commands

`scad-city --help` lists them; each one has its own `--help`.

| command | purpose |
|---|---|
| `assets list` | registered asset types, in OSM matching order, with layer and kind |
| `assets describe TYPE` | params, layer, kind, OSM queries of an asset type |
| `download --area NAME --bbox S,W,N,E [--force]` | download and cache all raw OSM data of the bbox (Overpass): `build/osm/<area>.json` + `<area>.meta.json`; nothing is downloaded when the cache exists |
| `import --area NAME [--bbox S,W,N,E] [--format auto\|usda\|usdc] [--seed N]` | build `scenes/<area>/osm.usda` from the cache (flat guides for every element, plus generated trees/lamps/benches); downloads first if the cache is missing |
| `analyze --area NAME [--json FILE] [--top N]` | which asset type handles each cached OSM element; unhandled ones grouped by main tag (to find objects to model next) |
| `fetch ...` | deprecated: `download` + `import` |
| `select --area NAME [--keep-polygon "lat,lon ..."] [--deactivate P...] [--activate P...] [--set P param=value]` | edit the selection layer `scenes/<area>/scene.usda` without touching other opinions |
| `plan scenes/<area>/scene.usda [-o build/<area>/scene.ninja] [--depfile F]` | compose the layer, randomize params, write `build/<area>/params/**.json` and the inner ninja file |
| `asset SPEC.json... (-o X.usda \| --outdir DIR)` | build assets (all variants) from param specs; run by ninja |
| `library SPEC.json -o X.usda` | same as `asset`, for shared instanced libraries (trees, lamps, ...) |
| `layer MANIFEST.json -o X.usda` | write a scene layer (`/World/<layer>/...` referencing assets) |
| `scene SCENE.json LAYER... -o X.usda` | scene root: sublayers, cameras, lights |
| `generate TYPE [-p k=v]... [--seed N] -o X.usda` | one standalone sample asset |
| `sheet [TYPE] [-n 12] [--seed N] [-p k=v]... [-o X.usda] [--png X.png] [--update X.usda]` | contact sheet of randomized samples; `--update` regenerates a sheet from the parameters stored in it |
| `render STAGE -o X.png [--camera /World/cameras/iso] [-w 1280] [--guides]` | render with `usdrecord` (Storm); `--guides` shows the flat OSM guides |
| `selection-view SCENE_JSON -o X.usda` | stage over the selection layer with cameras (ninja renders it as `selection.png`) |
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
scenes/<area>/osm.usda[c]                    /World/<layer>/<name>: Xform (city:asset, city:osmId, city:<param>...)
                                             + child Mesh `guide` (purpose guide: flat polygon/ribbon/disc)
scenes/<area>/scene.usda                     selection layer: sublayers osm, `over`s (active=false, overrides),
                                             /World/boundary
build/<area>/assets/<type>/<key>.usda        interface layer: /<key> (kind = component) with a `variant`
                                      variant set (named variants: round, conifer_tall, ...); each variant
                                      payloads <key>.vN.usdc (N = variant index)
build/<area>/assets/<type>/<key>.vN.usdc     geometry of variant N: /geo/mesh (vertex colors, no materials)
build/<area>/scene/layers/<layer>.usda       overs on the OSM prims: <prim>/render references the asset
build/<area>/scene/scene.usda                sublayers: generated layers (strongest), selection layer (-> osm);
                                             /World/cameras/{iso,top,close}, lights, backdrop
build/<area>/sheets/<type>.usda              contact sheet: /World/items/<label_variantname>, labels, cameras
```

- **Asset kinds.** *footprint* (buildings): one asset per footprint, variants are alternative
  styles on the same ground shape. *instanced* (tree, street_lamp, bench): one shared library
  per type; every `render` prim references it (`instanceable`) and picks a variant by name.
  *aggregate* (ground, water, road, railway): one mesh for the whole layer.
- **Scene layers**: ground, water, railway, roads, civic, industrial, commercial, residential,
  vegetation, street_furniture. One USD layer each, so they can be muted/replaced independently.
- **Variants.** In usdview, select a tree's `render` prim and change its `variant` variant set: the
  geometry switches live. For a building, the variants share the same ground footprint.
- **Metadata** (so a stage can rebuild itself): asset root prims carry
  `customData["scad_city"] = {type, key, params, seed, ...}` (and per-variant params on
  `/<key>/geo`); scene prims carry the OSM id and params; every generated layer carries
  `customLayerData["scad_city"] = {command: [argv...], ...}`.
  `scad-city regen FILE` replays the stored command, `scad-city sheet --update FILE` rebuilds a
  sheet from its stored type / n / seed / overrides.

## Adding an asset type

See `docs/ADDING_AN_ASSET_TYPE.md` (anatomy, OSM params, contact sheet loop, registration as a
built-in or as a separate package through the `scad_city.assets` entry point, triangle budget).
A complete external plugin lives in `examples/scad-city-newsbox/`:

```sh
uv run --with ./examples/scad-city-newsbox scad-city assets list
uv run --with ./examples/scad-city-newsbox scad-city sheet news_box -n 4 -o build/dev-plugin/news_box.usda --png build/dev-plugin/news_box.png
```
