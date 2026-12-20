# scad-city — design

Procedural 3D city blocks from OpenStreetMap, assembled as an OpenUSD scene.
Target look: toy-like diorama (in the spirit of top-down 3/4 "Echoes of Wisdom"
style): chunky shapes, saturated pastel vertex colors, no textures.
Target budget: a scene that could fit a Nintendo Switch: aim < 300k triangles
for the test block, ~200-2000 triangles per building, ~150-400 per tree.

## Pipeline

```
scad-city fetch  ──► build/osm/<area>.json        (Overpass cache, not committed)
scad-city svg    ──► scenes/<area>/scene.svg      (COMMITTED source of truth, hand-editable)
uvx ninja        ──► build.ninja (static, committed)
                       ├─ uv sync
                       ├─ scad-city plan scene.svg -> build/<area>/scene.ninja + build/<area>/params/**.json
                       └─ ninja -f build/<area>/scene.ninja
                             ├─ scad-city asset ...    -> build/<area>/assets/<type>/<key>.usda + .vN.usdc
                             ├─ scad-city library ...  -> build/<area>/assets/<type>/<type>.usda + .vN.usdc
                             ├─ scad-city layer ...    -> build/<area>/scene/layers/<layer>.usda
                             ├─ scad-city scene ...    -> build/<area>/scene/scene.usda
                             ├─ scad-city sheet ...    -> build/sheets/<type>.usda
                             └─ scad-city render ...   -> build/renders/*.png
```

No 3D asset is committed. Everything under `build/` is generated.

## Package layout (`src/scad_city/`)

- `cli.py` — click group `scad-city`, one subcommand per pipeline step.
- `geo.py` — projection lat/lon <-> local meters (equirectangular around an origin;
  x = east, y = north). SVG uses x = east, y = -north (SVG is y-down), 1 unit = 1 m.
- `osm.py` — Overpass fetch (User-Agent header required, mirrors fallback), JSON cache,
  element helpers (way -> coords, multipolygon assembly via shapely).
- `svgdoc.py` — read/write the scene SVG (layers, shapes, params).
- `registry.py` — asset type registry. Built-ins + entry points group `scad_city.assets`.
- `assets/base.py` — `AssetType` base class and `Param` schema.
- `assets/*.py` — one module per asset type; each is also runnable as a script
  (`python -m scad_city.assets.tree --param height=9 --seed 3 -o out.usda`).
- `mesh.py` — build123d shape(s) + colors -> triangle mesh (points, faceVertexIndices,
  normals, per-vertex displayColor). Triangle-count helpers.
- `usdio.py` — writing asset interface layers (variants + payloads), layer files,
  scene root; reading/writing `scad_city` metadata.
- `assetgen.py` — param spec -> meshes -> asset layers (`asset`, `library`, `generate`).
- `svgbuild.py` — OSM data -> SVG (the `svg` command).
- `plan.py` — SVG -> culling -> param randomization -> param JSON files + build/<area>/scene.ninja.
- `render.py` — locate and run `usdrecord` (see Rendering).
- `sheet.py` — contact sheets.
- `palette.py` — shared color palettes for the style.

## Asset types (plugin interface)

```python
@dataclass
class Param:
    name: str
    type: type            # float | int | str | bool
    default: Any
    help: str
    choices: list | None = None
    range: tuple | None = None   # (min, max) used for randomization
    from_svg: bool = False       # True: SVG stage may set it from OSM data
    placement: bool = False      # per-instance transform (angle, scale), not shape geometry

class AssetType:
    name: str                    # "tree"
    layer: str                   # scene/SVG layer, e.g. "vegetation"
    kind: str                    # "footprint" | "instanced" | "aggregate"
    params: list[Param]
    variant_count: int = 3

    geometry: str = "polygon"    # OSM geometry wanted: polygon | line | point

    def overpass(self) -> list[str]           # Overpass QL statements (no bbox, no out)
    def match(self, tags: dict) -> bool        # does an OSM element with these tags belong to me?
    def svg_params(self, tags: dict) -> dict   # params the SVG knows, from OSM tags
    def to_svg(self, el, osm, proj) -> list[Shape]   # default: geometry + svg_params()
    def generate(self, shapes_by_asset, seed) -> list[Shape]  # optional invented shapes
    def randomize(self, svg_params: dict, rng: random.Random) -> dict  # full params
    def build(self, params: dict, variant: int, rng) -> list[Part]     # footprint/instanced
    def build_aggregate(self, shapes, params, variant, rng, extent, water) -> list[Part]
    def sample(self, rng)                      # aggregate: fake shapes for contact sheets
```

- `Shape`: `kind` ("polygon" | "polyline" | "point"), local-meter coords,
  `params: dict` (only what the SVG knows), `id` (e.g. `way/123`).
- `Part`: a build123d Shape + RGB color (0-1). `mesh.py` tessellates parts.
- Kinds:
  - **footprint**: one asset per SVG shape (buildings). Unique geometry from the footprint.
    Variants = alternative procedural styles on the same footprint
    (palette, window pattern, roof details). Height from SVG stays fixed.
  - **instanced**: a shared library asset with N variants (trees, lamps, benches).
    Each SVG point becomes a prim referencing the library, `instanceable = true`,
    with a randomly chosen variant selection; switch it live via the variant set.
  - **aggregate**: all shapes of the layer merged in one mesh asset (roads, landuse,
    water, railway). Variants optional (variant_count = 1).
- First-match wins in registry order; an OSM element is handled by at most one type.
- Plugins: external packages register more types in the `scad_city.assets` entry point group
  (appended after the built-ins). See `docs/ADDING_AN_ASSET_TYPE.md` and
  `examples/scad-city-mailbox/`.

Built-in types (initial scope):
`ground` (landuse/leisure/parking polygons + base plane), `water` (canal),
`road` (highway lines -> buffered asphalt + sidewalks), `railway`,
`building_residential` (Montreal plex: brick, flat roof, cornice, front balconies and
exterior stairs), `building_commercial`, `building_industrial` (big brick boxes,
sawtooth/flat roofs), `building_civic` (church: nave + gable roof + steeple),
`tree`, `street_lamp`, `bench`.

## SVG format (source of truth)

- Root: `xmlns:city="https://github.com/charlesfleche/scad-city/ns/1"`,
  `city:origin-lat`, `city:origin-lon`, `city:seed`, `city:area`, viewBox in meters.
- One Inkscape layer per scene layer:
  `<g inkscape:groupmode="layer" inkscape:label="vegetation" id="layer-vegetation">`.
- Each shape: `<path>` (polygons/polylines) or `<circle>` (points) with
  `city:asset="tree"`, `city:id="node/123"`, and one attribute per SVG-known param:
  `city:p-height="9.0"`. Styling (fill colors per layer) is only for the human.
- Special layer `cull` (label "cull"): any closed path(s). Only objects inside a cull
  shape are built (polygons/points: centroid inside; lines: clipped). If no cull layer,
  everything is built. Regenerating the SVG preserves the existing `cull` layer.
- Shapes drawn by hand (no `city:id`) are valid: plan gives them a stable id from a
  hash of their geometry.

## Plan / randomness

- `plan` reads the SVG, culls, then for each shape calls `randomize()` with
  `rng = Random(hash(global_seed, asset_type, shape_id))`: stable across runs.
- Writes param JSON files only when their content changes (keeps ninja incremental).
- Default variant selection for each object is chosen at plan time (stable rng).

## USD structure

Z-up, metersPerUnit = 1. Meshes carry `primvars:displayColor` (vertex interpolation),
`subdivisionScheme = "none"`, normals. No materials needed.

```
build/<area>/assets/<type>/<key>.usda          # interface layer, defaultPrim = <key>
  def Xform "<key>" (kind = "component", variantSets = "variant")
      variant "v0": def Xform "geo" (payload = @./<key>.v0.usdc@)
build/<area>/assets/<type>/<key>.vN.usdc       # geometry, defaultPrim "geo"
build/<area>/scene/layers/<layer>.usda         # prims under /World/<layer>/..., references to assets
build/<area>/scene/scene.usda                  # sublayers all layers, camera(s), lights
```

Scene prims (`/World/<layer>/<name>`) reference the asset, set the `variant` selection chosen
at plan time and (instanced types) are `instanceable`; they carry `customData["scad_city"]`
with the OSM id and params. Footprint types are batched, several assets per ninja edge.

Metadata (so stages can be regenerated from themselves):
- Asset root prim `customData["scad_city"] = {type, key, params, seed, version}`,
  each variant's params in `customData["scad_city"]["variants"]["v0"]`.
- Every generated layer: `customLayerData["scad_city"] = {command: [...argv], params, seed}`.
- `scad-city regen <file.usda>` and `scad-city sheet --update <file.usda>` rebuild from that metadata.

## Contact sheets

`scad-city sheet <type> -n 12 --seed 0 -o build/sheets/<type>.usda [--png out.png]`
lays out N randomized instances (or all variants for footprint types, on sample
footprints) in a grid with labels in customData, a camera framing the grid, lights.
Generated for every asset type by the ninja build.

## Rendering

`scad-city render stage.usda -o out.png [--camera /path] [-w 1280]`
calls `usdrecord` (Storm by default). Lookup order: `$SCAD_CITY_USD_ROOT`,
`usd_root` in `.scad-city.local.toml` (git-ignored), `usdrecord` on `PATH`.
It sets `PATH`, `PYTHONPATH` (`lib/python3.*/site-packages`) and `LD_LIBRARY_PATH` from
the USD root. If no usdrecord is found it prints a warning and exits 0 without output.
Scene camera: elevated 3/4 view (~50° down), long lens, like a diorama.
