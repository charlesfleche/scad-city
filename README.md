# scad-city

**Presentation:** [charlesfleche.github.io/scad-city/presentation](https://charlesfleche.github.io/scad-city/presentation/) (in the repo: [`presentation/index.html`](presentation/index.html), a self-contained slide deck, no build step).

A procedural toy-diorama city, built from OpenStreetMap and delivered as an [OpenUSD](https://openusd.org) scene.

![A residential street of Pointe-Saint-Charles: brick triplexes with outside staircases, trees, cars, people, poles and wires](docs/images/hero-street.png)

*A street in the north of Pointe-Saint-Charles, Montreal, rendered from the generated USD scene with `usdrecord` (Storm).
Everything in this picture comes from OpenStreetMap tags plus seeded procedural generators: no hand-modelled assets,
no textures, vertex colors only (plus one emissive material for lit windows).*

## What this is

`scad-city` downloads the OpenStreetMap data of a bounding box and turns it into a small 3D city: chunky buildings
with windows, cornices and outside staircases, scalloped trees, roads with zebra crossings, utility poles with sagging
wires, parked cars, pedestrians, cats, and boats and ducks on the canal. The target look is a toy diorama, **inspired by** the diorama style of the
game *The Legend of Zelda: Echoes of Wisdom* (see [`docs/MOODBOARD.md`](docs/MOODBOARD.md)). No game assets are used.

The test area is the north of Pointe-Saint-Charles, a Montreal neighbourhood between the Lachine Canal and the CN
railway: row-house streets, a church, the Nordelec building, big industrial sheds, a canal.
The test block is about 1.1 million triangles; the whole neighbourhood is about 4.5 million.

![The test block seen from the south-east: the canal, the Nordelec building, residential streets, industrial sheds](docs/images/psc-overview.png)

## The island

The same pipeline builds **the whole island of Montreal**: one area, `montreal`, 523 km² with the river around it
(Île des Sœurs, Sainte-Hélène and Notre-Dame included; Laval and the South Shore cut away by the OSM outline of the island,
`scenes/montreal/island.geojson`), 603 land tiles of 1 km. The island at a glance is built from the **tile proxies**
(extruded footprints, terrain, water and green polygons, 10.2 M triangles, 12 s to render); the relief is exaggerated 6 times here so that Mont-Royal shows:

![The island of Montreal from the tile proxies: Mont-Royal, the downtown towers, the river, Île des Sœurs, the Lachine canal](docs/images/island-proxy.png)

![The same from above](docs/images/island-proxy-top.png)

The full detail is built for a few **showcase** tiles (`scenes/montreal/showcase.txt`, 29 tiles, 96 M triangles with the gardens and trees);
each block is cut out of the island and rendered as a diorama, with the landmarks of `scenes/placements.usda` in place:

| | |
|---|---|
| ![Old Montreal, the Old Port and the Five Roses sign](docs/images/diorama-oldmtl.png) | ![Downtown, Mont-Royal, the cross and the gnome](docs/images/diorama-downtown.png) |
| **Old Montreal and the Old Port**: Silo No. 5, the Farine Five Roses sign, the Lachine canal mouth (4 tiles). | **Downtown and Mont-Royal**: the towers, the cross and the gnome on the mountain (6 tiles). |
| ![The Plateau and Mile End](docs/images/diorama-plateau.png) | ![The Village and the Jacques-Cartier bridge](docs/images/diorama-village.png) |
| **The Plateau and Mile End**: the Peck building with the Ubisoft sign, the Cartier monument at the Tam-Tams (6 tiles). | **The Village**: the rainbow balls over Sainte-Catherine Est, Berri to Papineau, and the Jacques-Cartier bridge (4 tiles). |
| ![Pointe-Saint-Charles: Nordelec, Bâtiment 7 and the Lachine canal](docs/images/diorama-psc.png) | ![Olympic Park](docs/images/diorama-olympic.png) |
| **Pointe-Saint-Charles**: the Lachine canal and its basin, Nordelec (the big grey roof by the canal, centre), Bâtiment 7 (the long brick building by the CN yards, right) and the triplexes between (4 tiles). | **Olympic Park**: the stadium and its tower, the Botanical Garden and the golf (4 tiles). |

What it costs, measured on a shared 12-core machine (`docs/DESIGN.md#the-whole-island-montreal`):

| step | time | memory |
|---|---|---|
| `import` the 1,435 OSM tiles (per-tile parallel) | 130 min | 3.8 GB of layers |
| `select --keep-polygon` the island outline | 5 min | 2.7 GB |
| `plan` (29 tiles in full, 43 as context, 531 as proxy) | 22 min | 7.3 GB |
| open the scene (`Usd.Stage.LoadNone`): 80 k prims | 6-9 s | 1.0-1.3 GB |
| load one showcase tile | 0.1-0.2 s | +0.1 GB |
| hierarchy + proxies (603 tile layers) | 2 min | |
| build the 29 showcase tiles (3,217 ninja edges, `-j 12`) | 57 min | |
| a diorama (render of one block, 2000 px) | 30 s | |

```sh
# once: import the island tiles (build/osm/montreal/*.json, see `scad-city extract`), then the outline of the island
uv run scad-city import --area montreal
uv run scad-city select --area montreal --keep-polygon "$(python -c "import json;print(' '.join(f'{y},{x}' for x,y in json.load(open('scenes/montreal/island.geojson'))['geometry']['coordinates'][0][:-1]))")"

uvx ninja -f montreal.ninja                 # the hierarchy, the proxies, the overview renders and the showcase tiles
uvx ninja -f build/montreal/scene.ninja tile_t_ep00_np00 tile_t_ep00_np01   # one block: the tiles you name (put them in showcase.txt first, then `plan` again)
uvx ninja -f montreal.ninja tiles           # every tile with all its assets: days of CPU, opt-in
uv run python scripts/diorama.py --list     # the diorama blocks; `scripts/diorama.py downtown` renders one (also --tiles a,b,c --az --el)
uv run python scripts/overview.py island-proxy   # the whole island from the proxies
```

### The island in numbers

Measured on the built `montreal` area (`build/montreal/scene.usda`), 2026-12-21.

| | |
|---|---|
| Area | 523 km² inside the island outline (Île de Montréal, Île des Sœurs, Sainte-Hélène, Notre-Dame, Île Bizard) |
| Tile grid | 1,435 tiles of 1 km × 1 km over the island's bounding box; **603** tiles inside the outline |
| Level of detail | **29** showcase tiles in full detail, 43 read as context, 531 as proxies only |
| OpenStreetMap input | 7.0 M nodes, 1.17 M ways, 2,283 relations: 556 k buildings, 432 k roads and paths (1.9 GB of per-tile JSON) |
| OSM layers | 1,395 tile layers, 983 MB of `.usdc` |
| Generated tile layers | 603 `.usda` files, 956 MB |
| Generated assets | 23,594 asset interfaces (`.usda`) and 139,717 variant payloads (`.usdc`): 15 GB |
| Asset library | 113 asset types, 476 named variants |
| Stage at open (`LoadNone`) | 82 k prims; every tile, layer and asset prim is browsable |
| Stage with the 29 showcase tiles loaded | 197 k prims (48 k meshes, 23.6 k payloads, 1,312 PointInstancers placing 698 k instances), 4 GB of memory |
| Triangles, showcase tiles | **100.5 M**: houses 27.7 M, vegetation 22.5 M, street furniture 8.0 M, garden ground 7.3 M, vehicles 7.3 M, ground 6.9 M, people 5.7 M, utilities 4.4 M, roads 2.4 M, … |
| Triangles, tile proxies | 10.2 M for the whole island |

Triangle counts come from `uv run scad-city stats build/montreal/scene/scene.usda`. Instanced meshes are counted once per instance.

The code behind it: 22.5 k lines of Python in `src/` (plus 1.9 k of tests, 587 test cases, and 0.9 k of scripts), 2.2 k lines of Markdown documentation, 103 commits.

## Why it is interesting

- **The scene is edited, not regenerated blindly.** The OSM import is one USD layer, your choices are another
  (a *selection layer*), and the geometry is built from the two. Deactivate a building, change its height, add a
  hand-made prim: one line of USD, and only what changed is rebuilt.
- **Live variants.** Every asset carries a USD variant set with named variants (`conifer_tall`, `taxi`, `red_arched`...).
  Switch one in `usdview` and the geometry changes immediately. A church or a triplex keeps its footprint and changes
  its whole style:

![The same church in eight variants, same camera, same footprint](docs/images/variants-church.png)

![The same triplex in six variants: brick colors, stair types, siding and porches](docs/images/variants-residential.png)

*Both grids are rendered inside the built scene, by switching the `variant` variant set of one `render` prim
(`examples/render_readme_figures.py`).*
- **Self-describing files.** Generated layers store the command and parameters that made them, so a file can rebuild
  itself (`scad-city regen`).
- **Incremental builds** through a [ninja](https://ninja-build.org) graph generated per scene: one node per asset.
- **Extensible.** An asset type is one Python class; external packages add types through an entry point.
- **Scales.** The same pipeline builds the 3-block test area and the whole neighbourhood (about 1,000 houses, 2,250
  trees, 1,060 road segments, 4.5 M triangles). It is organised for the whole island of Montreal: one island-wide grid of
  1 km tiles, a browsable `/World/tiles/<tile>/...` hierarchy, asset payloads loaded per tile, a crude `proxy` per tile,
  and one file and one ninja target per tile.

![The whole of north Pointe-Saint-Charles, canal to railway, seen from above](docs/images/psc-full-top.png)

## Gallery

The scene cameras are chosen automatically from the scene data (boundary, building heights, water, churches), so each
area gets its own overview, canal, landmark and block shots.

| | |
|---|---|
| ![The Lachine Canal seen from the water: a motor boat, ducks, the Nordelec building and brick buildings along the quay](docs/images/scene-canal.png) | ![A mid-altitude view of one block: roofs with AC units and skylights, back gardens, the canal with boats](docs/images/scene-block.png) |
| `scene_canal`: eye 10 m over the water, looking along the canal. Boats and ducks are placed on the water polygons. | `scene_block`: the densest residential block from above: rooftop variety, back gardens, the canal. |
| ![A large stone church with a copper roof in the middle of the full neighbourhood](docs/images/scene-landmark.png) | ![A park with a playground, brick buildings, a street with poles, wires and cars](docs/images/psc-park-church.png) |
| `scene_landmark` (full area): the most church-like civic building and its surroundings. | Park, playground, brick buildings, utility poles and wires. |
| ![A residential street, close view, with crosswalks, lamps and trees](docs/images/psc-street.png) | ![A street of the full neighbourhood with people walking dogs, parked cars, traffic lights and outside staircases](docs/images/hero-street.png) |
| Triplexes with balconies and stairs, street lamps, crossings, a stop sign, service wires to the facades. | The same street camera in the full area. |

People and cats are also placed above ground: on balconies, stair landings, front steps and flat roofs. They are part
of each building variant's mesh, so they follow variant switches.

Contact sheets (`scad-city sheet TYPE`) show random draws of one asset type side by side, used to design each type:

| | |
|---|---|
| ![Residential buildings](docs/images/sheet-residential.png) | ![Churches and civic buildings](docs/images/sheet-civic.png) |
| `building_residential` | `building_civic`: church variants |
| ![Trees](docs/images/sheet-trees.png) | ![Post boxes](docs/images/sheet-post-boxes.png) |
| `tree`: round, birch, conifer, autumn maple | `post_box`: street furniture, three named variants |
| ![Cats](docs/images/sheet-cats.png) | ![Boats](docs/images/sheet-boats.png) |
| `cat`: six named poses and colors | `boat`: kayaks, canoe, pedal boat, motorboat, cruisers (water slab not drawn) |

The scene also has an animated sun that follows the real solar path of the area. Eight frames between sunrise and
sunset on the summer solstice (`uvx ninja` renders this strip; `uvx ninja sun_gif` renders the GIF below):

![Eight frames of the scene from 05:05 (pink dawn) to 20:46 (orange sunset)](docs/images/psc-sun-strip.png)

![Animated GIF: the test block from sunrise to sunset, the light color and angle change](docs/images/sun.gif)

When the sun is lower than 6 degrees, the windows of buildings and the street lamps light up (a street at about 20:40, frame 1790 of 1,800):

![A street at dusk: warm lit windows in brick triplexes under a pink sky](docs/images/dusk-lit-windows.png)

## Montreal landmarks

A few things are hand-made and placed by hand, to give the city some character. They are *not* generated from OSM: each is a
small hand-modelled asset type (`src/scad_city/assets/landmarks.py`, build123d-free solids like the rest, simple and chunky),
placed in one committed text layer, `scenes/placements.usda`, that is the strongest layer of every area (see
[`docs/ADDING_AN_ASSET_TYPE.md`](docs/ADDING_AN_ASSET_TYPE.md)). Parts that glow at night are in the `lit` mesh, switched on by the sun animation.
Every landmark has a close-up camera, `/World/cameras/lm_<name>`; the pictures are those cameras, rendered from the built scenes.

| | |
|---|---|
| ![Farine Five Roses: the red neon letters on an open steel truss on the Ogilvie grain elevator](docs/images/landmark-five-roses.png) | ![The Mont-Royal cross on the summit, with the giant gnome behind](docs/images/landmark-cross.png) |
| **Farine Five Roses** (`landmark_five_roses`, area `oldport`): the 1948 sign on the Ogilvie elevator, Pointe-du-Moulin. Red neon letters (15 ft in real life) on an open steel truss above a tall concrete mill, lit at night; a variant has the green FARINE of the 1960s. The OSM mill is raised to 26 m by an `over`. | **Mont-Royal cross** (`landmark_cross`, area `royal`): 31.4 m steel lattice at its OSM position (node 1330276952), on the terrain. Variants `day`, `lit_white`, `lit_purple` (158 LEDs in real life). |
| ![The Cartier monument in Parc Jeanne-Mance: column, winged Fame, groups and lions](docs/images/landmark-cartier.png) | ![The Archambault Musique blade sign on the corner of Berri and Sainte-Catherine](docs/images/landmark-archambault.png) |
| **George-Etienne Cartier monument** (`landmark_cartier`, area `parkave`): 30.8 m, G. W. Hill, 1919: stepped granite base, column, the winged Fame, Cartier, four groups, lions; verdigris bronze (variant `bronze`). | **Archambault Musique** (`landmark_archambault`, area `village`): the 12 m Art Deco blade sign of 1930, lyre on top, on the corner tower of Berri / Sainte-Catherine. |
| ![The rainbow of suspended balls over Sainte-Catherine Est](docs/images/landmark-rainbow-balls.png) | ![The six rainbow masts of Beaudry metro behind the balls](docs/images/landmark-rainbow-masts.png) |
| **"18 nuances de gai"** (`landmark_rainbow_balls`): the balls hung above the pedestrian Sainte-Catherine Est, Berri to Papineau (about 1 km, 170,000 balls in real life). 30 spans of 20 m placed along the real street by `place along`; each span shows the whole rainbow, one hue per row across the street. | **Beaudry metro masts** (`landmark_rainbow_masts`): the six rainbow-colored pillars above the glassed entrance of the station (1255 Sainte-Catherine Est), placed on the sidewalk. |
| ![The Peck building / Ubisoft Montreal, red brick with the white UBISOFT roof sign](docs/images/landmark-peck.png) | ![The giant garden gnome on Mont-Royal](docs/images/landmark-gnome.png) |
| **Peck building / Ubisoft** (`landmark_peck`, area `mileend`, 5505 boulevard Saint-Laurent): the 1904 clothing factory, five storeys of red brick with loft windows and the white UBISOFT sign. It takes the OSM footprint: an `over` swaps `city:asset` of the OSM prim. | **Giant garden gnome** (`garden_gnome`): the CC0 `third-party/garden_gnome_4k.obj` referenced *directly* from USD, 18 m tall, near the Kondiaronk belvedere. |

| ![The Five Roses sign lit at dusk](docs/images/landmark-five-roses-night.png) | ![The lit Mont-Royal cross at dusk](docs/images/landmark-cross-night.png) |
|---|---|
| ![The Pavillon du Lac-aux-Castors: white concrete and glass under a folded, multi-gabled roof](docs/images/landmark-beaver-lake.png) | |
|---|---|
| **Pavillon du Lac-aux-Castors** (`landmark_beaver_lake`, area `montreal`, OSM way 4320371): the white concrete and glass "lantern" of 1958 on Mont-Royal, glazed on three sides, under a folded roof of side-by-side gables with a thin copper-coloured eave. It takes the OSM footprint (an `over` swaps `city:asset`, like the Peck building); the roof ridges and pier spacing follow the footprint's long axis. | |

| At dusk the sign glows (the sun animation, `scad-city sun`, switches the `lit_windows` meshes on). | The cross, variant `lit_white`, at dusk. |

The placement layer, trimmed:

```usda
over "World" { over "tiles" {
    def Xform "t_em01_np00" ( kind = "assembly" ) {               # Mont-Royal tile
        def Xform "landmarks" {
            def Xform "mont_royal_cross" {                         # on the terrain, z is found at plan time
                custom token city:asset = "landmark_cross"
                custom string city:variant = "lit_white"
                double3 xformOp:translate = (960.9, 449.1, 0)
            }
            def Xform "giant_gnome" {
                custom token city:asset = "garden_gnome"
                custom double city:angle = 120
                custom double city:scale = 0.6
                double3 xformOp:translate = (913.8, 6.1, 0)
            }
        }
    }
    over "t_em01_np02" { over "commercial" { over "way_233740289" {   # the OSM building 5505 Saint-Laurent...
        custom token city:asset = "landmark_peck"                       # ...becomes the hero building
    } } }
} }
```

and the library of the gnome (`build/royal/assets/garden_gnome/garden_gnome.v0.usdc`): no conversion, USD reads the OBJ through its
`usdObj` file-format plugin, and the layer only adds colors:

```usda
over "geo" ( references = @../../../../third-party/garden_gnome_4k.obj@</default_mesh_0> )
{
    color3f[] primvars:displayColor = [...] ( interpolation = "vertex" )   # red hat, white beard, blue coat
    double xformOp:rotateZ = -90
}
```

`usdrecord` / `usdview` need the plugin folder, `PXR_PLUGINPATH_NAME=$USD_ROOT/share/usd/examples/plugin/usdObj/resources`
(`scad-city render` sets it from `usd_root`). The Python steps use the pip `usd-core`, which has no OBJ plugin: there the reference
stays unresolved, with a warning, and plan / stats / cameras do not care. Credits: the gnome is by Bhargav Kubal,
[Poly Haven](https://polyhaven.com/a/garden_gnome), CC0 (`third-party/README.md`). The landmarks are modelled from public descriptions
([Wikipedia: Mount Royal Cross](https://en.wikipedia.org/wiki/Mount_Royal_Cross), [Cartier monument](https://en.wikipedia.org/wiki/George-%C3%89tienne_Cartier_Monument),
[Peck Building](https://en.wikipedia.org/wiki/Peck_Building), the City of Montreal's
[heritage signs](https://montreal.ca/articles/enseignes-dinteret-patrimonial-dans-ville-marie-7748), the 2011-2019 "Boules roses" installation, [Beaudry station](https://atlasobscura.com/places/beaudry-metro)); no photo or texture is used.

```sh
uv run python scripts/make_landmark_areas.py            # oldport, village, mileend, parkave from the island tiles
uvx ninja -f village.ninja                              # any landmark area; the cross and gnome are in royal.ninja
```

## Land use: forests, golf, farms, airport, port, shoreline

Flat colored polygons do not make a place, so each land-use class has a generator that dresses it (reference: `docs/REFERENCE.md`,
"Land use"). They run at import time on a global lattice, so a wood has no seams at tile edges, and they keep clear of roads, paths,
buildings and water.

| | |
|---|---|
| ![Mont-Royal as a wooded mountain: thousands of tree clumps in mixed deciduous and conifer patches, autumn accents, paths left open](docs/images/land-forest.png) | ![Golf course: striped fairways, greens with flags, sand bunkers, tee markers and parkland trees](docs/images/land-golf.png) |
| `forest_clump`: `natural=wood` and `landuse=forest` become 11 clump variants (oak, spruce, birch, maple gold and red, shrubs); about 13,000 clumps on Mont-Royal. | `golf_prop` and the `fairway`, `golf_green`, `bunker` ground classes (Elm Ridge, Ile Bizard). |
| ![Farmland: beds of crops, an orchard grid, blossoming trees and greenhouses](docs/images/land-farm.png) | ![Trudeau airport: planes at the gates, yellow taxiway center lines, glass terminals](docs/images/land-airport.png) |
| `crop_row`, `orchard_tree`, `hay_bale`, `greenhouse`: beds follow the long axis of each field. | `air_strip` (runway marks and numbers, taxiways), `parked_plane` (6 variants), `air_building`, `air_prop`. |
| ![The container terminal: gantry cranes along the quay, container stacks, a rail yard and tanks](docs/images/land-port.png) | ![A marina and piers on the shore: pontoons with moored boats, reeds, trees](docs/images/land-shore.png) |
| `container_stack`, `gantry_crane`, `bulk_tank`, `rail_wagon` on `industrial=port` land. | `pontoon`, `moored_boat`, `pier`, `beach_prop`, `reed_clump`. |

Test areas: `scripts/make_land_areas.py yul golf farm port shore` cuts them out of the island tiles; `uvx ninja -f <area>.ninja` builds one.
`scripts/shot.py AREA NAME --eye=X,Y,Z --target=X,Y,Z` takes a close-up from island coordinates.

## How it works

```mermaid
flowchart TD
    A["download<br/>Overpass bbox -> build/osm/AREA.json<br/>(or per-tile files from a Geofabrik PBF)"] --> B["import<br/>scenes/AREA/osm.usda + osm/TILE.usdc<br/>one prim per OSM element under its 1 km tile, flat guide polygons,<br/>plus generated trees, poles, cars, people..."]
    B --> C["select<br/>scenes/AREA/scene.usda (selection layer)<br/>deactivate / override params / add prims / keep-polygon"]
    C --> D["plan<br/>compose layers, randomize params,<br/>write params/**.json + build/AREA/scene.ninja"]
    D --> E["build123d assets<br/>one parametric model per footprint,<br/>one shared library per instanced type"]
    E --> F["tessellate<br/>.vN.usdc payload per variant<br/>+ interface .usda with the variant set"]
    F --> G["one scene layer per tile<br/>(overs adding &lt;prim&gt;/render, one PointInstancer per prop type, + the tile proxy)"]
    G --> H["scene<br/>sublayer stack of the tiles + cameras + lights"]
    H --> I["usdrecord<br/>renders, contact sheets,<br/>sun animation"]
    C -. "hand edits in a text editor<br/>or usdview" .-> C
```

1. **download** caches all raw OSM data of a bounding box (Overpass). Nothing is downloaded twice.
2. **import** writes the *OSM layers*, one per 1 km tile of an island-wide grid: one prim per OSM element with its
   `city:` parameters and a flat, hidden `guide` polygon so you can see the map in `usdview`. It also invents what OSM
   does not have (poles, parked cars, trees along streets, backyards), with a fixed seed.
3. **select** writes the *selection layer*, the committed source of truth: which prims are active, parameter
   overrides, hand-added prims, and the boundary of the diorama.
4. **plan** composes both layers, draws random parameters and writes a ninja file with one rule per asset and one
   target per tile (`tile_t_ep01_nm02`).
5. **build** runs [build123d](https://github.com/gumyr/build123d) to model each asset, tessellates every variant to a
   `.usdc` payload, and writes one scene layer per tile (with a crude `proxy` of the tile), then the scene root.
6. **render** uses `usdrecord` for the PNGs, the contact sheets and the sun animation.

No generated geometry is committed: everything under `build/` can be deleted and rebuilt.
Details: [`docs/DESIGN.md`](docs/DESIGN.md).

## The USD, concretely

The snippets below are trimmed (`...`) from real generated files of the `psc` area.

### 1. The OSM layers: every element is a prim with a guide, under its tile

The map is cut into 1 km tiles of one island-wide grid (origin on Mont-Royal, tile names like `t_ep01_nm03` = 1 km east,
3 km south), shared by every area. `scenes/psc/osm.usda` only sublayers one `osm/<tile>.usdc` per tile; these are
produced by `import` and never edited by hand. A feature belongs to the tile that holds its centroid. The tile is
an `Xform` translated to its south-west corner and everything under it is in tile-local meters (so float32 stays precise
20 km from the origin). The Nordelec building as imported, before any selection:

```usda
def Xform "World" {
    def Xform "tiles" {
        def Xform "t_ep01_nm03" ( kind = "assembly" ) {
            double3 xformOp:translate = (1000, -3000, 0)        # south-west corner, island meters
            def Xform "industrial" ( kind = "group" ) {         # one prim per scene layer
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
                    custom point3f[] city:outline = [(919.815, 640.707, 0), (815.247, 761.643, 0), ...]   # tile-local

                    def Mesh "guide" {                                    # flat polygon, hidden by default
                        point3f[] points = [(919.815, 640.707, 0.16), ...]
                        uniform token purpose = "guide"
                        ...
                    }
                }
            }
        }
    }
}
```

Coordinates are meters, Z-up. The tile prim is not a payload: all the prims, attributes and guides are there as soon as
the stage opens (`Usd.Stage.Open(f, Usd.Stage.LoadNone)`: `psc` is 28,500 prims, about a second). The OSM tags are kept in
`customData`, so the data is never lost and the generators can be improved later. Turn on *Display > Display Purposes >
Guide* in `usdview` to see the flat map.

### 2. The selection layer: your decisions, non-destructive

`scenes/psc/scene.usda` is the only layer you edit (by hand or with `scad-city select`). It sublayers the OSM layer
and only adds opinions on top, so re-importing never loses your work.

```usda
#usda 1.0
( subLayers = [ @./osm.usda@ ]  defaultPrim = "World"  upAxis = "Z" ... )

over "World" {
    over "tiles" {
        # the polygon's deactivations are not here but in the generated ./keep-polygon.usdc sublayer: whole tiles
        #   over "t_ep09_np04" ( active = false  customData = { string selectedBy = "keep-polygon" } ) {}
        # (or a layer scope, or only a tile's crossed features) outside the polygon
        over "t_ep01_nm03" {
            over "industrial" {
                over "rel_5182708" {                       # Nordelec: OSM says 4 levels, the real building has 8
                    custom double city:height = 33.6
                    custom int city:levels = 8
                }
            }
        }
        over "t_ep02_nm02" {
            over "industrial" {
                def Xform "allez_up_silo_1" {              # not in OSM: hand-added, under the tile that holds it
                    custom token city:asset = "silo"
                    custom double city:height = 38
                    custom point3f[] city:outline = [(49.112, 28.866, 0), ...]    # tile-local
                    ...
                }
                ...
            }
        }
        ...
    }
    def Xform "boundary" {                         # the diorama slab and the clip polygon of roads, water, rails
        custom token city:asset = "boundary"
        custom point3f[] city:outline = [(1605.379, -2468.531, 0), (1605.379, -1979.272, 0), ...]    # island meters
        ...
    }
}
```

`active = false` removes a prim and its generated geometry (a whole tile or layer scope when nothing in it is kept, so the
selection stays small). The `selectedBy` tag tells `select --keep-polygon` which deactivations it owns, so manual choices survive a new polygon.

The Nordelec override changes more than the height. The generator reads `city:levels`: with the 4 levels and 12.8 m of
OSM it builds a plain metal-clad shed. With 8 levels it picks its `heritage_brick` style (the rule is
`levels >= 5` or walls of 20 m or more), a red brick mill with a grid of tall windows. The same render camera, before
and after:

![The Nordelec building as a grey shed from the OSM tags (4 levels, 12.8 m), and as an eight-level brick mill after the selection layer override (8 levels, 33.6 m)](docs/images/override-nordelec.png)

*Left: the OSM layer alone. Right: the same prim with the two opinions of the selection layer. The "before" asset is
built from the OSM parameters in a scratch directory by `examples/render_readme_figures.py`.*

### 3. The scene: a sublayer stack of tiles

`build/psc/scene/scene.usda` is assembled by `scad-city scene`. The generated tile layers are strongest, the selection
layer (and through it the OSM layers) is weakest:

```usda
#usda 1.0
(
    subLayers = [
        @./tiles/t_ep01_nm03.usda@,
        @./tiles/t_ep02_nm03.usda@,
        @./tiles/t_ep01_nm02.usda@,
        @./tiles/t_ep02_nm02.usda@,
        @../../../scenes/psc/scene.usda@
    ]
    upAxis = "Z"
)
def Xform "World" { def Scope "cameras" { ... } def "lights" { def DistantLight "sun" ... } def Xform "backdrop" ... }
```

One layer per tile: mute `tiles/t_ep02_nm03.usda` and that kilometer is gone (its proxy too), rebuild it alone with
`uvx ninja -f build/psc/scene.ninja tile_t_ep02_nm03`. The cameras (`iso`, `top`, `close`, `close_street`, `canal`,
`landmark`, `block`) are computed from the scene data at plan time and written into this file, in island coordinates.

A tile layer, trimmed. The layer prims carry the render purpose and point at the tile's `proxy`, which sits outside every
payload:

```usda
def Xform "World" { def Xform "tiles" {
    def Xform "t_ep01_nm03" ( kind = "assembly" ) {
        double3 xformOp:translate = (1000, -3000, 0)
        def Xform "industrial" ( kind = "group" ) {
            uniform token purpose = "render"                       # inherited by the `render` children, not by `guide`
            custom rel proxyPrim = </World/tiles/t_ep01_nm03/proxy>
            over "rel_5182708" { def Xform "render" ( ... ) { ... } }     # section 5
            def PointInstancer "tree_instancer" { ... }                  # props: one instancer per tile and type
        }
        ...
        def Xform "proxy" {                                        # crude colored shapes, no payload
            uniform token purpose = "proxy"
            def Mesh "buildings" { ... primvars:displayColor = [...] (interpolation = "uniform") ... }   # boxes
            def Mesh "water" { ... }   def Mesh "green" { ... }   def Mesh "ground" { ... }
        }
    }
} }
```

`usdview` shows the `proxy` and `default` purposes and hides `render` by default: a freshly opened stage shows the tile
proxies, and *Display > Display Purposes > Render* (and *Load* on a tile) shows the real geometry. `scad-city render` and
the `usdrecord` calls in this README pass `--purposes render`.

![The same test block as tile proxies: colored boxes, water, green and a ground quad](docs/images/psc-proxy.png)

*The tile proxies of `psc`, 2,600 triangles in all (`scad-city render STAGE -o X.png --proxy`). They are generated from the OSM data at plan time and
stay visible when the tile's payloads are not loaded.*

### 4. An asset interface with a variant set

`build/psc/assets/building_industrial/t_ep01_nm03/rel_5182708.usda` is the interface of one building. It holds no geometry, only
a `variant` variant set whose variants payload the tessellated meshes, and the metadata to regenerate it:

```usda
def Xform "rel_5182708" (
    customData = { dictionary scad_city = {
        string type = "building_industrial"
        string kind = "footprint"
        dictionary params = { double height = 33.6  int levels = 8  string style = "auto" ... }
        int seed = 0
        string command = '["asset", "build/psc/params/building_industrial/t_ep01_nm03/rel_5182708.json", ...]'
    } }
    kind = "component"
    variants = { string variant = "brick_mill_heritage" }
    prepend variantSets = "variant"
)
{
    variantSet "variant" = {
        "brick_mill_heritage" {
            def Xform "geo" (
                customData = { dictionary scad_city = { int index = 0  int triangles = 17481 ... } }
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

The tile layers add a `render` child under each OSM building prim. For the Nordelec (in `build/psc/scene/tiles/t_ep01_nm03.usda`)
and, for the props of the shared libraries, one PointInstancer per tile and type (`tiles/t_ep01_nm02.usda`):

```usda
over "rel_5182708" {
    def Xform "render" (
        add references = @../../assets/building_industrial/t_ep01_nm03/rel_5182708.usda@
        variants = { string variant = "modern_shed_loading_docks" }     # choice made at plan time
    ) {
        double3 xformOp:translate = (918.898, 745.463, 0)       # tile-local
        ...
    }
}

def PointInstancer "tree_instancer" {                                   # the 482 trees of a tile: ONE prim
    point3f[] positions = [...]    quath[] orientations = [...]    float3[] scales = [...]
    int[] protoIndices = [3, 0, 0, 5, ...]                             # variant of each tree
    int64[] ids = [2401023344, ...]                                    # OSM node id (else a stable hash)
    rel prototypes = [</World/tiles/t_ep01_nm02/vegetation/tree_instancer/prototypes/round_large>, ...]
    def Scope "prototypes" {
        def Xform "round_large" (
            instanceable = true
            add references = @../../assets/tree/tree.usda@
            variants = { string variant = "round_large" }
        ) {}
    }
}
```

Instancing keeps the memory and triangle cost of trees, cars and street furniture flat. You can force a variant
from the selection layer (`select --set node_10 variant=conifer_tall`), which becomes `city:variant` on the OSM prim.

### 6. The sun: time samples on the lights, and lit windows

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

Buildings also carry a `lit_windows` mesh (about 40% of the panes, one warm emissive material), invisible by default.
`sun.usda` switches it on while the sun is lower than 6 degrees, one `over` per building (188 in `psc`).
Street lamps and `streetlight_arm` poles are PointInstancer points: the lit mesh is in their prototypes, which get the same `over`
(one per variant and tile), so all lamps light together. Example for a building:

```usda
over "industrial" { over "way_342408796" { over "render" { over "geo" {
    over "lit_windows" {
        token visibility.timeSamples = {
            0:    "inherited",       # dawn: windows lit
            88:   "invisible",       # sun above 6 degrees
            1712: "inherited",       # dusk: windows lit again
        }
    }
} } } }
```

The warm material of this mesh is the only material in the scene; everything else is vertex colors.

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
in `build/psc/`: `scene/scene.usda` (open it in `usdview`), `scene/scene_animated.usda` (the same with the moving sun),
`renders/scene.png`, `renders/scene_top.png`, `renders/scene_close.png`, `renders/scene_close_street.png`,
`renders/scene_canal.png`, `renders/scene_landmark.png`, `renders/scene_block.png`, `renders/sun_strip.png`,
`renders/selection.png`, `sheets/<type>.png`, `stats.txt` (triangles per layer: about 960,000 for `psc`). Run it again
after any change: only what changed is rebuilt. The first build takes a few minutes.

The sun GIF is opt-in, because it renders 48 frames:

```sh
uvx ninja sun_gif          # -> build/psc/renders/sun.gif (under 3 MB, 640 px wide)
uv run scad-city sun-preview --area psc --frames 24 -w 480    # the same command, with other settings
```

The raw OSM cache `build/osm/` is not committed. To use the committed scenes you need it only to re-import;
`scad-city download` (below) fetches it again.

The selection layer view: selected prims in full color, deactivated ones faded, the red outline is `/World/boundary`.

![The selection layer seen from above: selected prims in color, the rest faded grey, a red boundary polygon](docs/images/psc-selection.png)

### Start from your own area

```sh
# 1. Download the OSM data of a bounding box (south,west,north,east); cached in build/osm/psc.json
uv run scad-city download --area psc --bbox 45.4812,-73.5695,45.4888,-73.5555
# 2. Build scenes/psc/osm.usda + osm/<tile>.usdc: guide polygons + generated trees, poles, cars, people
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

The polygon follows the Lachine Canal (the water is part of the diorama, with its boats and ducks), the CN railway
and Autoroute 15. The downloaded box holds about 3,500 residential buildings, 8,700 trees and 4,500 road segments;
the polygon keeps about 1,000 buildings, 2,250 trees and 1,060 road segments, around 4.5 million triangles
(`stats.txt`, or `uv run scad-city stats build/psc-full/scene/scene.usda`). Rough times on a 24-thread desktop:
import 4-5 minutes, select about 1 minute, `uvx ninja -f full.ninja` about 10 minutes (7 tiles). The full scene is meant to be
looked at in pieces: the 4.5 M triangles are above the budget of the test block (see [`docs/DESIGN.md`](docs/DESIGN.md)).

```sh
uv run scad-city download --area psc-full --bbox 45.4745,-73.5760,45.4925,-73.5440   # ~36 MB cache, about a minute
uv run scad-city import --area psc-full      # -> scenes/psc-full/osm.usda + osm/<tile>.usdc (4-5 min)

uv run scad-city select --area psc-full --keep-polygon "45.47676,-73.57742 45.48416,-73.56845 45.48507,-73.56709 45.48535,-73.56637 45.48700,-73.56359 45.48729,-73.56394 45.48798,-73.56270 45.48822,-73.56168 45.49135,-73.55594 45.49105,-73.55532 45.49067,-73.55496 45.49031,-73.55480 45.48929,-73.55505 45.49056,-73.55675 45.48710,-73.55640 45.48440,-73.55670 45.48230,-73.55790 45.48060,-73.56020 45.47720,-73.56600 45.47630,-73.57010 45.47590,-73.57550 45.47621,-73.57550 45.47650,-73.57686 45.47597,-73.57742"

uvx ninja -f full.ninja                      # -> build/psc-full/ (about 10 min)
```

### On the terrain: Mont-Royal

Everything stands on the real ground. `uvx ninja` runs `scad-city dem` first (once: the NRCan MRDEM-30 bare-earth model,
a few MB read from a Cloud-Optimized GeoTIFF into `build/dem/`); without it, or offline, the scene is built flat with a
warning. The plan carves each water body into the terrain at a constant level, puts every prop at the terrain height
under it, gives buildings on a slope a plinth down to the lowest point of their outline, and the assets that lie on the
ground (roads, sidewalks, rails, fences, steps, the ground itself) are draped: their triangles are split and every
vertex follows the terrain. Bridges are straight decks between their two banks. The `royal` area is the slope test:
2 x 2 km from the Mont-Royal summit down to McGill.

![Mont-Royal seen from downtown: the mountain park rising behind the grid of streets and buildings](docs/images/royal-mountain.png)

### Towers, big boxes and the stadium

Skyscrapers (glass curtain walls with spandrel bands, setback / pyramid / spire crowns, balcony bands, mapped
`building:part` podiums), malls, warehouses, hangars, hospitals and universities, and the Olympic Stadium with its leaning
tower have their own generators (`building_tower`, `building_large`, `stadium`, [reference](docs/REFERENCE.md#towers-large-buildings-stadium-cemeteries)).
Cemeteries get instanced headstones, crosses, obelisks and mausoleums.

| | |
|---|---|
| ![Downtown Montreal towers: blue and teal curtain walls, stepped crowns, a pyramid roof](docs/images/downtown-towers.png) | ![The Olympic Stadium: ribbed concrete bowl, white fabric roof and the leaning tower, in Olympic Park](docs/images/olympic-stadium.png) |
| `downtown` area (Ville-Marie, `uvx ninja -f downtown.ninja`): 111 towers from the OSM heights. | `olympic` area: `stadium` + `olympic_tower`, hospital and sports halls as `building_large`. |
| ![Tower variants](docs/images/sheet-towers.png) | ![Large building variants](docs/images/sheet-large.png) |
| `building_tower` contact sheet | `building_large`: big box, mall, warehouse, sawtooth factory, hangar, hospital, university || ![Notre-Dame-des-Neiges cemetery on Mont-Royal: rows of instanced headstones, crosses, obelisks and a mausoleum](docs/images/cemetery.png) | |
| `gravestone` scatter on `landuse=cemetery` (`mountain` area): one instanced library, rows along the polygon. | |



```sh
uv run scad-city dem                            # the terrain, once (also run by ninja)
uvx ninja -f royal.ninja                        # -> build/royal/ (scenes/royal/ was imported from an Overpass download)
```

The details (levels, draping, plinths, decks, proxies, cameras) are in [`docs/DESIGN.md`](docs/DESIGN.md#terrain).

### Montrealers

Small critters are placed **by neighbourhood**: hand-drawn polygons and anchor points (lat/lon, documented in
`src/scad_city/data/montreal_zones.json`, read by `assets/zones.py`) say where a community is found, and the generators
decide the rest from the OSM streets: sidewalks, paths and open ground, never inside a building, a carriageway or water.
Each one is an ordinary instanced library asset with named variants.

| type | where | variants |
|---|---|---|
| `bike_rider` | cycleways, `cycleway=*` lanes, a few on every street (right-hand side, along the street) | commuter, bixi_rider, courier, kid_on_bike, roadie, cargo_parent |
| `city_truck` | STM buses at bus stops and on busy streets, food trucks at the Tam-Tams and the Old Port, dump and tow trucks | food_truck_*, dump_truck_*, stm_bus, tow_truck |
| `caleche` | queues at Place d'Armes and Place Jacques-Cartier | black or chestnut horse |
| `busker` | the Tam-Tams drum circle by the Cartier monument, Mont-Royal belvederes and park paths | djembe, conga, bongo, dancer, guitarist, violinist |
| `hasidic` | Outremont sidewalks (avenue Bernard / Van Horne / Hutchison): families walking in traditional dress | men, women, a stroller, boy, girl, father and son |
| `french_plateau` | Le Plateau-Mont-Royal sidewalks: marinière, beret and baguette | four variants |
| `bohemian` | around Bâtiment 7, Pointe-Saint-Charles | hippies (flowers, tie-dye, beads), punks (mohawks, plaid, dog) |
| `tourist` | Old Montreal and the Old Port, plus hot spots on the squares | camera, backpack and map, selfie stick, fanny pack, family, guide with a flag |

![The Montrealers contact sheets](docs/images/montrealers-sheets.png)

![Hippies and punks in front of Bâtiment 7](docs/images/montrealers-batiment7.png)

![The Montrealers in situ: Hasidic family in Outremont, French Plateau walker, the Tam-Tams, tourists and a calèche in Old Montreal, hippies and punks at Bâtiment 7, cyclists and an STM bus](docs/images/montrealers-in-situ.png)

Close-ups of the built showcase tiles, rendered by `scripts/montrealers_figure.py` (which uses `scripts/shot.py --tiles`).

Test areas: `b7.ninja` (Bâtiment 7 corner, hippies and punks); `build/osm/plateau`, `outremont`, `oldmtl` are tile folders
(symlinks into `build/osm/montreal/`) imported with `scad-city import --area <name>`. Note that Bâtiment 7 lies just east of
the `psc-full` selection polygon, so `psc-full` has none of them.

### Motorways, viaducts and river bridges

Elevated roads and rails are decks whose height is a smooth field over the terrain (a 4.5 % ramp up from the ground
contacts of the whole chain of elevated ways, level over the water), with parapets and piers down to the terrain or the
river bed. Over water the deck takes a named structure: truss, cantilever (the green Jacques-Cartier bridge), arch,
cable-stayed, box girder. Motorways at grade get lane marks and a Jersey barrier on the median side; natural banks get
riprap, canals keep their stone walls; `waterway=stream` is a draped channel. Details in
[`docs/REFERENCE.md`](docs/REFERENCE.md#motorways-bridges-banks-and-streams).

![The Jacques-Cartier bridge over the St Lawrence: a green cantilever truss on piers in the river, approach viaducts on the banks](docs/images/jc-bridge.png)

```sh
uvx ninja -f jc.ninja       # the bridge (scenes/jc/ imported from the island tiles, see the comment in jc.ninja)
uvx ninja -f turcot.ninja   # the Turcot interchange: viaducts, ramps, the Lachine canal, the rail yards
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
[`docs/REFERENCE.md`](docs/REFERENCE.md#selecting-by-hand-non-destructive). The Nordelec override above is the
`--set rel_5182708 levels=8` line: it also changes the generated style, as the before/after figure shows.

### Switch a variant live

In `usdview`, select a prototype of a tile's instancer (for example `/World/tiles/t_ep01_nm02/vegetation/tree_instancer/prototypes/round_large`)
and change its `variant` variant set in the Metadata/Composition panel: it changes every tree of that variant in the tile. From Python, with the `usd-core` that `uv` installed:

```python
from pxr import Usd
stage = Usd.Stage.Open("build/psc/scene/scene.usda")
vs = stage.GetPrimAtPath("/World/tiles/t_ep01_nm02/vegetation/tree_instancer/prototypes/round_large").GetVariantSets().GetVariantSet("variant")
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
| [`docs/REFERENCE.md`](docs/REFERENCE.md) | all commands, selecting by hand, hand-added prims, the list of props and life types with their variants, animated sun and lit windows, USD layout |
| [`docs/DESIGN.md`](docs/DESIGN.md) | pipeline, non-destructive workflow, asset plugin interface, triangle budget |
| [`docs/ADDING_AN_ASSET_TYPE.md`](docs/ADDING_AN_ASSET_TYPE.md) | write your own asset type or plugin |
| [`docs/MOODBOARD.md`](docs/MOODBOARD.md) | the visual style and how it is translated to Pointe-Saint-Charles data |

`scad-city --help` lists the commands; each has its own `--help`. Offline tests: `uv run pytest`.

The README figures are reproducible: `uv run --no-sync python examples/render_readme_figures.py psc` renders
`variants-church`, `variants-residential` and `override-nordelec` into `docs/images/` from the built `psc` scene.
The other images are `build/<area>/renders/*.png` and `sheets/*.png` of `uvx ninja` (and of `uvx ninja -f full.ninja`),
downscaled to 1200 px and palette-quantized.

## Limitations / known gaps

- **Shadows:** the scene has a shadow-casting sun, but `usdrecord` (Storm) does not render those shadows, so the PNGs
  are unshadowed.
- **Corner buildings** get dressed windows and wrapping shopfronts on their second street side, but residential doors and
  outside stairs stay on the main front. Industrial buildings get a second doorway (a personnel door on sheds) and
  churches a side door on the second street; their windows already ran round every wall.
- **Party-wall faces:** walls shared by attached buildings are still modelled on both sides. They are hidden triangles that could be dropped to save budget.
- **Service drops** go to the nearest building facade within 25 m of a pole, one per building: no drops across back
  lanes to the far row, and `select --deactivate <pole>` removes the pole's spans but not its service drops.
- **People and cats on buildings** (balconies, stair landings, steps, flat roofs) are baked into the building mesh:
  they cannot be deactivated one by one. Ground-level people, cats and squirrels are separate prims. No squirrels on
  roofs, no cats on back fences.
- **Boats and ducks** are placed on the water polygons only; they do not move.
- **Terrain:** the DEM is 30 m resampled to 10 m, so a slope is smooth and small features (embankments, retaining walls,
  a street cut into a hillside) are not there. One level per water polygon (the 15th percentile of its shore), so a
  long river is flat. A bridge over land (`bridge=yes`) needs a re-import of OSM data made before this param existed.
  Service-drop brackets use the terrain height at the facade, not the plinth height.
- **Lit windows and street lights** are a visibility switch (dusk/dawn). Only street lamps and the `streetlight_arm` pole have lit lamps; bus shelters, BIXI stations and shop signs do not.
- **Data accuracy is OSM's.** Missing levels, heights, names or whole buildings show up as such; generated props
  (poles, parked cars, trees, backyards, boats) are plausible, not surveyed.
- **Size:** the full area is about 4.5 M triangles and takes a while to build. The 1,800 sun frames are not rendered
  by default; `ninja sun_gif` renders 48 of them.

## How this repository was made

The code, docs and renders were written by Claude Code (Anthropic), from a written brief and a few rounds of feedback
from a human, over two nights and a day. Claude Opus 5.5 planned the work, reviewed it and checked the renders. Claude
Sonnet 5.5 subagents (55 of them) wrote most of the code. Claude Haiku 5.5 did small jobs such as downloads. Progress
was reported as pull requests (#1 to #9), merged as soon as they were opened.

| | Estimate |
|---|---|
| Elapsed time | from 2026-12-19, 19:55 EST to 2026-12-21, 06:10 EST; about **25.5 h** with model activity (10-minute windows with at least one call; pauses for usage limits not counted) |
| Model calls | about 3,870: Opus 342, Sonnet 3,475, Haiku 52 |
| Output tokens | about 3.0 M: Opus 0.24 M, Sonnet 2.76 M, Haiku 0.01 M |
| Input tokens | about 559 M, 98 % of them read back from the prompt cache |

Cost at the [Claude API list prices](https://platform.claude.com/docs/en/about-claude/pricing) of 2026-12-21:

| Model | Output | Cache reads | Cache writes | Total |
|---|---|---|---|---|
| Claude Opus 5.5 ($20 out, $0.20 cache read, $8 1-hour cache write per M tokens) | $4.77 | $9.18 (45.9 M) | $10.61 (1.33 M) | **$24.56** |
| Claude Sonnet 5.5 ($10 out, $0.10 cache read, $2.50 5-minute cache write) | $27.57 | $49.98 (499.8 M) | $23.85 (9.54 M) | **$101.40** |
| Claude Haiku 5.5 ($0.50 out, $0.01 cache read, $0.125 cache write) | $0.01 | $0.02 | $0.02 | **$0.05** |
| **All** | | | | **about US$126** |

Uncached input is negligible (under 8 k tokens). The token counts were added up from the session logs (main session
and every subagent, each API response counted once). Computer time for builds and renders (about 5 hours of a 12-core
machine for the island alone: import, plan, showcase builds) is not included.

## Credits and licenses

- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the
  [ODbL](https://opendatacommons.org/licenses/odbl/). Anything derived from the data (the `osm.usda` and `osm/*.usdc` layers and the
  scenes built from them) carries the same attribution.
- Elevation: [MRDEM-30](https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif) bare-earth DTM,
  © Natural Resources Canada, under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada).
- Built with [OpenUSD](https://openusd.org) (`pxr`, `usdrecord`, `usdview`), [build123d](https://github.com/gumyr/build123d),
  [shapely](https://shapely.readthedocs.io), [uv](https://docs.astral.sh/uv/) and [ninja](https://ninja-build.org).
- The visual style is *inspired by* the diorama look of *The Legend of Zelda: Echoes of Wisdom*. No game assets, models,
  textures or screenshots are used or distributed in this repository; all renders here are of our own generated scenes.
