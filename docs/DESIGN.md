# scad-city — design

Procedural 3D city blocks from OpenStreetMap, assembled as an OpenUSD scene.
Target look: toy-like diorama (in the spirit of top-down 3/4 "Echoes of Wisdom"
style): chunky shapes, saturated pastel vertex colors, no textures.
Target budget: the test block must fit a Nintendo Switch 2: up to ~2M triangles (shadows are fine),
~500-5000 triangles per building, up to ~800 per tree, 100-800 per street furniture piece.
Current numbers (`stats.txt`): `psc` about 1.12M triangles (residential 242k, vegetation 227k, vehicles 128k; the terrain drape splits the long triangles of the ground and the roads, ground 37k -> 317k, roads 46k -> 103k on psc-full);
`psc-full` about 4.5M (residential 1.34M, vegetation 1.05M). Buried and hidden faces are dropped (`trim.py`: no wall
bottoms or parapet tops, flat decals instead of thin slabs, no hidden caps); instanced types share one mesh per variant.

## Pipeline

```
scad-city download ─► build/osm/<area>.json       (raw Overpass cache of the whole bbox + <area>.meta.json, not committed)
                   (or one Overpass-format file per 1 km tile: build/osm/<area>/<tile>.json, `scad-city extract`)
scad-city import ──► (builds from that cache; downloads it first if missing)
                 ├─► scenes/<area>/osm/<tile>.usdc  (one OSM layer per tile: flat "guide" polygons of every element)
                 └─► scenes/<area>/osm.usda         (sublayers the tile layers, carries origin/bbox/seed; the island's
                                                   tile layers are git-ignored, psc and psc-full are committed)
scad-city select ──► scenes/<area>/scene.usda     (COMMITTED source of truth: sublayers osm, active=false overs,
                                                   param overrides, /World/boundary; hand-editable)
uvx ninja        ──► build.ninja (static, committed)
                       ├─ uv sync
                       ├─ scad-city plan scene.usda -> build/<area>/scene.ninja + build/<area>/params/**.json
                       └─ ninja -f build/<area>/scene.ninja     (`ninja -f ... tile_t_ep01_nm02` builds one tile)
                             ├─ scad-city asset ...    -> build/<area>/assets/<type>/<tile>/<key>.usda + .vN.usdc
                             ├─ scad-city library ...  -> build/<area>/assets/<type>/<type>.usda + .vN.usdc (shared by tiles)
                             ├─ scad-city tile ...     -> build/<area>/scene/tiles/<tile>.usda (render prims + proxy)
                             ├─ scad-city scene ...    -> build/<area>/scene/scene.usda
                             ├─ scad-city sheet ...    -> build/<area>/sheets/<type>.usda
                             └─ scad-city render ...   -> build/<area>/renders/*.png
```

No 3D asset is committed. Everything under `build/` is generated.

### Tiles: the island grid

The target is the whole island of Montreal (about 480 km2, about 1 billion triangles), so everything is organised by
tile (`grid.py`):

- **One projection, one grid, for every area.** The origin is on Mont-Royal. `psc`, `psc-full` and `montreal` all use it, so
  a tile has the same name and the same coordinates whichever area builds it. Tile `(i, j)` covers
  `x in [1000 i, 1000 (i+1))`, `y in [1000 j, 1000 (j+1))` meters east and north of the origin; its name is
  `t_ep03_nm12` (3 km east, 12 km south: `p` plus, `m` minus).
- **Why 1 km** (the tile size is a constant, `grid.SIZE`): about 1,400 tiles in the island bbox, about 500 on land. A dense
  downtown tile is a few million triangles, a park almost nothing, which is the most an artist can load at once. At
  500 m there would be 2,000+ tiles and as many seams; at 2 km one tile would be too heavy to load.
- **Hierarchy: tiles first.** `/World/tiles/<tile>/<layer>/<osm id>`, with `<layer>` one of the scene layers (`residential`,
  `roads`, `vegetation`...). Loading a tile is loading one subtree. The tile is an `Xform` with `kind = "assembly"`,
  translated to its south-west corner; everything under it is in **tile-local meters**, so float32 points keep
  millimeter precision 20 km from the origin. Layer prims are `Xform`s with `kind = "group"`, features
  `kind = "group"` too, and the asset roots they reference are `component`s, so the model hierarchy is unbroken.
  Cameras, lights, `boundary` and the backdrop stay at `/World` level, in island coordinates.
- **Ownership.** A feature belongs to the tile that contains its centroid (`guide.owner_tile`), so it is never
  duplicated, and a generated point prop belongs to the tile of its point. Its geometry may stick out of the tile (a long
  road, a big park): its coordinates are simply outside [0, 1000). Aggregates (ground, water, roads...) are different: `plan`
  clips them to every tile (shapely), each tile owns its piece, and the builders clip at the exact tile edge so the
  seams close. `AssetType.tile_clip = False` (power lines, service drops, HV lines) keeps a span whole in the tile of its
  centroid instead of cutting a wire at a tile edge.
- **The tile is not a payload.** The whole hierarchy (tiles, layers, one prim per feature with its `city:` attributes and
  its guide) is browsable when a stage opens. What loads late are the **asset payloads**: every asset keeps the
  `variant` payloads of `.vN.usdc` it has always had. `Usd.Stage.Open(f, Usd.Stage.LoadNone)` gives hierarchy, guides and
  proxies; `stage.Load("/World/tiles/t_ep01_nm03")` (or *Load* in usdview) loads every payload below one tile.
  Cost of the hierarchy: `psc` is 28,500 prims and opens `LoadNone` in about 1.3 s; the island is about a million prims.
  If composing it gets too slow, keep this hierarchy per tile and add a lighter overview stage that holds only the tiles.
- **Files are per tile**, so one tile can be (re)built alone and ninja stays incremental: the OSM layer
  `scenes/<area>/osm/<tile>.usdc` (the island's are git-ignored: several GB), the assets
  `build/<area>/assets/<type>/<tile>/`, the scene layer `build/<area>/scene/tiles/<tile>.usda` and a ninja target
  `tile_<tile>` (all tiles: `ninja -f build/<area>/scene.ninja tiles`). `scenes/<area>/osm.usda` and `scene/scene.usda`
  just sublayer them. Opening a stage with about 1,400 sublayers is expected to work (an island run is still to be measured).
- **An area is a selection polygon on the shared grid**: only the tiles overlapping it are built.

### The whole island (`montreal`)

The island of Montreal is one area, `scenes/montreal/` (about 600 land tiles of 1 km, 1,400 imported with Laval and the South
Shore, the rest of the tile files are dropped by `select --keep-polygon "<outline of the island>"`, `island.geojson`). Measured on a shared
12-core machine: `import` 130 min (1,435 Overpass tiles, 3.8 GB of OSM layers), `select` 5 min, `plan` 22 min and 7 GB, stage open
6 s and 1 GB. What it took to get there, and what it costs:

- **Opening the OSM layers is the wall**, not planning: USD unpacks a `.usdc` layer into about 8 times its size, so the 1,400
  tile layers of the OSM import are 30 GB and minutes to open, and composing their prims (about 8 million, 30 million with the
  back gardens) is worse. So nothing composes them all: `select` classifies every tile against the outline (wholly inside, wholly
  outside, crossed) and reads only the crossed ones, `plan` reads tile by tile (`guide.read_scene(path, tiles=..., scopes=...)`: a
  stage over the selection layer and a few tile layers, with a population mask), and the island *scene* does not sublayer the
  OSM layers at all (the selection layer stays the place for decisions; the browsable guide hierarchy of a tile is the OSM tile layer itself, which you open
  next to the scene when you want it).
- **Two tiers of tiles.** `scenes/montreal/showcase.txt` names the tiles that are planned in full detail (every asset, point and
  prop: the default `montreal.ninja` builds them). Their neighbours are read for context (streets, water and bridges at the edge)
  but not built. All the other tiles get a tile layer that holds only the proxy (extruded footprints, terrain, water and green polygons):
  the whole island is 10 M proxy triangles in 603 small `usda` layers. Add a tile to `showcase.txt`, `plan` again, then
  `uvx ninja -f build/montreal/scene.ninja tile_<name>` builds it (`tiles` builds all of them: days).
- **Fine detail is a showcase thing too**: the generated back gardens (`AssetType.detail`: lawns, grass tufts, flower patches,
  bushes, yard trees, sheds, clotheslines) are 23 M of the 30 M OSM prims of the island, so `import` only invents them in the showcase tiles
  when `showcase.txt` exists.
- The scene root is assembled with one assignment of its sublayers (appending 600 layers one by one recomposed the stage each time).
- `scripts/overview.py` renders the proxies of the whole island (relief exaggerated), `scripts/diorama.py` cuts a block of showcase tiles
  out of the island and renders it like the small areas.

### Tile proxies and the render purpose

Each tile has a child prim `proxy` (`purpose = "proxy"`, outside every payload, so it shows while the tile is not
loaded), made by `proxy.py` at plan time from the active OSM data, no build123d: the building footprints extruded as boxes
(height from OSM height or levels, else the type's usual height), flat water and park/green polygons, a ground quad,
`displayColor` only (about 5-20 k triangles for a dense tile, 2.6 k for the whole of `psc`).

The scene geometry is `purpose = "render"`, authored once on every layer prim of a tile (`/World/tiles/<tile>/<layer>`): the
`render` children inherit it, the OSM `guide` meshes keep their own purpose (a child's non-default purpose wins). The same
layer prims carry `proxyPrim = </World/tiles/<tile>/proxy>`. This follows `UsdGeomImageable`'s contract: `proxyPrim` is only
valid on a prim whose purpose is `render`, and `ComputeProxyPrim()` looks at the prim and its ancestors, so one relationship
per layer prim serves all the features under it (millions of prims would need millions). A pipeline that prunes
(deactivates) a render prim can then find and drop the matching proxy.

Consequences: usdview shows `default`, `proxy` and (off by default) `render`: a freshly opened stage shows the proxies;
enable *Display > Display Purposes > Render* and load the tiles to see the real geometry (and turn *Proxy* off to avoid
drawing both). `usdrecord` renders `default` and what `--purposes` adds: `scad-city render` passes `--purposes render`
(`render,guide` with `--guides`), never `proxy`. `stats` counts render geometry per layer and the proxies separately.

### Non-destructive USD workflow

1. **OSM layers** (`osm.usda` + `osm/<tile>.usdc`): produced by `import`, never edited by hand
   (re-importing rewrites them, keeping the seed). One prim per element under `/World/tiles/<tile>/<layer>/<name>`
   (`way_123`, `node_45`, `rel_9`; invented ones `gen_<asset>_<hash>`): an Xform with `city:asset`,
   `city:osmId`, `city:<param>` (typed per `Param`, only what OSM knows), `city:outline`/`city:holes`
   (polygons) or `city:centerline` (lines), OSM tags in `customData["scad_city"]["tags"]`, and a
   child Mesh `guide`, **purpose `guide`**: flat triangulated polygon (holes really cut out: USD's
   `holeIndices` hides faces, it does not cut), ribbon, or disc (points: the Xform translate is the
   position). Guide heights differ per layer so overlapping shapes do not z-fight in usdview.
   `osm.usda` metadata `customLayerData["scad_city"]` = origin (lat, lon: the island origin), area, bbox, seed, tile
   count. Input: one Overpass JSON (`build/osm/<area>.json`) or a folder of per-tile Overpass-format files
   (`build/osm/<area>/<tile>.json`; each holds every element intersecting the tile plus a margin, so elements repeat;
   the importer keeps only the ones the tile owns, so repeats vanish). Tiles are imported in parallel.
   Guide purpose means renderers and usdview hide them by default; the render geometry never
   doubles up with them. View them with Display > Display Purposes > Guide or `render --guides`.
2. **Selection layer** (`scenes/<area>/scene.usda`): sublayers `./osm.usda`; `scad-city select` edits it
   through USD (other opinions survive). Polygon-authored deactivations carry
   `customData = {selectedBy = "keep-polygon"}` and are replaced by the next `--keep-polygon`. They live in the
   generated sublayer `scenes/<area>/keep-polygon.usdc` (weaker than scene.usda, so hand edits win; binary because
   a crossed tile still has ~10^5 outside features) and are authored at the coarsest level holding no kept
   feature: an `over` with `active = false` on the whole tile `/World/tiles/<tile>`, else on a layer scope
   `/World/tiles/<tile>/<layer>`, else per feature. An inactive tile drops its whole subtree from the build.
   A feature is kept when inside the polygon, hand-added (`def` in scene.usda) or manually activated/deactivated;
   to bring back a feature of a deactivated tile/scope, re-run `select` with another polygon;
   manual `--deactivate/--activate` are `selectedBy = "manual"` and win over the polygon.
   Keep rules: footprints fully inside (0.3 m), points by position, lines/landuse/water if they
   intersect (then clipped at plan time). `/World/boundary` (guide outline + `city:outline`, island meters) is the diorama slab
   and the clip polygon of aggregates; without it the downloaded bbox is used. Hand-added prims live under their tile
   (`guide.add_hand_shape` authors them there, in tile-local meters).
3. **plan** composes the selection layer and builds from the active prims with a known `city:asset`.
   Point props (instanced types) inside an active water polygon are skipped, unless they lie on an active
   road/path corridor (bridge decks); see `drop_in_water`. Types with `on_water = True` (`boat`, `duck`) are exempt: they
   are generated on water polygons instead. A `city:variant` attribute forces a variant. Polygon/line prims are read
   in island coordinates (tile origin added to their tile-local points, their own Xform stays identity); a point's
   position is its composed Xform translate. Everything is then split per tile (see above).
4. **Final scene** `build/<area>/scene/scene.usda` sublayers the generated tile layers (strongest) then the
   selection layer (relative path, which pulls osm in): OSM prims stay (inactive stay inactive: a deactivated
   building loses its render geometry even before re-planning) and the generated tile layers add `<prim>/render` on
   the same paths. Instanced point props are not prims of their own any more, see "Point instancers" below.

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
    All points of a type in a tile are ONE `UsdGeom.PointInstancer` (see "Point instancers"); each used variant
    is a prototype referencing the library with a `variant` selection (by name).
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
build/<area>/assets/<type>/<tile>/<key>.usda   # interface layer, defaultPrim = <key> (shared libraries: assets/<type>/<type>.usda)
  def Xform "<key>" (kind = "component", variantSets = "variant")
      variant "<name>": def Xform "geo" (payload = @./<key>.vN.usdc@)   # name e.g. "conifer_tall", N = index
build/<area>/assets/<type>/<tile>/<key>.vN.usdc # geometry, defaultPrim "geo"
build/<area>/scene/tiles/<tile>.usda          # tile + layer prims, `render` children referencing assets, point instancers, tile `proxy`
build/<area>/scene/scene.usda                  # sublayers: tile layers, selection layer; camera(s), lights
```

Render prims (footprints: `/World/tiles/<tile>/<layer>/<name>/render`, aggregates: `/World/tiles/<tile>/<layer>/render`, a tile cut by a
disjoint boundary has `render_1`...) reference the asset,
set the `variant` selection (a name) chosen at plan time; they carry `customData["scad_city"]`
with the OSM id and params. Footprint types are batched, several assets per ninja edge.

### Point instancers

At island scale (1,400 tiles) millions of individually referenced props make opening and traversing the stage slow, so the
`instanced` types (trees, bushes, lamps, poles, furniture, signs, cars, people, animals, boats, garden props...) are not
prims per point. Every tile layer holds ONE `UsdGeom.PointInstancer` per tile and type:

```usda
def Xform "street_furniture" { uniform token purpose = "render"
    def PointInstancer "street_lamp_instancer" {              # /World/tiles/<tile>/<layer>/<type>_instancer
        point3f[] positions = [...]  quath[] orientations = [...]  float3[] scales = [...]   # tile-local, terrain height included
        int[] protoIndices = [0, 1, 1, 0, ...]                 # the variant of each point
        int64[] ids = [4382913, 1125899907163417, ...]         # node id, else 2^50 + hash of the generated id (usdio.point_id)
        custom string[] city:osmIds = ["node/4382913", "gen/street_lamp/ab12..", ...]
        rel prototypes = [</.../prototypes/heritage_acorn>, </.../prototypes/cobra_head>]
        def Scope "prototypes" {
            def Xform "heritage_acorn" ( instanceable = false; references = @.../street_lamp.usda@ ; variants = {variant = "heritage_acorn"} ) {}
            ...
```

Only the variants used in the tile get a prototype. Prototypes keep the library payloads (an unloaded tile shows its proxy,
loading it shows the instancers) and are `instanceable` so tiles share the composed prototypes, except the ones with a `/geo/lit_windows`
mesh (street lamps, `streetlight_arm` poles): there the sun layer overrides the visibility of the prototype itself, so all lamps of a
variant light together (no more `sun_lit.usda`). Power lines and service drops, buildings, roads, water, terrain and landmarks stay individual prims.

The OSM layer still has one lightweight prim per OSM point (`city:` attributes, position, a guide `Sphere`: ONE prim, not an Xform
plus a guide mesh; older imports have both), because it is the source `plan` reads and what `select` edits. Selection of a point:
- `--deactivate`, `--keep-polygon`, `--set variant=...`/`height=...` act on that prim as before and take effect at the next **plan**,
  which drops the point (the simplest non-destructive route: the selection layer stays the record, the instancer is regenerated).
- Without re-planning, hide or remove a single point directly in the selection layer on the instancer path with its `ids` entry:
  `over "tree_instancer" { int64[] invisibleIds = [123] }` or metadata `inactiveIds = [123]`. These survive a re-plan
  (the generated tile layer never authors them; they stay valid while the point keeps its id).
- `stats` counts prototype triangles x active points per instancer (`usdio.triangle_counts`).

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

### The city on the terrain

Everything is generated flat (z = 0 at its anchor) and put on the terrain at one of two places: `plan` (placement) or
the asset process (draping). Without `build/dem/island.npy` the plan warns and the scene is flat; with it:

1. **Area terrain.** `plan` crops the DEM to the area (+600 m) and writes `build/<area>/terrain_raw.npy`; then it
   gives every OSM water polygon a *level* (`Terrain.shore_level`: the 15th percentile of the terrain along its outline,
   so the water is never above a bank) and flattens the cells it touches to `level + CANAL_BED` (the basin) and a 14 m terrace around it to `level` (so the quay
   is a uniform wall, not a cliff on the uphill side of a lake), giving `build/<area>/terrain.npy`. The DTM has river bathymetry down to about -70 m: after flattening, the ground under
   water is a flat basin 2.4 m under the shore. The two files are implicit inputs of the aggregate assets and the tile
   layers, so a DEM change rebuilds them.
2. **Water.** The water asset gets `level` per shape in its params: quay walls from the basin to the bank (top at the
   terrain, never below the surface), the water block, surface layers and ripples are the old flat model shifted to the
   level of their body. Boats stand at the level of their water polygon.
3. **Ground.** `Ground` keeps its flat model (landuse decals at +0.02..0.06, topsoil decal 0.25 m below them, a soil
   skirt to the slab floor -8 m along the edge of the area). `ground_ctx.drape_parts` then splits triangle edges
   longer than 8 m (conforming midpoint refinement, no cracks) and sets `z += height(x, y)`. Tile edges share their
   vertices because both tiles sample the same terrain function.
4. **Draped assets** (roads, sidewalks, paths, rails, barriers, steps, garden ground): the same drape, +0.08 m
   (`AssetType.drape_lift`), after tessellation. The relative height stack (asphalt < markings < sidewalk) is kept
   because every vertex gets the same terrain function. Types that place their own z set `drape = False`: wires hang
   between pole tops, so power/hv lines and service drops add the terrain height at their poles.
5. **Decks.** A road over water gets a straight deck (`road.Deck`): the height of a point is interpolated along the
   road from the *raw* (not flattened) terrain 3 m beyond each end of the water crossing, never lower than the quay.
   OSM `bridge=yes` / `layer>0` ways (param `bridge`) are one straight deck between the terrain at their two ends.
6. **Placed assets.** Instanced props: the instancer `positions` carry `z = height(anchor)` (a prop on a bridge stands above
   the water level). Footprint assets (buildings, substations...): the floor is the highest terrain height along the
   outline, and a plinth (`plinth` in the spec, foundation walls from the floor down to the lowest height, built in
   the asset by `assetgen.plinth_parts`) hides the slope.
7. **Proxies and cameras.** The tile proxy ground, green and water are triangulated, split to 25 m edges and draped on
   the terrain (water flat at its level, +1.2 m); building boxes run from the lowest to the highest outline height.
   Cameras (`cameras.py`) fit their view to points above the terrain and look at the ground height under the target.

The `royal` area (`royal.ninja`, `scenes/royal/`, 2 x 2 km: Mont-Royal, the cemetery edge, Beaver Lake and the downtown slope
to McGill) is the test bench for slopes.

`examples/render_terrain.py` writes `build/terrain/terrain.usda` (5x5 tiles around the summit, 3x3 around Pointe-Saint-Charles,
colored by height) for `scad-city render`.
