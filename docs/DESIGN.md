# scad-city — design

Procedural 3D city blocks from OpenStreetMap, assembled as an OpenUSD scene.
Target look: toy-like diorama (in the spirit of top-down 3/4 "Echoes of Wisdom"
style): chunky shapes, saturated pastel vertex colors, no textures.
Target budget: the test block must fit a Nintendo Switch 2: up to ~2M triangles (shadows are fine),
~500-5000 triangles per building, up to ~800 per tree, 100-800 per street furniture piece.
Current numbers (`stats.txt`): `psc` about 0.96M triangles (residential 242k, vegetation 227k, vehicles 128k);
`psc-full` about 3.9M (residential 1.34M, vegetation 1.05M). Buried and hidden faces are dropped (`trim.py`: no wall
bottoms or parapet tops, flat decals instead of thin slabs, no hidden caps); instanced types share one mesh per variant.

## Pipeline

```
scad-city download ─► build/osm/<area>.json       (raw Overpass cache of the whole bbox + <area>.meta.json, not committed)
scad-city import ──► (builds from that cache; downloads it first if missing)
                 └─► scenes/<area>/osm.usda[c]    (COMMITTED: flat "guide" polygons of every element)
scad-city select ──► scenes/<area>/scene.usda     (COMMITTED source of truth: sublayers osm, active=false overs,
                                                   param overrides, /World/boundary; hand-editable)
uvx ninja        ──► build.ninja (static, committed)
                       ├─ uv sync
                       ├─ scad-city plan scene.usda -> build/<area>/scene.ninja + build/<area>/params/**.json
                       └─ ninja -f build/<area>/scene.ninja
                             ├─ scad-city asset ...    -> build/<area>/assets/<type>/<key>.usda + .vN.usdc
                             ├─ scad-city library ...  -> build/<area>/assets/<type>/<type>.usda + .vN.usdc
                             ├─ scad-city layer ...    -> build/<area>/scene/layers/<layer>.usda
                             ├─ scad-city scene ...    -> build/<area>/scene/scene.usda
                             ├─ scad-city sheet ...    -> build/<area>/sheets/<type>.usda
                             └─ scad-city render ...   -> build/<area>/renders/*.png
```

No 3D asset is committed. Everything under `build/` is generated.

### Non-destructive USD workflow

1. **OSM layer** (`osm.usda`, or `osm.usdc` above 20 MB): produced by `import`, never edited by hand
   (re-importing rewrites it, keeping origin and seed). One prim per element under `/World/<layer>/<name>`
   (`way_123`, `node_45`, `rel_9`; invented ones `gen_<asset>_<hash>`): an Xform with `city:asset`,
   `city:osmId`, `city:<param>` (typed per `Param`, only what OSM knows), `city:outline`/`city:holes`
   (polygons) or `city:centerline` (lines), OSM tags in `customData["scad_city"]["tags"]`, and a
   child Mesh `guide`, **purpose `guide`**: flat triangulated polygon (holes really cut out: USD's
   `holeIndices` hides faces, it does not cut), ribbon, or disc (points: the Xform translate is the
   position). Guide heights differ per layer so overlapping shapes do not z-fight in usdview.
   Layer metadata `customLayerData["scad_city"]` = origin (lat, lon), area, bbox, seed.
   Guide purpose means renderers and usdview hide them by default; the render geometry never
   doubles up with them. View them with Display > Display Purposes > Guide or `render --guides`.
2. **Selection layer** (`scenes/<area>/scene.usda`): sublayers `./osm.usda`; `scad-city select` edits it
   through USD (other opinions survive). Polygon-authored deactivations carry
   `customData = {selectedBy = "keep-polygon"}` and are replaced by the next `--keep-polygon`;
   manual `--deactivate/--activate` are `selectedBy = "manual"` and win over the polygon.
   Keep rules: footprints fully inside (0.3 m), points by position, lines/landuse/water if they
   intersect (then clipped at plan time). `/World/boundary` (guide outline + `city:outline`) is the diorama slab
   and the clip polygon of aggregates; without it the downloaded bbox is used.
3. **plan** composes the selection layer and builds from the active prims with a known `city:asset`.
   Point props (instanced types) inside an active water polygon are skipped, unless they lie on an active
   road/path corridor (bridge decks); see `drop_in_water`. Types with `on_water = True` (`boat`, `duck`) are exempt: they
   are generated on water polygons instead. A `city:variant` attribute forces a variant. Polygon/line prims are read in world coordinates
   (keep their Xform identity); a point's position is its Xform translate.
4. **Final scene** `build/<area>/scene/scene.usda` sublayers the generated layers (strongest) then the
   selection layer (relative path, which pulls osm in): OSM prims stay (inactive stay inactive, so
   deactivating in the selection layer removes the render geometry even before re-planning) and the
   generated layers add `<prim>/render` on the same paths.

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
    from_osm: bool = False       # True: known from OSM (`city:<name>` on the guide prim); from_svg = old alias
    placement: bool = False      # per-instance transform (angle, scale), not shape geometry

class AssetType:
    name: str                    # "tree"
    layer: str                   # scene layer, e.g. "vegetation"
    kind: str                    # "footprint" | "instanced" | "aggregate"
    params: list[Param]
    variant_count: int = 3
    variant_names: list[str]     # readable names of the variants (USD variant set, sheets)
    guide_color: str | None      # hex displayColor of the flat guide; guide_radius: disc radius (points)

    geometry: str = "polygon"    # OSM geometry wanted: polygon | line | point

    def overpass(self) -> list[str]           # Overpass QL statements (no bbox, no out)
    def match(self, tags: dict) -> bool        # does an OSM element with these tags belong to me?
    def osm_params(self, tags: dict) -> dict   # params OSM knows (written as city:<name>), from tags
    def to_guide(self, el, osm, proj) -> list[Shape]   # default: geometry + osm_params()
    def guide_color / shape_color(shape)       # displayColor of the flat guide
    def generate(self, shapes_by_asset, seed) -> list[Shape]  # optional invented shapes (at import time)
    def randomize(self, osm_params: dict, rng: random.Random) -> dict  # full params
    def build(self, params: dict, variant: int, rng) -> list[Part]     # footprint/instanced
    def build_aggregate(self, shapes, params, variant, rng, extent, water) -> list[Part]
    def sample(self, rng)                      # aggregate: fake shapes for contact sheets
```

- `Shape`: in-memory record of an element: `kind` ("polygon" | "polyline" | "point"), local-meter coords,
  `params: dict` (only what OSM / the selection layer says), `id` (e.g. `way/123`), `tags`, `prim` (USD path, when read back).
  The old hook names `svg_params`/`to_svg`/`svg_color`/`from_svg` are still honoured as fallbacks.
- `Part`: a build123d Shape + RGB color (0-1). `mesh.py` tessellates parts.
- Kinds:
  - **footprint**: one asset per element (buildings). Unique geometry from the footprint.
    Variants = alternative procedural styles on the same footprint
    (palette, window pattern, roof details). Height from OSM stays fixed.
  - **instanced**: a shared library asset with N variants (trees, lamps, benches).
    Each point's `render` prim references the library, `instanceable = true`,
    with a randomly chosen variant selection (by name); switch it live via the variant set.
  - **aggregate**: all shapes of the layer merged in one mesh asset (roads, landuse,
    water, railway). Variants optional (variant_count = 1).
- First-match wins in registry order; an OSM element is handled by at most one type.
- Plugins: external packages register more types in the `scad_city.assets` entry point group
  (appended after the built-ins). See `docs/ADDING_AN_ASSET_TYPE.md` and
  `examples/scad-city-newsbox/`.

Built-in types (initial scope):
`ground` (landuse/leisure/parking polygons + base plane), `water` (canal),
`road` (highway lines -> buffered asphalt + sidewalks), `railway`,
`building_residential` (Montreal plex: brick, flat roof, cornice, front balconies and
exterior stairs), `building_commercial`, `building_industrial` (big brick boxes,
sawtooth/flat roofs), `building_civic` (church: nave + gable roof + steeple),
`tree`, `street_lamp`, `bench`. Later additions: street furniture, power lines and service drops, barriers, steps,
playground and leisure objects, gardens, cars, trucks, people, squirrels, cats, boats and ducks. `scad-city assets list`
gives the current list in matching order.

Buildings (`building.py`) also record *perches* (balcony floors, stair landings, steps, flat roofs) where the residential
generator puts a few people and cats into the building mesh, and a `lit_windows` mesh (see below).

## Plan / randomness

- `plan` reads the composed selection layer, then for each active shape calls `randomize()` with
  `rng = Random(f"{seed}:{asset_type}:{osmId}")`: stable across runs.
- Writes param JSON files only when their content changes (keeps ninja incremental).
- Default variant selection for each object is chosen at plan time (stable rng).

## USD structure

Z-up, metersPerUnit = 1. Meshes carry `primvars:displayColor` (vertex interpolation),
`subdivisionScheme = "none"`, normals. No materials needed.

```
build/<area>/assets/<type>/<key>.usda          # interface layer, defaultPrim = <key>
  def Xform "<key>" (kind = "component", variantSets = "variant")
      variant "<name>": def Xform "geo" (payload = @./<key>.vN.usdc@)   # name e.g. "conifer_tall", N = index
build/<area>/assets/<type>/<key>.vN.usdc       # geometry, defaultPrim "geo"
build/<area>/scene/layers/<layer>.usda         # overs on the OSM prims + `render` children referencing assets
build/<area>/scene/scene.usda                  # sublayers: generated layers, selection layer; camera(s), lights
```

Render prims (`/World/<layer>/<name>/render`, aggregates: `/World/<layer>/render`) reference the asset,
set the `variant` selection (a name) chosen at plan time and (instanced types) are `instanceable`; they carry `customData["scad_city"]`
with the OSM id and params. Footprint types are batched, several assets per ninja edge.

Buildings add a second mesh, `/geo/lit_windows`: some window panes (about 40%) as an emissive, `invisible` mesh with one
`UsdPreviewSurface` material, the only material in the scene. `sun.py` writes `visibility.timeSamples` for it into
`sun.usda` (visible while the sun is below 6 degrees). Static renders never show it.

Metadata (so stages can be regenerated from themselves):
- Asset root prim `customData["scad_city"] = {type, key, params, seed, version}`,
  each variant's params on `/<key>/geo` (`customData["scad_city"]` with `index` and `name`).
- Every generated layer: `customLayerData["scad_city"] = {command: [...argv], params, seed}`.
- `scad-city regen <file.usda>` and `scad-city sheet --update <file.usda>` rebuild from that metadata.

## Ground height stack

No two surfaces share a height inside the same area (that z-fights): slab top 0.00, landuse 0.02 (residential,
industrial...) / 0.04 (parks) / 0.06 (parking, pitch, playground), parking aisles 0.07, footpaths and
cycleways 0.08, asphalt 0.10, zebra stripes 0.12, sidewalks 0.22 (vertical curbs). Landuse polygons are clipped
against the higher-priority ones with shapely, paths against cycleways, aisles / paths against roads and sidewalks.

## Utilities

`utility_pole` (instanced) and `power_line` (aggregate) share the layer `utilities`. `import` generates poles
along streets/alleys with `run` (the road) and `idx` (order); `power_line.generate` joins consecutive poles into
span prims whose polyline holds the two pole positions and `angle_a/angle_b` (crossarm axes); the wires are
rebuilt from the constants `WIRES` (attachment points) and `POLE_H` in `assets/utilities.py`.

## Contact sheets

`scad-city sheet <type> -n 12 --seed 0 -o build/sheets/<type>.usda [--png out.png]`
lays out N randomized instances (or all variants for footprint types, on sample
footprints) in a grid with labels in customData, a camera framing the grid, lights.
Generated for every asset type by the ninja build.

## Rendering

`scad-city render stage.usda -o out.png [--camera /path] [-w 1280]`
calls `usdrecord` (Storm by default). The OSM shapes are purpose `guide`, not rendered unless `--guides`
(`usdrecord --purposes guide`); the ninja build renders `renders/selection.png` that way (top camera over the selection layer). Lookup order: `$SCAD_CITY_USD_ROOT`,
`usd_root` in `.scad-city.local.toml` (git-ignored), `usdrecord` on `PATH`.
It sets `PATH`, `PYTHONPATH` (`lib/python3.*/site-packages`) and `LD_LIBRARY_PATH` from
the USD root. If no usdrecord is found it prints a warning and exits 0 without output.
Scene cameras are computed at plan time from the data (`cameras.py`): `iso` (3/4 view, long lens, like a diorama, long
axis of the boundary along the image width), `top`, `canal`, `landmark`, `block`, `close`, `close_street`. See
`docs/REFERENCE.md#cameras`. `sun-strip` and `sun-preview` render the animated sun: a labeled 8-frame strip and a GIF.

## Terrain

`scad-city dem` downloads the island window of the NRCan **MRDEM-30 DTM** (bare earth, 30 m, Cloud-Optimized GeoTIFF,
`https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif`, EPSG:3979) by HTTP range reads, and
resamples it bilinearly onto the island grid (`grid.projection()`) at 10 m: `build/dem/island.npy` (float32, row 0 = south)
and `island.json` (origin, step, source). Cached like `build/osm/`; `--force` downloads again. Not Copernicus/SRTM: those
are surface models with towers and trees.

`terrain.py`:
- Heights are meters above a fixed datum, `DATUM = 6 m` above sea level (the St. Lawrence at Montreal), so the river is
  near z = 0 and the Mont-Royal peak is about 226 (232 m above sea level). The DTM carries river bathymetry (the Rivière
  des Prairies goes to about -70): flatten water to a constant level before use.
- `Terrain.load(path)`, `height(x, y)` (vectorized bilinear, island meters, clamped outside the grid).
- `tile_heightfield(i, j, step, skirt=0)` returns tile-local quads `(points, faceVertexCounts, faceVertexIndices)`.
  Vertices sit on `SIZE / round(SIZE / step)` spacing, so tile edges always hold vertices and two neighbours of the same
  step have identical edge vertices (no cracks). Use 10 m for render, 25–50 m for proxy; a skirt hides cracks between
  tiles of different steps.
- `flattened(polygons, level)` returns a copy with the cells under the polygons (water) set to a level.
- `footprint_range(polygon)` returns (min, max) height along an outline: a building's plinth goes down to the min.

`examples/render_terrain.py` writes `build/terrain/terrain.usda` (5x5 tiles around the summit, 3x3 around Pointe-Saint-Charles,
colored by height) for `scad-city render`.
