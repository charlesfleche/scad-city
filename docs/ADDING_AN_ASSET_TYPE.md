# Adding an asset type

An *asset type* turns some OSM elements into 3D geometry: trees, lamps, churches, newspaper boxes...
It is one Python class. You describe (1) what to ask OpenStreetMap for, (2) which parameters
OSM may set (`city:<param>` attributes of the prim in `osm.usda`), (3) how to randomize the rest, and (4) how to build the mesh. The rest of
the pipeline (guide prim in osm.usda, selection, planning, ninja edges, variants, USD layers, contact sheet)
comes for free. A complete, tiny example is in `examples/scad-city-newsbox/`.

## Anatomy

```python
from scad_city.assets.base import AssetType, Param, Part
from scad_city.mesh import box, cylinder
from scad_city.palette import hex_color

class NewsBox(AssetType):
    name = "news_box"            # unique; used in USD (city:asset), file names, CLI
    layer = "street_furniture"   # scene layer (/World/tiles/<tile>/<layer>); types may share a layer
    kind = "instanced"           # "footprint" | "instanced" | "aggregate"
    geometry = "point"           # OSM geometry wanted: "point" | "line" | "polygon"
    variant_count = 3            # variants exposed in the USD `variant` variant set
    guide_color = "#2b6cb0"      # displayColor of its flat guide in osm.usda (humans only)
    guide_radius = 1.0           # point guides are a disc of this radius (m)
    variant_names = ["blue_cabinet", "red_cabinet", "orange_drum"]  # one readable name per variant
    params = [Param("height", float, 1.35, "Box height (m)", range=(1.2, 1.5)), ...]

    def overpass(self):  return ['node["vending"="newspapers"]']
    def match(self, tags): return tags.get("vending") == "newspapers"
    def build(self, params, variant, rng): ...   # -> list[Part]
```

| piece | what it does |
|---|---|
| `overpass()` | Overpass QL statements, **without** bbox or `;`. `scad-city download` queries *everything* in the bbox (`nwr`), so any new type is covered; the statements are only used for the filtered fallback query when the broad one fails. |
| `match(tags)` | Does an OSM element with these tags belong to this type? Types are tried in registry order and the **first match wins**: put specific types before generic ones (a church before a generic building). |
| `osm_params(tags)` | Optional. Params recorded on the prim (`city:<name>`, typed like the `Param`), read from OSM tags (e.g. `{"height": 12.0}` from `height=*` / `building:levels`). Only put what OSM actually knows here. |
| `to_guide(el, osm, proj)` | Turns the element into `Shape`s (kind, rings in local meters, params, OSM id), each written as one guide prim. The base class does this from `geometry` + `osm_params()`; override for special cases (e.g. one shape per way segment). |
| `generate(shapes_by_asset, seed)` | Optional, called by `import`. Invent extra shapes from the other types (the built-in lamps are spaced along roads, trees scattered in parks). They are written to `osm.usda` as `gen_<asset>_<hash>` prims (hash of `Shape.id`: keep ids stable and deterministic), so they can be deselected like OSM elements. |
| `variant_names` | One readable, identifier-like name per variant (`["round", "conifer_tall"]`): the USD variant set, contact-sheet labels and `select --set PRIM variant=NAME` use them. Missing/invalid -> `variant_0...`. |
| `randomize(osm_params, rng)` | Full parameter set. The default keeps the OSM / override values and draws the others from each `Param` (`choices`, else `range`, else `default`). Override for dependent params. |
| `build(params, variant, rng)` | **footprint / instanced**: returns `Part(build123d_shape, rgb)` centred on the origin, z up, ground at z=0. For footprint types `params["footprint"]` holds the ground rings (centred on their centroid). |
| `build_aggregate(shapes, params, variant, rng, extent, water)` + `sample(rng)` | **aggregate** types (road, ground...): one mesh from all shapes of the layer. `sample()` supplies fake shapes for contact sheets. |

`Param(name, type, default, help, choices=None, range=None, from_osm=False, placement=False)`:

- `from_osm=True` marks params that OSM (or you, in the selection layer: `city:<name>`) may set. Anything else is decided at
  plan time by randomization. (`from_svg` is the old spelling and still works.)
- `placement=True` marks per-instance placement params (`angle` in degrees, `scale`): the scene
  layer applies them as a transform on the instance prim, not inside the shared geometry.
- `range` is `(min, max)`, used by `random()`; `choices` wins over `range`.

### Kinds

- **instanced**: one shared *library* asset with `variant_count` variants, referenced by every
  point in the scene (`instanceable = true`). Switch a single prim's variant live in usdview.
- **footprint**: one asset *per OSM shape*; variants are alternative styles on the same
  footprint, so switching never moves the walls.
- **aggregate**: the whole layer is one mesh (variants optional).

## How OSM and the selection layer carry params

`scad-city import` writes `scenes/<area>/osm.usda` and one `osm/<tile>.usdc` per 1 km tile; an element sits under
`/World/tiles/<tile>/<layer>/` (the tile that holds it), in tile-local meters. A point element looks like:

```usda
def Xform "node_123" (customData = {dictionary scad_city = {dictionary tags = {string vending = "newspapers"}}})
{
    custom token city:asset = "news_box"
    custom string city:osmId = "node/123"
    custom double city:angle = 90
    double3 xformOp:translate = (12.5, 40, 0)      # tile-local
    def Mesh "guide" { uniform token purpose = "guide" ... }     # flat disc
}
```

`city:asset` selects the type, `city:osmId` is the stable id (random streams are seeded from it,
so the same element always gets the same look), and every `city:<name>` attribute is one param
OSM knows. Anything missing is randomized by `plan`. Polygons carry `city:outline` (+ `city:holes`),
lines `city:centerline`. Override or add params in the selection layer
(`scad-city select --area A --set node_123 angle=45`, or `over "node_123" { custom double city:angle = 45 }`),
deactivate elements with `active = false`, or draw new prims by hand. Keep the data small: put
*only* what OSM knows (height, levels, kind), never random decisions. `city:variant = "name"` forces a variant.

## Where generated geometry goes

`plan` reads the active prims and writes, per tile, `build/<area>/scene/tiles/<tile>.usda`
authoring on the **same prim paths**: `<osm prim>/render` references the asset (instanced types:
`instanceable`, `angle`/`scale` params as rotate/scale ops, variant selected by name; footprint types:
translate to the footprint centroid, tile-local). Aggregate types put one `/World/tiles/<tile>/<layer>/render` under their
layer in every tile they touch (one aggregate type per layer); `plan` clips their shapes to the tile, and the builder must clip
its geometry to `extent` (the tile) so the seams close. Set `tile_clip = False` on a type whose shapes must not be cut (spans
between poles). The guide stays purpose `guide` (hidden); `render` is purpose `render` (inherited from the layer prim; the
tile `proxy` is purpose `proxy`).

## Iterating with contact sheets

```sh
uv run scad-city assets describe news_box                  # params and ranges as the CLI sees them
uv run scad-city sheet news_box -n 12 --seed 0 --png build/sheets/news_box.png
uv run scad-city sheet news_box -n 12 --seed 1 --png ...   # another random draw: look for ugly corner cases
uv run scad-city sheet news_box -p height=1.5              # force a param on every sample
uv run scad-city sheet --update build/sheets/news_box.usda -p width=0.6 --png ...   # tweak the same sheet
uv run scad-city generate news_box --seed 3 -o /tmp/p.usda # one standalone asset (prints triangles)
```

A sheet shows randomized samples in a grid (footprint types: every variant on several sample
footprints). Its parameters (type, n, seed, overrides) are stored in the file, which is what
`--update` and `scad-city regen` read back. The PNG needs `usdrecord` (see the README); without
it you still get the `.usda` to open in usdview. Building a type module also works as a
script: `python -m scad_city.assets.tree --param height=9 --seed 3 -o out.usda` (add the
`if __name__ == "__main__": script_main(MyType())` footer).

Two hooks for types that depend on OSM context: `default_variant(osm_params, rng)` picks the variant `plan` uses when no
`city:variant` forces one (default: random; `building_tower` follows the occupancy), and a footprint type whose `match()`
cannot see the area (tags only) may decide in `to_guide` and hand a small element back to another type by returning shapes
whose `asset` is that type's name (`building_large` does this below 8 000 m2).

## Registering

**Built-in** (lives in this repository): put the class in `src/scad_city/assets/my_type.py` and
add `("my_type", "MyType")` to `BUILTIN` in `src/scad_city/registry.py`. The order of that list
is the OSM matching priority.

**Plugin** (separate package, nothing to change here): declare an entry point in your
`pyproject.toml`; the target may be the class or an instance:

```toml
[project.entry-points."scad_city.assets"]
news_box = "scad_city_newsbox.news_box:NewsBox"
```

and run scad-city with the package installed alongside it:
`uv run --with ./examples/scad-city-newsbox scad-city assets list`. Plugin types are appended after
the built-ins (so built-ins win ties) and are picked up by `import`, `plan`, `sheet` and the
ninja build alike. Re-run `scad-city import --area NAME` (no download needed) so osm.usda contains the new prims.

## Triangle budget tips

Target: a few hundred triangles per tree/lamp, 200-2000 per building, < 300k for the whole test
block (`scad-city stats build/psc/scene/scene.usda`). Tessellation tolerance is coarse on purpose.

- Prefer boxes and few-sided cylinders; round things with `tolerance`/`angular` on the class
  (larger = fewer triangles; trees use 0.5 / 1.2).
- Per-vertex colors replace textures: split a model into `Part`s by color, not by detail.
- Detail is cheap on instanced types (shared by hundreds of prims) and expensive on footprint
  types: keep per-building detail proportional to the facade length.
- Check the number: `scad-city generate` and `scad-city sheet` print triangle totals; tests in
  `tests/test_assets.py` fail when a variant exceeds a (generous) triangle cap.
- Avoid boolean operations in build123d on large solids (slow); build from primitives and
  fuse only small details.

## Finding new objects to model: `scad-city analyze`

`scad-city download` caches every OSM element of the area (`build/osm/<area>.json`, with the query and counts in
`<area>.meta.json`). `scad-city analyze --area NAME [--json out.json] [--top N]` reads that cache and, for each
tagged element, finds the first registered type whose `match()` accepts it. It prints how many elements each type
handles, then the **unhandled** ones grouped by main tag (`amenity=vending_machine`, `highway=crossing`...),
biggest group first, with the geometry kinds (node / way / area / relation), the other frequent tag keys,
the lat/lon range and sample ids with their tags. Workflow: analyze, pick a group worth modeling, write an
`AssetType` whose `match()` takes it (put it before any type that would swallow it), `scad-city sheet` to look at it,
then `scad-city import --area NAME` and re-run `analyze` (the group should disappear). The group
`(only descriptive tags)` holds elements that only have names, addresses or `created_by`.

## Props from OSM nodes: `assets/props.py`

Most small objects (signals, crossings, shop signs, fountains...) subclass `Prop`: an instanced point type
with a tag table (`TAGS = {"amenity": {"telephone"}}`) that also handles ways/areas by their centroid, a
`variant_for(tags)` hook (named variant from OSM tags) and a `facing(el, osm, proj, x, y)` hook. `to_guide`
may also read the OSM context while the osm layer is built: `nearest_line(road_index(osm, proj), x, y)`
(street direction / width), `rail_index`, `node_way_dirs` (ways through a node, with their direction),
`facade(osm, proj, x, y)` (nearest building wall + outward normal, party walls skipped). Examples:
`traffic.py` (signals moved to the corner), `shops.py` (signs on facades + generated terraces),
`rail_props.py`, `powergrid.py` (pylons + wires attached to the same `attach_points`).
Whatever is decided from OSM geometry goes into `Shape.params` (`angle`, `scale`, `variant`) so the
selection layer can still override it.

## Objects that are not in OSM (cars, people, animals...)

`match()` returns False and `generate()` invents the shapes, each with `params["variant"] = "<variant name>"` (a named variant,
written as `city:variant`): instanced libraries share their parameters, so colors and poses are variants. `assets/life_util.py`
gives a `context(shapes_by_asset, seed)` shared by `car`, `truck`, `person`, `squirrel`, `cat` (street lines, junctions, buildings,
parks, an oriented-box collision grid) and modeling helpers (`yz_prism`, `Scaled`). Register such types at the end of `BUILTIN`
so they see the shapes generated by the others. See `assets/vehicles.py` and `assets/creatures.py`.

## Hand-placed landmarks and the placement layer

Not everything comes from OSM. `scenes/placements.usda` is one committed, hand-editable text layer shared by every area. It is the
strongest layer of the composed scene (`guide.read_scene` puts it in the session layer; the final `scene.usda` lists it first), and it holds

- **hand-placed objects**: `/World/tiles/<tile>/landmarks/<name>` with `city:asset`, `city:variant`, `city:angle` (heading, deg; the
  front of an asset looks to +Y), `city:scale`, `xformOp:translate` (tile-local; z = 0 means *on the terrain*, `city:z` forces an absolute height)
  and `customData scad_city:lat/lon`;
- **overs on OSM prims**: `active = false` to remove a building a landmark replaces, `city:asset = "landmark_peck"` to swap its type
  (the footprint stays the OSM one), `city:height = 30` to correct a height. Nothing is deleted; remove the over and the OSM building is back.

```sh
uv run scad-city place add landmark_cross --name mont_royal_cross --lat 45.50884 --lon -73.58790 --variant lit_purple
uv run scad-city place over way_233740289 --area mileend --asset landmark_peck     # hero building replaces the OSM one
uv run scad-city place along landmark_rainbow_balls --name village_balls --street "Rue Sainte-Catherine Est" \
    --start 45.5148,-73.5595 --end 45.5224,-73.5524 --spacing 20 --variants pink,red,orange,yellow,green,blue,violet,stripes
uv run scad-city place --list
```

A landmark is an `AssetType` with `kind = "instanced"` and `unique = True` (see `assets/landmarks.py`): the planner writes ONE `render`
prim under each placement prim (not a PointInstancer), builds its library once per area with named variants, and gives it a close-up camera
`/World/cameras/lm_<name>` from the class attribute `view = (distance, elevation, target height, focal)` (+ `view_az`, `view_one`).
Parts of a model that glow at night go in `m.lit` with any color (the lit mesh is emissive with its own vertex color).
Placements in tiles an area does not build are ignored, so every area picks up the landmarks inside its tiles.

A **third-party file** can be composed in without conversion: the `garden_gnome` type (`gnome.py`) writes a library whose payload is a
`references = @…/third-party/garden_gnome_4k.obj@</default_mesh_0>` plus an `over` that only authors colors. The OBJ is read by USD's
`usdObj` file-format plugin (`render.py` puts `$USD_ROOT/share/usd/examples/plugin/usdObj/resources` on `PXR_PLUGINPATH_NAME`; export it
yourself for `usdview`). The pip `usd-core` of the Python steps cannot read OBJ: the reference stays unresolved there, with a warning.

The small landmark areas (`oldport`, `village`, `mileend`, `parkave`; the cross and the gnome are in `royal`) are made by
`uv run python scripts/make_landmark_areas.py`, which imports the island tiles of `build/osm/montreal/`; their `osm/` folders are git-ignored.
