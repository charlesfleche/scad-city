# scad-city

A procedural toy-diorama city, built from OpenStreetMap and delivered as an [OpenUSD](https://openusd.org) scene.

![A residential street of Pointe-Saint-Charles: brick triplexes with outside staircases, trees, cars, people, poles and wires](docs/images/hero-street.png)

*A street in the north of Pointe-Saint-Charles, Montreal, rendered from the generated USD scene with `usdrecord` (Storm).
Everything in this picture comes from OpenStreetMap tags plus seeded procedural generators: no hand-modelled assets,
no textures, vertex colors only.*

## What this is

`scad-city` downloads the OpenStreetMap data of a bounding box and turns it into a small 3D city: chunky buildings
with windows, cornices and outside staircases, scalloped trees, roads with zebra crossings, utility poles with sagging
wires, parked cars, pedestrians, cats. The target look is a toy diorama, **inspired by** the diorama style of the
game *The Legend of Zelda: Echoes of Wisdom* (see [`docs/MOODBOARD.md`](docs/MOODBOARD.md)). No game assets are used.

The test area is the north of Pointe-Saint-Charles, a Montreal neighbourhood between the Lachine Canal and the CN
railway: row-house streets, a church, the Nordelec building, big industrial sheds, a canal.

![The test block seen from the south-east: the canal, the Nordelec building, residential streets, industrial sheds](docs/images/psc-overview.png)

## Why it is interesting

- **The scene is edited, not regenerated blindly.** The OSM import is one USD layer, your choices are another
  (a *selection layer*), and the geometry is built from the two. Deactivate a building, change its height, add a
  hand-made prim: one line of USD, and only what changed is rebuilt.
- **Live variants.** Every asset carries a USD variant set with named variants (`conifer_tall`, `taxi`, `red_arched`...).
  Switch one in `usdview` and the geometry changes immediately.
- **Self-describing files.** Generated layers store the command and parameters that made them, so a file can rebuild
  itself (`scad-city regen`).
- **Incremental builds** through a [ninja](https://ninja-build.org) graph generated per scene: one node per asset.
- **Extensible.** An asset type is one Python class; external packages add types through an entry point.
- **Scales.** The same pipeline builds the 3-block test area and the whole neighbourhood (about 3,500 houses, 9,000
  trees).

![The whole of north Pointe-Saint-Charles, canal to railway, seen from above](docs/images/psc-full-top.png)

## Gallery

| | |
|---|---|
| ![A park with a playground, brick buildings, a street with poles, wires and cars](docs/images/psc-park-church.png) | ![A residential street, close view, with crosswalks, lamps and trees](docs/images/psc-street.png) |
| Park, playground, brick buildings, utility poles and wires. | Triplexes with balconies and stairs, street lamps, crossings, a stop sign. |

Contact sheets (`scad-city sheet TYPE`) show random draws of one asset type side by side, used to design each type:

| | |
|---|---|
| ![Residential buildings](docs/images/sheet-residential.png) | ![Churches and civic buildings](docs/images/sheet-civic.png) |
| `building_residential` | `building_civic`: church variants |
| ![Trees](docs/images/sheet-trees.png) | ![Post boxes](docs/images/sheet-post-boxes.png) |
| `tree`: round, birch, conifer, autumn maple | `post_box`: street furniture, three named variants |
| ![Cats](docs/images/sheet-cats.png) | |
| `cat`: six named poses and colors | |

The scene also has an animated sun that follows the real solar path of the area. Eight frames between sunrise and
sunset on the summer solstice:

![Eight frames of the scene from 05:05 (pink dawn) to 20:46 (orange sunset)](docs/images/psc-sun-strip.png)

## How it works

```mermaid
flowchart TD
    A["download<br/>Overpass bbox -> build/osm/AREA.json"] --> B["import<br/>scenes/AREA/osm.usd[ac]<br/>one prim per OSM element, flat guide polygons,<br/>plus generated trees, poles, cars, people..."]
    B --> C["select<br/>scenes/AREA/scene.usda (selection layer)<br/>deactivate / override params / add prims / keep-polygon"]
    C --> D["plan<br/>compose layers, randomize params,<br/>write params/**.json + build/AREA/scene.ninja"]
    D --> E["build123d assets<br/>one parametric model per footprint,<br/>one shared library per instanced type"]
    E --> F["tessellate<br/>.vN.usdc payload per variant<br/>+ interface .usda with the variant set"]
    F --> G["layers per asset type<br/>ground, roads, residential, vehicles ...<br/>(overs adding &lt;prim&gt;/render)"]
    G --> H["scene<br/>sublayer stack + cameras + lights"]
    H --> I["usdrecord<br/>renders, contact sheets,<br/>sun animation"]
    C -. "hand edits in a text editor<br/>or usdview" .-> C
```

1. **download** caches all raw OSM data of a bounding box (Overpass). Nothing is downloaded twice.
2. **import** writes the *OSM layer*: one prim per OSM element with its `city:` parameters and a flat, hidden `guide`
   polygon so you can see the map in `usdview`. It also invents what OSM does not have (poles, parked cars, trees along
   streets, backyards), with a fixed seed.
3. **select** writes the *selection layer*, the committed source of truth: which prims are active, parameter
   overrides, hand-added prims, and the boundary of the diorama.
4. **plan** composes both layers, draws random parameters and writes a ninja file with one rule per asset.
5. **build** runs [build123d](https://github.com/gumyr/build123d) to model each asset, tessellates every variant to a
   `.usdc` payload, and writes one scene layer per asset type, then the scene root.
6. **render** uses `usdrecord` for the PNGs, the contact sheets and the sun animation.

No generated geometry is committed: everything under `build/` can be deleted and rebuilt.
Details: [`docs/DESIGN.md`](docs/DESIGN.md).

## The USD, concretely

The snippets below are trimmed (`...`) from real generated files of the `psc` area.

### 1. The OSM layer: every element is a prim with a guide

`scenes/psc/osm.usdc` (binary above 20 MB, `osm.usda` for small areas), produced by `import` and never edited by hand.
The Nordelec building as imported, before any selection:

```usda
over "World" {
    over "industrial" {
        def Xform "rel_5182708" (
            customData = { dictionary scad_city = { dictionary tags = {
                string building = "office"
                string "building:levels" = "4"
                string name = "Le Nordelec"
                string "name:en" = "Northern Electric Building"
            } } }
        )
        {
            custom token city:asset = "building_industrial"      # which generator builds it
            custom string city:osmId = "relation/5182708"
            custom double city:height = 12.8                      # parameters OSM knows
            custom int city:levels = 4
            custom point3f[] city:outline = [(-20.675, -157.63, 0), (-125.279, -36.694, 0), ...]

            def Mesh "guide" {                                    # flat polygon, hidden by default
                point3f[] points = [(-20.675, -157.63, 0.16), ...]
                uniform token purpose = "guide"
                ...
            }
        }
    }
}
```

Coordinates are meters, Z-up, around the area origin. The OSM tags are kept in `customData`, so the data is never lost
and the generators can be improved later. Turn on *Display > Display Purposes > Guide* in `usdview` to see the flat map.

### 2. The selection layer: your decisions, non-destructive

`scenes/psc/scene.usda` is the only layer you edit (by hand or with `scad-city select`). It sublayers the OSM layer
and only adds opinions on top, so re-importing never loses your work.

```usda
#usda 1.0
( subLayers = [ @./osm.usdc@ ]  defaultPrim = "World"  upAxis = "Z" ... )

over "World" {
    over "ground" {
        over "way_47175212" ( active = false
                              customData = { string selectedBy = "keep-polygon" } ) {}   # outside the polygon
        ...
    }
    over "industrial" {
        over "rel_5182708" {                       # Nordelec: OSM says 4 levels, the real building has 8
            custom double city:height = 33.6
            custom int city:levels = 8
        }
        def Xform "allez_up_silo_1" {              # not in OSM: hand-added
            custom token city:asset = "silo"
            custom double city:height = 38
            custom point3f[] city:outline = [(108.665, 230.527, 0), ...]
            ...
        }
        ...
    }
    def Xform "boundary" {                         # the diorama slab and the clip polygon of roads, water, rails
        custom token city:asset = "boundary"
        custom point3f[] city:outline = [(-335.221, -266.868, 0), (-335.221, 222.39, 0), ...]
        ...
    }
}
```

`active = false` removes a prim and its generated geometry. The `selectedBy` tag tells `select --keep-polygon`
which deactivations it owns, so manual choices survive a new polygon.

### 3. The scene: a sublayer stack

`build/psc/scene/scene.usda` is assembled by `scad-city scene`. Generated layers are strongest, the selection layer
(and through it the OSM layer) is weakest:

```usda
#usda 1.0
(
    subLayers = [
        @./layers/ground.usda@,
        @./layers/water.usda@,
        @./layers/roads.usda@,
        ...
        @./layers/residential.usda@,
        @./layers/vegetation.usda@,
        @./layers/vehicles.usda@,
        @./layers/people.usda@,
        @./layers/critters.usda@,
        @../../../scenes/psc/scene.usda@
    ]
    upAxis = "Z"
)
def Xform "World" { def Scope "cameras" { ... } def "lights" { def DistantLight "sun" ... } ... }
```

One layer per asset type: mute `vehicles.usda` and the cars are gone, replace `roads.usda` and only roads change.

### 4. An asset interface with a variant set

`build/psc/assets/building_industrial/rel_5182708.usda` is the interface of one building. It holds no geometry, only
a `variant` variant set whose variants payload the tessellated meshes, and the metadata to regenerate it:

```usda
def Xform "rel_5182708" (
    customData = { dictionary scad_city = {
        string type = "building_industrial"
        string kind = "footprint"
        dictionary params = { double height = 33.6  int levels = 8  string style = "auto" ... }
        int seed = 0
        string command = '["asset", "build/psc/params/building_industrial/rel_5182708.json", ...]'
    } }
    kind = "component"
    variants = { string variant = "brick_mill_heritage" }
    prepend variantSets = "variant"
)
{
    variantSet "variant" = {
        "brick_mill_heritage" {
            def Xform "geo" (
                customData = { dictionary scad_city = { int index = 0  int triangles = 17792 ... } }
                prepend payload = @./rel_5182708.v0.usdc@
            ) {}
        }
        "brick_warehouse_water_tank" { ... payload = @./rel_5182708.v3.usdc@ }
        "modern_shed_loading_docks"  { ... payload = @./rel_5182708.v2.usdc@ }
        "sawtooth_works"             { ... payload = @./rel_5182708.v1.usdc@ }   # listed alphabetically; payload index = variant index
    }
}
```

Payloads keep the scene light to open (unload what you do not look at). Variants of a building share the same
ground footprint, so switching never moves the walls. Because the parameters are stored, `scad-city regen FILE` can
rebuild the file without the ninja graph.

### 5. A render prim: a reference plus a variant choice

The scene layers add a `render` child under each OSM prim. For the Nordelec (in `build/psc/scene/layers/industrial.usda`)
and for a tree from the shared, instanced library (`layers/vegetation.usda`):

```usda
over "rel_5182708" {
    def Xform "render" (
        add references = @../../assets/building_industrial/rel_5182708.usda@
        variants = { string variant = "modern_shed_loading_docks" }     # choice made at plan time
    ) {
        double3 xformOp:translate = (-21.592, -52.874, 0)
        ...
    }
}

over "node_2401023344" {
    def Xform "render" (
        instanceable = true                                              # 6,000 trees share one prototype
        add references = @../../assets/tree/tree.usda@
        variants = { string variant = "round_large" }
        customData = { dictionary scad_city = { dictionary params = { double angle = 157.53  double scale = 0.9 ... } } }
    ) {
        double xformOp:rotateZ = 157.53
        float3 xformOp:scale = (0.9, 0.9, 0.9)
        ...
    }
}
```

Instancing keeps the memory and triangle cost of trees, cars and street furniture flat. You can force a variant
from the selection layer (`select --set node_10 variant=conifer_tall`), which becomes `city:variant` on the OSM prim.

### 6. The sun: time samples on the lights

`scad-city sun` writes `build/psc/scene/sun.usda`, an `over` on the scene's lights with one sample per frame
(1,800 frames, 60 fps, real sunrise to sunset on 2026-06-21 at the area's latitude):

```usda
over "World" { over "lights" {
    over "sun" {
        color3f inputs:color.timeSamples = {
            0:   (1, 0.4276327, 0),                  # sunrise: deep orange
            900: (1, 0.9354948, 0.8786047),          # solar noon: warm white
            1799: (1, 0.4276327, 0),                 # sunset
            ...
        }
        float inputs:intensity.timeSamples = { 0: 0.96, ..., 900: 3.1572638, ... }
        float3 xformOp:rotateXYZ.timeSamples = {
            0:   (89.6, 0, 125.60445),               # low in the north-east
            900: (22.047373, 0, -0.15706615),        # high in the south
            1799: (89.6, 0, -125.60185),             # low in the north-west
            ...
        }
    }
    over "sky" { ... }                               # the dome light turns pink, blue-white, pink
} }
```

`build/psc/scene/scene_animated.usda` is the root to open: it sublayers `sun.usda` over `scene.usda` and carries the
time metadata. `scene.usda` is untouched, so the static scene still works.

## Quick start

Requirements: [`uv`](https://docs.astral.sh/uv/). `uvx ninja` runs ninja without installing it. To render PNGs you also
need an OpenUSD build that has `usdrecord`: set `usd_root = "/path/to/OpenUSD"` in `.scad-city.local.toml`
(git-ignored) or the `SCAD_CITY_USD_ROOT` environment variable. Without it rendering is skipped with a warning and
everything else still builds. Python dependencies (`build123d`, `shapely`, `usd-core`...) are installed by `uv sync`.

```sh
git clone https://github.com/charlesfleche/scad-city && cd scad-city

# The committed selection of the test block is in scenes/psc/. Build it:
uvx ninja
```

`uvx ninja` runs `uv sync`, `scad-city plan`, then one build step per asset, layer, contact sheet and render. Results,
in `build/psc/`: `scene/scene.usda` (open it in `usdview`), `renders/scene.png`, `renders/scene_top.png`,
`renders/scene_close.png`, `renders/scene_close_street.png`, `renders/sun_strip.png`, `renders/selection.png`,
`sheets/<type>.png`, `stats.txt`. Run it again after any change: only what changed is rebuilt.

The raw OSM cache `build/osm/` is not committed. To use the committed scenes you need it only to re-import;
`scad-city download` (below) fetches it again.

The selection layer view: selected prims in full color, deactivated ones faded, the red outline is `/World/boundary`.

![The selection layer seen from above: selected prims in color, the rest faded grey, a red boundary polygon](docs/images/psc-selection.png)

### Start from your own area

```sh
# 1. Download the OSM data of a bounding box (south,west,north,east); cached in build/osm/psc.json
uv run scad-city download --area psc --bbox 45.4812,-73.5695,45.4888,-73.5555
# 2. Build scenes/psc/osm.usda: guide polygons + generated trees, poles, cars, people
uv run scad-city import --area psc
# 3. Select what to build: everything outside the polygon is deactivated (scenes/psc/scene.usda)
uv run scad-city select --area psc \
  --keep-polygon "45.4826,-73.5668 45.4870,-73.5668 45.4878,-73.5600 45.4860,-73.5578 45.4826,-73.5590"
# 4. Build
uvx ninja
```

For another area name `NAME`, run the same commands with `--area NAME`, then `uvx ninja -f build/NAME/scene.ninja`
after `uv run scad-city plan scenes/NAME/scene.usda`, or copy `full.ninja` (it only sets `area = NAME`).

### The whole neighbourhood

The polygon follows the north wall of the Lachine Canal (the water is part of the diorama), the CN railway and Autoroute 15. Expect about 3,500 residential
buildings, 9,000 trees and 4,500 road segments: a big build. Check the triangle budget afterwards with
`uv run scad-city stats build/psc-full/scene/scene.usda`.

```sh
uv run scad-city download --area psc-full --bbox 45.4745,-73.5760,45.4925,-73.5440   # ~36 MB cache, about a minute
uv run scad-city import --area psc-full      # -> scenes/psc-full/osm.usdc

uv run scad-city select --area psc-full --keep-polygon "45.47676,-73.57742 45.48416,-73.56845 45.48507,-73.56709 45.48535,-73.56637 45.48700,-73.56359 45.48729,-73.56394 45.48798,-73.56270 45.48822,-73.56168 45.49135,-73.55594 45.49105,-73.55532 45.49067,-73.55496 45.49031,-73.55480 45.48929,-73.55505 45.49056,-73.55675 45.48710,-73.55640 45.48440,-73.55670 45.48230,-73.55790 45.48060,-73.56020 45.47720,-73.56600 45.47630,-73.57010 45.47590,-73.57550 45.47621,-73.57550 45.47650,-73.57686 45.47597,-73.57742"

uvx ninja -f full.ninja                      # -> build/psc-full/
```

### Edit the selection

```sh
uv run scad-city select --area psc --deactivate way_47175603       # prim name, OSM id (way/123) or full path
uv run scad-city select --area psc --activate way_47175603         # undo
uv run scad-city select --area psc --set rel_5182708 levels=8 --set rel_5182708 height=33.6
uv run scad-city select --area psc --set node_10 variant=conifer_tall
uvx ninja                                                           # rebuilds only what changed
```

Or edit `scenes/psc/scene.usda` in a text editor, or deactivate prims in `usdview` and save the edit target. More in
[`docs/REFERENCE.md`](docs/REFERENCE.md#selecting-by-hand-non-destructive).

### Switch a variant live

In `usdview`, select a tree's `render` prim (for example `/World/vegetation/node_2401023344/render`) and change its
`variant` variant set in the Metadata/Composition panel. From Python, with the `usd-core` that `uv` installed:

```python
from pxr import Usd
stage = Usd.Stage.Open("build/psc/scene/scene.usda")
vs = stage.GetPrimAtPath("/World/vegetation/node_2401023344/render").GetVariantSets().GetVariantSet("variant")
print(vs.GetVariantNames()); vs.SetVariantSelection("conifer_tall")   # session layer only; stage.Export(...) to keep it
```

To make a choice permanent and rebuild-proof, use `select --set PRIM variant=NAME`: it is stored in the selection layer.

## Add an asset type

An asset type is a Python class with typed parameters (`Param`), a `build123d` model function and a list of named
variants. Built-in types live in `src/scad_city/assets/`; external packages register theirs through the
`scad_city.assets` entry point group, no fork needed.

- Guide: [`docs/ADDING_AN_ASSET_TYPE.md`](docs/ADDING_AN_ASSET_TYPE.md) (anatomy, OSM parameters, contact-sheet loop,
  registration, triangle budget, objects that are not in OSM).
- Working plugin: [`examples/scad-city-newsbox`](examples/scad-city-newsbox) (a newspaper box).

```sh
uv run --with ./examples/scad-city-newsbox scad-city assets list
uv run --with ./examples/scad-city-newsbox scad-city sheet news_box -n 4 -o build/dev-plugin/news_box.usda --png build/dev-plugin/news_box.png
uv run scad-city analyze --area psc      # which OSM objects no type handles yet: ideas for the next type
```

The development loop is `scad-city sheet TYPE -n 12 --seed 1 --png x.png`, look, tweak, `sheet --update x.usda -p height=11`.

## Documentation

| file | content |
|---|---|
| [`docs/REFERENCE.md`](docs/REFERENCE.md) | all commands, selecting by hand, hand-added prims, the list of props and life types with their variants, animated sun details, USD layout |
| [`docs/DESIGN.md`](docs/DESIGN.md) | pipeline, non-destructive workflow, asset plugin interface, triangle budget |
| [`docs/ADDING_AN_ASSET_TYPE.md`](docs/ADDING_AN_ASSET_TYPE.md) | write your own asset type or plugin |
| [`docs/MOODBOARD.md`](docs/MOODBOARD.md) | the visual style and how it is translated to Pointe-Saint-Charles data |

`scad-city --help` lists the commands; each has its own `--help`. Offline tests: `uv run pytest`.

## Limitations / known gaps

- **Shadows:** the scene has a shadow-casting sun, but `usdrecord` (Storm) does not render those shadows, so the PNGs
  are unshadowed.
- **Corner buildings** get dressed windows and wrapping shopfronts on their second street side, but doors and outside stairs stay on the main front; industrial and civic buildings have one street front.
- **Service drops** go to the nearest building facade within 25 m of a pole, one per building: no drops across
  back lanes to the far row, and `select --deactivate <pole>` does not remove the pole's drops.
- **Cats and people are ground-level only** (placed as points, no height): none on balconies, roofs or fences.
- **Data accuracy is OSM's.** Missing levels, heights, names or whole buildings show up as such; generated props
  (poles, parked cars, trees, backyards) are plausible, not surveyed.
- Builds of the full area are large; the 1,800 sun frames are not rendered by default.

## Credits and licenses

- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the
  [ODbL](https://opendatacommons.org/licenses/odbl/). Anything derived from the data (the `osm.usd*` layers and the
  scenes built from them) carries the same attribution.
- Built with [OpenUSD](https://openusd.org) (`pxr`, `usdrecord`, `usdview`), [build123d](https://github.com/gumyr/build123d),
  [shapely](https://shapely.readthedocs.io), [uv](https://docs.astral.sh/uv/) and [ninja](https://ninja-build.org).
- The visual style is *inspired by* the diorama look of *The Legend of Zelda: Echoes of Wisdom*. No game assets, models,
  textures or screenshots are used or distributed in this repository; all renders here are of our own generated scenes.
