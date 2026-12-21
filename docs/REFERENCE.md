# Reference

Detailed reference material moved out of the [README](../README.md): selecting by hand, generated props
and life, the animated sun, other areas, the command table and the USD layout.

Contents: [Selecting by hand](#selecting-by-hand-non-destructive) ·
[Hand-added prims](#hand-added-prims-example-the-allez-up-silos) ·
[Power lines and street furniture](#power-lines-and-street-furniture) · [More OSM objects](#more-osm-objects-props) ·
[Towers, large buildings, stadium, cemeteries](#towers-large-buildings-stadium-cemeteries) · [Life](#life-cars-trucks-people-squirrels-cats-boats-ducks-not-in-openstreetmap) · [Animated sun](#animated-sun-sunrise-to-sunset) ·
[Cameras](#cameras) · [README figures](#readme-figures) ·
[Another area](#another-area) · [Commands](#commands) · [USD structure](#usd-structure)

## Selecting by hand (non-destructive)

Open `scenes/psc/scene.usda` in `usdview`: every OSM element is a flat polygon (points: a small sphere) with purpose `guide`,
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
over "World" { over "tiles" { over "t_ep01_nm03" { over "residential" { over "way_123" ( active = false ) {} } } } }   # deselect
over "World" { over "tiles" { over "t_ep01_nm03" { over "industrial" { over "rel_5182708" { custom int city:levels = 8 } } } } }   # override
```

or deactivate prims in usdview and save the edit target (the selection layer). Hand-added prims work
too, under the tile that holds them (`/World/tiles/<tile>/<layer>/<name>`, tile-local meters; `guide.add_hand_shape` does that): an `Xform` with `custom token city:asset = "tree"` and a translate (points), or a `city:outline` /
child `guide` mesh for polygons. Then `uvx ninja`: only what changed is rebuilt. `--keep-polygon`
also writes `/World/boundary`, the polygon the diorama slab follows and the roads, ground, water and
railway are clipped to. Re-running `import` only rewrites the OSM layers (`osm.usda` + `osm/<tile>.usdc`); your selection layer stays.

Tests (offline, a few seconds): `uv run pytest`.

## Motorways, bridges, banks and streams

All in the `road` / `railway` / `water` aggregates (helper modules `assets/motorway.py`, `assets/bridge.py`), plus the `stream` type.

- **Motorways at grade** (`highway=motorway|trunk|*_link`, `tunnel=yes` is not drawn): carriageway of `lanes` x 3.6 m + shoulders
  (params `lanes`, `oneway`, `cut`), lane dashes, white/yellow edge lines, a Jersey barrier on the median side of every one-way
  carriageway, concrete parapets both sides in a cutting (`cutting=yes` or `layer<0`; the terrain is not cut, the parapets only mark the trench).
- **Decks** (on the terrain only; `bridge=yes` or motorway `layer>0`, classes motorway..tertiary, paths and rail): a slab (asphalt top, concrete
  edge and underside), Jersey parapets (motorway) or sidewalks + railings, piers down to the terrain / river bed, lane marks. The deck height is
  a smooth *lift field*: terrain + `H` x smoothstep(distance to the nearest ground contact / ramp), 4.5 % grade. `Road.prepare` (a plan-time
  hook, `AssetType.prepare`) computes per chain of elevated ways the ground contacts, `H` (5.4 m x layer over land, 4.5 + 0.025 x crossing over
  water, named bridges below), the water spans and the joint piers from the whole, unclipped ways and stores them in the shape params, so every
  tile that clips a bridge builds the same deck, piers and trusses.
- **River bridges** (param `structure`, from `bridge:structure` or the name): `girder` (default, piers every 34 m), `box`, `truss`, `cantilever`
  (Jacques-Cartier, green, deepest over the piers), `arch` (Honore-Mercier, Concorde), `cable` (Champlain: tower + stay fans), applied to the
  part of the deck over water; piers stand in the water.
- **Banks** (`water` param = OSM `water=*`/`waterway`): `canal basin lock reservoir` keep the stone quay walls, rivers/lakes/ponds get an earth
  bank with riprap rocks (<= 650 per body and tile). Huge polygons (the St Lawrence) are owned by the tile of their outline nearest to the island
  box (`guide.owner_tile`), and clipped per tile by `plan`.
- **`stream`** (layer `waterways`): `waterway=stream|ditch|drain` as a draped channel ribbon in an earth bank, cut where water polygons start.
- **Roundabouts** (`junction=roundabout` rings): kerb ring and grass island.
- Not modelled: tunnels and their portals, real trench cuts, overhead signs, bus lanes, cars/poles on decks (skipped on `bridge` roads).
- Test areas: `uvx ninja -f turcot.ninja` (Turcot interchange, Lachine canal) and `-f jc.ninja` (Jacques-Cartier bridge): `scad-city import` reads
  symlinks to the island tiles in `build/osm/<area>/` (plus the tile that owns the big water polygon), then `select --keep-polygon`.

## Hand-added prims (example: the Allez Up silos)

The Allez Up climbing silos are not in OpenStreetMap, so they live in the selection layer as hand-added
prims (`scenes/psc/scene.usda`, `/World/tiles/t_ep02_nm02/industrial/allez_up_silo_1..4` (the tile that holds them)): four touching 9 m silos, 38 m tall,
against the canal-side wall of the gym (OSM way 54856753). A hand-added footprint is an `Xform` with
`custom token city:asset = "silo"`, `city:height` and a `city:outline` ring (plus a flat `guide` mesh to see
it); it has no `city:osmId`. `select --keep-polygon` never removes hand-added prims, and re-importing never
touches them. `uv run python examples/add_allez_up_silos.py psc` (or `psc-full`) authors them.

## Power lines and street furniture

`import` generates (when OSM has none nearby) wooden **utility poles** every ~36 m along one side of streets and
along back alleys (`utility_pole`: single_crossarm, double_crossarm, transformer, streetlight_arm) and the
**wires** (`power_line`, one aggregate for the layer `utilities`): one prim per span, 4 sagging wires attached
to the crossarm points of two consecutive poles of a run (`city:pole_a/pole_b` name the poles).
`select --deactivate <pole>` deactivates its spans too, and `--keep-polygon` keeps a span only if both poles
are inside. **Service drops** (`service_drop`, aggregate in `utilities`): each residential or commercial
building within 3-25 m of a pole gets one thin sagging wire from the pole's secondary spool to a small bracket on
the facade facing the pole, at the building height minus 1 m; drops that would cross another building are skipped.
Street furniture (instanced, 3 named variants each): `post_box` (red_arched, red_cabinet,
community_grey), `atm`, `fire_hydrant`, `waste_bin`, `bike_rack`, `bixi_station`, `bus_stop`, `stop_sign`;
OSM nodes are used where they exist, else they are placed on sidewalk corners / along busy streets.

## More OSM objects (props)

Types found with `scad-city analyze`; every one has named variants (`scad-city assets describe TYPE`):

| layer | types (variants) |
|---|---|
| roads | `traffic_signal` (pole_vertical, pole_double_head, mast_arm, pedestrian_pole; moved to the right-hand corner and facing the oncoming traffic from `traffic_signals:direction`), `speed_bump` (round_bump_yellow, long_hump, raised_table; scaled to the street width), `choker` (shrub_planter, flower_planter, bollard_pavers) |
| barriers / steps | `barrier` (aggregate of `barrier=fence/hedge/wall/retaining_wall/jersey_barrier/guard_rail`; params `kind`, `style` = chain_link / wood / iron / brick / stone / concrete from `fence_type` / `wall`), `barrier_post` (bollard_steel, bollard_yellow, swing_gate, lift_gate, concrete_block, chain_posts, height_barrier), `steps` (aggregate of `highway=steps`, rises along the way direction unless `incline=down`) |
| shops | `shop_sign` (coffee_cup, croissant, scissors, burger, fork_and_knife, beer_mug, shopping_basket, bicycle, medical_cross, wrench, awning_red/teal/yellow, chalkboard_sign: placed on the nearest building wall that is not a party wall, colored by `shop=*`/`amenity=*`), `terrace_set` (generated in front of cafés, restaurants, bars: bistro_set_red_umbrella, bistro_set_teal_umbrella, bistro_set_open, long_table_benches), `loading_dock` (grey/yellow roll-up door, open dark bay) |
| leisure | `picnic_table`, `lounger`, `bleachers` (rows follow the OSM footprint), `playground_equipment` (slide_tower, swing_set, climbing_frame, spring_rider, see_saw, sandbox, splash_pad, play_structure; also generated inside `leisure=playground` areas that have none), `dog_park` (fenced, agility_course / open_run / shaded_corner), `swimming_pool` (turquoise_tiles, deep_blue, splash_green) |
| rail | `level_crossing` (barrier_gates, crossbuck_flashers, pedestrian_gate: oriented along the crossing street), `buffer_stop`, `rail_signal` (dwarf_signal, mast_two_aspects, mast_three_aspects) |
| power grid | `power_tower` (lattice_double_circuit like the rue d'Argenson pylon, steel_monopole, h_frame_portal), `hv_line` (aggregate of `power=line`: sagging conductors between two consecutive pylons, layer `hv_lines`), `substation` (fenced yard with transformers) |
| amenities | `drinking_fountain`, `fountain`, `charging_station`, `recycling_station`, `telephone`, `bike_repair_station`, `flagpole` (canadian_flag, quebec_flag, banner_pennant), `radio_mast`, `storage_tank`, `artwork`, `info_panel` |

Not modelled: `highway=crossing` nodes (the road aggregate draws zebras from `footway=crossing` lines),
`man_made=surveillance`, `railway=switch`, entrances, kerbs, routes, restrictions, boundaries.

## Land use: forests, golf, farms, airport, port, shoreline

Flat land-use polygons stay in the `ground` aggregate (colors by class, see `ground.py`); the land-use generators add the
3D things that make them read as places. All are registered types in their own file; `scad-city sheet TYPE` shows them.

| Type | File | Selector (OSM) | Variants |
|---|---|---|---|
| `forest_clump` | `assets/forest.py` | generated on ground classes `forest` (`natural=wood`, `landuse=forest`) and `scrub` | `oak_mix, dark_green, light_green, maple_gold, maple_red, spruce, pine_dark, mixed, birch_grove, shrubs, scrub_olive` |
| `golf_prop` | `assets/golf.py` | `golf=pin` nodes; generated pins on greens, tee markers on `golf=tee`, parkland trees in the rough | `pin_red/yellow/white, tee_blue/white/red, parkland_oak/pine/maple` |
| `crop_row` | `assets/farmland.py` | generated on `landuse=farmland`, `vineyard`, `greenhouse_horticulture` (crop from `crop=`/`produce=` or a hash) | `green_vegetables, wheat, corn, soy, potato, lavender, plowed, stubble, vine` |
| `orchard_tree`, `hay_bale` | `assets/farmland.py` | generated on `landuse=orchard`; on stubble/hay fields | `apple_green, apple_blossom, pear, plum_purple`; `round_bale_gold, round_bale_wrapped_white/green, square_stack` |
| `greenhouse` | `assets/farmland.py` | `building=greenhouse` (footprint) | `glass_gable, poly_tunnel, glass_gable_blue` |
| `air_strip` | `assets/airport.py` | `aeroway=runway/taxiway/taxilane` lines (aggregate: asphalt, edge lines, threshold bars, aiming blocks, TDZ, runway numbers from `ref`, yellow taxiway center lines) | `default` |
| `parked_plane` | `assets/airport.py` | generated at `aeroway=parking_position/gate` nodes (nose to the terminal) or on an apron lattice | `narrowbody_red/blue/green_tail, regional_jet, turboprop, widebody_white` |
| `air_building`, `air_prop` | `assets/airport.py` | `aeroway=terminal`, `building=hangar`; windsock, helipad, stand marker, beacon | `terminal_glass, hangar_arched, hangar_gable, cargo_shed`; `windsock, helipad_h, stand_marker, beacon` |
| `container_stack`, `gantry_crane` | `assets/port.py` | generated in `industrial=port`/`landuse=port`/`harbour=yes`; cranes along the water edge | `mixed, red_blue, orange_yellow, green_teal, grey_white, brown_red, tall_mixed`; `blue_crane, red_crane, grey_yellow_crane` |
| `bulk_tank` | `assets/port.py` | `man_made=storage_tank` that also has a `building` tag | `white_floating_roof, silver_cone_roof, green_tank, grey_dome_tank` |
| `rail_wagon` | `assets/port.py` | generated on yard/siding/spur railway lines | `boxcar_red, boxcar_brown, tank_car_black, hopper_grey, container_flat, covered_hopper_yellow` |
| `beach_prop`, `reed_clump` | `assets/shoreline_props.py` | generated on `natural=beach`/`sand`; on `natural=wetland` | `umbrella_red/blue/yellow/striped, lifeguard_chair, towel_pair, beach_ball`; `green_reeds, cattails, golden_reeds` |
| `pontoon`, `moored_boat`, `pier` | `assets/shoreline_props.py` | `leisure=marina` polygons on water; `man_made=pier` lines | `finger_pontoon, walkway_pontoon, main_pier_pontoon`; the `boat` meshes |

Generators are **tile independent**: they scatter on a global jittered lattice (`assets/scatter.py`) and keep only the points
inside the 1 km tile being imported (`scatter.current_clip()`, set by `fetchbuild`), so a forest that crosses a tile edge has no seam.
Clumps keep out of roads, paths (2 m margin), buildings, water, railways and the clearing classes (grass, meadow, golf, farmland,
sand...). Mont-Royal's woods are about 13,000 clumps at 100 to 130 triangles each.

Ground classes added: `forest scrub wetland sand beach bunker golf_course fairway golf_green golf_tee golf_rough farmland orchard
vineyard greenhouse_horticulture farmyard quarry landfill apron aerodrome port marina`. Fairways and greens get mowing stripes
(`stripe_parts`).

Test areas (`scripts/make_land_areas.py yul golf farm port shore` links the tiles from `build/osm/montreal/`, imports, selects and writes
`<area>.ninja`): `yul` (Trudeau airport), `golf` (Elm Ridge, Ile Bizard), `farm` (Ile Bizard fields), `port` (Montreal container terminal), `shore` (marinas and piers, Pointe-aux-Trembles). `mountain` (re-imported) shows the forest.
`scripts/shot.py AREA NAME --eye=X,Y,Z --target=X,Y,Z` renders a close-up from island coordinates into `build/AREA/shots/NAME.png`.

## Towers, large buildings, stadium, cemeteries

Four building types take the elements the generic ones would flatten (they come before `building_civic` in the
registry, so they claim them first; `scad-city analyze` shows the split). Footprint types: one asset per OSM shape,
named variants share the footprint.

| type (layer) | selector | variants | notes |
|---|---|---|---|
| `building_tower` (`towers`) | `building=*` with `height` >= 30 m or `building:levels` >= 10 (not churches, silos, stadium) | `office_blue_curtain_wall`, `office_teal_setback_crown`, `office_bronze_spire`, `office_pyramid_crown`, `office_precast_grid`, `office_art_deco_stepped`, `residential_balcony_bands`, `residential_midrise_slab`, `hotel_ribbon_windows` | params `height`, `levels`, `use` (office, residential, hotel, institution: from the OSM class; the default variant follows it), `parts` |
| `building_large` (`large`) | retail / mall / warehouse / industrial / hangar / `building=yes` footprints >= 8 000 m2 (12 000 for `yes`); hospital, university, college >= 2 500 m2. Smaller ones are handed back to the usual type by `to_guide` | `big_box_retail`, `shopping_mall_skylights`, `distribution_warehouse_docks`, `factory_sawtooth_roof`, `hangar_barrel_roof`, `hospital_brick_wings`, `university_stone_hall` | param `kind`; rooftop units, dock doors, sign bands: a few quads per wall, bounded grid of roof units, so huge footprints stay at 1-4k triangles |
| `stadium` (`large`) | `building=stadium` (Stade olympique by name or OSM way 108505523) | `olympic_bowl`, `open_bowl`, `arena_dome` | param `style` |
| `olympic_tower` (`large`) | the building named *Tour de Montréal* | `leaning_concrete_mast` | inclined 165 m mast + cable fan; `lean` (deg) points at the stadium, set while the OSM layer is built |
| `gravestone` (`cemetery`) | generated on every `landuse=cemetery` polygon | `rounded_headstone`, `cross_stone`, `obelisk`, `flat_slab`, `granite_stele`, `mausoleum` | instanced library: rows along the long axis of the polygon, off roads and buildings, at most 20 000 per cemetery |

`building:part` outlines are used when they describe the tower: `to_guide` stores the (up to 10) parts inside the
outline in the `city:parts` string param (`[min_height, height, ring]`, relative to the footprint centroid) and
`build` stacks them as volumes (Place Victoria's podium + tower, BMO's stepped pyramid) when they cover half of the
outline and the tallest reaches 80 % of its height; otherwise the outline is extruded. A type may also pick its default variant from OSM
tags: override `AssetType.default_variant(osm_params, rng)` (`plan` calls it unless `city:variant` forces one).
Contact sheets: `scad-city sheet building_tower|building_large|stadium|gravestone`. Test areas: `downtown.ninja`
(Ville-Marie, 172 towers), `olympic.ninja` (Olympic Park), `mountain.ninja` (Mont-Royal and Notre-Dame-des-Neiges cemeteries); each
imports a few tiles of `build/osm/montreal/` through a folder of symlinks (`build/osm/<area>/t_*.json`) and is cropped with `select --keep-polygon`.

## Life: cars, trucks, people, squirrels, cats, boats, ducks (not in OpenStreetMap)

`import` also invents these, deterministically (seeded), as ordinary prims of `osm.usda` (`gen_car_*`, ...), so you can
deactivate any of them in the selection layer. All are instanced point types with **named variants** (colors / poses):

| type (layer) | variants | placement |
|---|---|---|
| `car` (vehicles) | compact_red, compact_silver, sedan_white/black/grey/blue, hatchback_white/green, suv_black/silver/white/burgundy, pickup_white/dark_blue, minivan_grey/white, taxi, police | both curbs of streets (gaps at junctions, hydrants, crossings, driveways; `OCCUPANCY_SCALE` in `assets/vehicles.py`), parking lots, a few driving in lanes |
| `truck` (vehicles) | delivery_van_white, post_van_red_white, box_truck_white/blue, semi_trailer_white, semi_container_green, garbage_truck_green, snow_plough_orange, cement_mixer | backed against industrial loading walls, curbside on busy streets, a few driving |
| `person` (people) | walker_red_coat/teal_coat/mustard/grey_parka, jogger_orange, kid_yellow/blue, elder_with_cane, cyclist, dog_walker, sitting_blue/orange | sidewalks, park lawns, benches (sitting), bus stops, in front of houses |
| `squirrel` (critters, x1.5) | grey/black x sitting, running, on_trunk | park lawns, tree trunks |
| `cat` (critters) | tabby_sitting, black_sitting, ginger_loaf, tuxedo_walking, white_sitting, grey_sleeping | in front of houses (stoops), park lawns |
| `boat` (boats) | kayak_red, kayak_yellow, canoe, pedal_boat (swan), small_motorboat, pleasure_cruiser (white, blue stripe, cabin), tour_boat | on water polygons (canal, basins), along the local axis of the water edge, >= 3 m from the quay walls, ~1 per 3,000 m2 of water; a third moored parallel to a quay; none near bridges (`assets/boats.py`: `AREA_PER_BOAT`) |
| `duck` (critters, x2.2) | mallard_drake, mallard_hen, mallard_dabbling, white_duck, duckling | groups of 2-5, 2-7 m off the banks (`assets/boats.py`) |

`boat` and `duck` declare `on_water = True` (an `AssetType` attribute): `plan.drop_in_water`, which skips instanced point props
standing in active water polygons (unless on a road/bridge corridor), leaves such types alone. Their models are authored with the
waterline at `water.WATER_LEVEL` (hulls reach ~0.12 m below it so they float instead of z-fighting with the foam / ripple slabs).
`scad-city sheet` draws a water-level slab under `on_water` types.

psc test block: ~580 cars, ~14 trucks, ~230 people, ~35 squirrels, ~25 cats on the ground, 10 boats, ~15 ducks on the canal (the whole area: ~1,500 cars, ~890 people, 7 boats, ~50 ducks). Preview a type with `scad-city sheet car -n 24 --png x.png`.
**Life above ground** is baked into the residential building mesh (`assets/building_residential.py`, `life()` / `roof_cat()`), not
generated as points: the facade code records a *perch* (`ctx.perches`: balcony floor at level k, top landing of each outside
staircase, second front step) right where it models that balcony / landing / stoop, and a deterministic rng (keyed by the
footprint) puts a few people (sitting on a stool, standing) and cats (on the balcony rail, on the landing, on the step, on the
flat roof inside the parapet) there, reusing `build_person` / `build_cat`. Because they are part of each variant's mesh they follow
variant switches and never float (balconies and stairs differ per variant); the price is that they cannot be deactivated one by one
(re-import / tune `P_*` in the module instead). psc test block: ~25 people and ~40 cats above ground. Not modeled: squirrels on
roofs, cats on back fences, cafe terraces.

## Animated sun (sunrise to sunset)

```sh
uv run scad-city sun --area psc [--date 2026-06-21] [--duration 30] [--fps 60] [-o build/psc/scene/sun.usda]
```

Computes the real solar path at the area's latitude/longitude (NOAA formulas; default date: summer solstice; Montreal:
sunrise 05:05 az 54, noon elevation 68 deg, sunset 20:46 az 306) and maps sunrise -> sunset onto frames
`0 .. duration*fps-1` (1799 by default), `timeCodesPerSecond = framesPerSecond = 60`. It writes two layers next to `scene.usda`:

- `sun.usda`: `over` prims of the scene's `DistantLight` (rotation, color from ~1900 K deep orange at the horizon to warm white
  ~5500 K at noon, intensity) and `DomeLight` (pink/purple at dawn and dusk, blue-white at noon), one time sample per frame;
- `scene_animated.usda`: the root layer to open: sublayers `sun.usda` (strongest) over `scene.usda`, plus the time metadata
  (a stage only reads the time metadata of its root layer, and `scene.usda` is left untouched);
- the same `sun.usda` carries the **lit windows**: see below.

`uvx ninja` builds both, and `renders/sun_strip.png` (8 frames across the day, labeled with local time and sun angles; `scad-city sun-strip
build/psc/scene/scene_animated.usda -o strip.png`). The opt-in `uvx ninja sun_gif` (or `scad-city sun-preview --area psc [--frames 48]
[-w 640] [--fps 12] [--camera /World/cameras/iso]`) renders 48 frames spread over the day into `renders/sun.gif`, a looping GIF kept under
3 MB. The 1800 frames are NOT rendered by default:

```sh
mkdir -p build/psc/renders/sun && /path/to/OpenUSD/bin/usdrecord --disableCameraLight --purposes render --camera /World/cameras/iso -w 1280 \
  --frames 0:1799 build/psc/scene/scene_animated.usda build/psc/renders/sun/frame.####.png
ffmpeg -framerate 60 -i build/psc/renders/sun/frame.%04d.png -c:v libx264 -pix_fmt yuv420p build/psc/renders/sun.mp4
```

(`SCAD_CITY_USD_ROOT` / `usd_root` sets the USD build; `scad-city render` is for single frames: `--frames` needs usdrecord directly.)

**Lit windows.** Every building variant writes, next to `/geo/mesh`, a second mesh `/geo/lit_windows`: about 40% of the window panes
(seeded), one emissive warm material (`/geo/lit_window_mat`, UsdPreviewSurface), `visibility = invisible`, so `scene.usda` looks as if
they did not exist. `scad-city sun` finds every such mesh in the scene (`lit_window_meshes` in the layer's `customLayerData`; 188 in `psc`) and
writes a `visibility.timeSamples` for each one on its `render/geo/lit_windows` path (lamps and poles: the same on `prototypes/<variant>/geo/lit_windows` of their instancer): `inherited` while the sun is lower than 6 degrees
(`LIT_ELEVATION` in `sun.py`), `invisible` otherwise. In `psc`: lit from frame 0 to 87, and from 1712 to 1799. To see it, render a frame near the end:

```sh
/path/to/OpenUSD/bin/usdrecord --disableCameraLight --purposes render --camera /World/cameras/close_street --frames 1790 \
  build/psc/scene/scene_animated.usda x.png
```

**Lit street lamps.** `street_lamp` (globes, cobra lens) and the `streetlight_arm` variant of `utility_pole` also write a `/geo/lit_windows`
mesh (a copy slightly larger than the visible globe, so no z-fighting; `Model.lit` in the asset code). They are
PointInstancer prototypes (not `instanceable`), so `scad-city sun` writes the visibility track directly on each prototype's
`geo/lit_windows` in `sun.usda`: every lamp of a variant lights together, and `scene.usda` is unchanged.
`lit_window_meshes` counts buildings plus lamp/pole prototypes.

## Cameras

`plan` computes the cameras from scene data only (`src/scad_city/cameras.py`) and `scene` writes them under `/World/cameras`;
`uvx ninja` renders one PNG for each (`renders/scene_<name>.png`, the overview is `scene.png`):

| camera | view |
|---|---|
| `iso` | overview, 3/4 view; the long axis of the boundary (minimum rotated rectangle) runs along the image width, fitted to building heights |
| `top` | map view straight down, same orientation |
| `canal` | eye 10 m over the water, looking along it, horizon in the upper third, the tallest waterside industrial building on one side |
| `landmark` | the most church-like civic building and its surroundings |
| `block` | mid-altitude oblique of the densest residential block |
| `close` | oblique view about 100 m from the point of interest (church or park), 35 degrees down |
| `close_street` | eye-level-ish view across the street with the densest group of poles and wires |

On a scene with terrain (`build/<area>/terrain.npy`) the cameras are fitted to points above the ground and aim at the
terrain height; heights are meters above the datum (z = 0 is 6 m above sea level, the St. Lawrence at Montreal).

`/World/backdrop` is a sky-colored wall and floor behind the table, so low cameras do not see an empty background. (The `close_street` render has a
transparent sky; composite it on a color if you need one.)

## README figures

`examples/render_readme_figures.py royal royal-mountain` renders `docs/images/royal-mountain.png` (Mont-Royal from downtown) from the built `royal` scene.
`examples/render_readme_figures.py psc [variants-church variants-residential override-nordelec]` renders the three illustrations of the README
into `docs/images/` from the built scene, using throwaway root layers in `build/readme_figures/<area>/` (nothing in `build/<area>` or `scenes/` is
edited): the variant grids switch the `variant` variant set of one building `render` prim; the override figure builds the Nordelec from its OSM parameters
in a scratch directory and re-points the `render` reference at it. The other README images are copies of the `uvx ninja` renders and contact
sheets, downscaled to 1200 px wide and palette-quantized.
## Another area

Every area has its own build dir, `build/<area>/` (`<area>` = the folder name in `scenes/`):

```sh
uv run scad-city download --area name --bbox S,W,N,E
uv run scad-city import --area name
uv run scad-city select --area name --keep-polygon "..."
uv run scad-city plan scenes/<name>/scene.usda     # writes build/<name>/scene.ninja + params/**
uvx ninja -f build/<name>/scene.ninja              # assets, layers, scene, sheets, renders
```

or copy `full.ninja` (it only sets `area = <name>`) and run `uvx ninja -f <copy>.ninja`.

**An island** (`scenes/<name>/showcase.txt` exists, as in `scenes/montreal/`): `plan` builds the tiles listed there in full detail, reads their
neighbours as context and gives every other tile a proxy-only tile layer; the scene does not sublayer the OSM layers; `import` only invents the fine
detail (`AssetType.detail`: back gardens) in the showcase tiles; the default target is the scene, `island` (proxy overview renders, `proxy_iso.png`,
`proxy_top.png`) and `showcase` (the tiles listed). `tile_<name>` builds one tile with its assets, `tiles` all of them. Details in
[`docs/DESIGN.md`](DESIGN.md#the-whole-island-montreal); `scripts/diorama.py` and `scripts/overview.py` render blocks and the whole island.

## Commands

`scad-city --help` lists them; each one has its own `--help`.

| command | purpose |
|---|---|
| `assets list` | registered asset types, in OSM matching order, with layer and kind |
| `assets describe TYPE` | params, layer, kind, OSM queries of an asset type |
| `download --area NAME --bbox S,W,N,E [--force]` | download and cache all raw OSM data of the bbox (Overpass): `build/osm/<area>.json` + `<area>.meta.json`; nothing is downloaded when the cache exists |
| `import --area NAME [--bbox S,W,N,E] [--format auto\|usda\|usdc] [--seed N]` | build `scenes/<area>/osm.usda` + `osm/<tile>.usdc` (one layer per 1 km tile) from the cache, one Overpass JSON or the tile folder `build/osm/<area>/` (flat guides for every element, plus generated trees/lamps/benches); downloads first if the cache is missing |
| `analyze --area NAME [--json FILE] [--top N]` | which asset type handles each cached OSM element; unhandled ones grouped by main tag (to find objects to model next) |
| `dem [--bbox S,W,N,E] [--step 10] [--force]` | download the NRCan MRDEM-30 bare-earth DTM window of the island into `build/dem/island.npy` (+ `.json`), once; ninja runs it before `plan`; the plan puts the scene on it (flat with a warning when it is missing) |
| `fetch ...` | deprecated: `download` + `import` |
| `select --area NAME [--keep-polygon "lat,lon ..."] [--deactivate P...] [--activate P...] [--set P param=value]` | edit the selection layer `scenes/<area>/scene.usda` without touching other opinions |
| `sun --area NAME [--date D] [--duration 30] [--fps 60]` | animated sun layer `sun.usda` + root `scene_animated.usda` (sunrise -> sunset, colors, intensity) |
| `sun-strip STAGE -o PNG [--frames 8]` | render frames spread over the animation into one labeled contact strip |
| `sun-preview [STAGE] [--area NAME] [-o GIF] [--frames 48] [-w 640] [--fps 12] [--camera CAM]` | render frames spread over the animation (one usdrecord run) into a looping GIF; `uvx ninja sun_gif` runs it |
| `plan scenes/<area>/scene.usda [-o build/<area>/scene.ninja] [--depfile F]` | compose the layer, randomize params, write `build/<area>/params/**.json` and the inner ninja file |
| `asset SPEC.json... (-o X.usda \| --outdir DIR)` | build assets (all variants) from param specs; run by ninja |
| `library SPEC.json -o X.usda` | same as `asset`, for shared instanced libraries (trees, lamps, ...) |
| `tile MANIFEST.json -o X.usda` | write the scene layer of one tile (`/World/tiles/<tile>/<layer>/...` referencing assets, plus the tile `proxy`) |
| `scene SCENE.json TILE_LAYER... -o X.usda` | scene root: sublayers, cameras, lights |
| `generate TYPE [-p k=v]... [--seed N] -o X.usda` | one standalone sample asset |
| `sheet [TYPE] [-n 12] [--seed N] [-p k=v]... [-o X.usda] [--png X.png] [--update X.usda]` | contact sheet of randomized samples; `--update` regenerates a sheet from the parameters stored in it |
| `render STAGE -o X.png [--camera /World/cameras/iso] [-w 1280] [--guides]` | render with `usdrecord` (Storm, `--purposes render`: the scene geometry, not the tile proxies); `--guides` also shows the flat OSM guides |
| `selection-view SCENE_JSON -o X.usda` | stage over the selection layer with cameras (ninja renders it as `selection.png`) |
| `regen FILE` | re-run the command stored in the file's layer metadata |
| `stats STAGE` | triangle count per scene layer (summed over tiles) and of the tile proxies |

Typical development loop for an asset type:

```sh
uv run scad-city sheet tree -n 12 --seed 1 --png build/sheets/tree.png   # look at it
uv run scad-city sheet --update build/sheets/tree.usda -p height=11       # tweak, same sheet
uv run scad-city sheet tree --seed 2 -o build/sheets/tree.usda            # new random draw
```

## USD structure

```
scenes/<area>/osm.usda                       sublayers osm/<tile>.usdc; carries origin / bbox / seed / command
scenes/<area>/osm/<tile>.usdc                /World/tiles/<tile> (Xform, kind assembly, translate = south-west corner)
                                             /<layer> (kind group) /<name>: Xform (city:asset, city:osmId, city:<param>...,
                                             tile-local meters) + child Mesh `guide` (purpose guide: flat polygon/ribbon/disc)
scenes/<area>/keep-polygon.usdc             generated by `select --keep-polygon`: active=false on whole tiles / layer scopes / features
scenes/<area>/scene.usda                     selection layer: sublayers osm.usda, `over`s (active=false, overrides),
                                             hand-added prims under their tile, /World/boundary (island meters)
build/<area>/assets/<type>/<tile>/<key>.usda interface layer: /<key> (kind = component) with a `variant`
                                      variant set (named variants: round, conifer_tall, ...); each variant
                                      payloads <key>.vN.usdc (N = variant index). Shared libraries of instanced types:
                                      assets/<type>/<type>.usda
build/<area>/assets/<type>/<tile>/<key>.vN.usdc  geometry of variant N: /geo/mesh (vertex colors, no materials); buildings add
                                             /geo/lit_windows (emissive material, invisible, switched on by sun.usda)
build/<area>/scene/tiles/<tile>.usda         tile + layer prims (purpose render, proxyPrim -> the tile proxy), <prim>/render
                                             references the asset, /World/tiles/<tile>/proxy (purpose proxy, no payload)
build/<area>/scene/scene.usda                sublayers: tile layers (strongest), selection layer (-> osm);
                                             /World/cameras/{iso,top,canal,landmark,block,close,close_street}, lights, backdrop
build/<area>/scene/{sun,scene_animated}.usda animated sun (+ lit windows) and its root layer
build/<area>/sheets/<type>.usda              contact sheet: /World/items/<label_variantname>, labels, cameras
```

- **Asset kinds.** *footprint* (buildings): one asset per footprint, variants are alternative
  styles on the same ground shape. *instanced* (tree, street_lamp, bench): one shared library
  per type; every `render` prim references it (`instanceable`) and picks a variant by name.
  *aggregate* (ground, water, stream, road, railway): one mesh per tile and layer, clipped at the tile edge (the cut is made by `plan`).
- **Scene layers** (the `<layer>` level under each tile): ground, water, waterways, railway, roads, industrial, civic, commercial, residential,
  vegetation, street_furniture, utilities, hv_lines, barriers, steps, leisure, vehicles, people, critters, boats,
  garden_ground, gardens. One prim per tile each; a tile's scene layer file holds all of them, so a tile can be muted, replaced or rebuilt alone.
- **Variants.** In usdview, select a tree's `render` prim and change its `variant` variant set: the
  geometry switches live. For a building, the variants share the same ground footprint.
- **Metadata** (so a stage can rebuild itself): asset root prims carry
  `customData["scad_city"] = {type, key, params, seed, ...}` (and per-variant params on
  `/<key>/geo`); scene prims carry the OSM id and params; every generated layer carries
  `customLayerData["scad_city"] = {command: [argv...], ...}`.
  `scad-city regen FILE` replays the stored command, `scad-city sheet --update FILE` rebuilds a
  sheet from its stored type / n / seed / overrides.

## Hiding one instanced point

Trees, lamps, cars... are PointInstancer points (`/World/tiles/<tile>/<layer>/<type>_instancer`, `ids` = OSM node id, else
`usdio.point_id`). In the selection layer `scenes/<area>/scene.usda`:

```usda
over "World" { over "tiles" { over "t_ep02_nm03" { over "vegetation" {
    over "tree_instancer" ( inactiveIds = [2401023344] ) { int64[] invisibleIds = [2401023345] }
} } } }
```
`ids` and the OSM id of every point (`city:osmIds`) can be read in the instancer. Deactivating the OSM prim (`select --deactivate node_123`) also
removes it, at the next plan.
