# Island of Montreal: what OSM holds and what we do not generate yet

Source: Geofabrik `quebec-latest.osm.pbf` (2026-12-19 extract, 1.17 GB), cut with `scad-city extract` into
1 435 tile files (1.9 GB, `build/osm/montreal/<tile>.json`) covering `grid.ISLAND_BBOX`
(45.40..45.71 N, 73.98..73.47 W). That box is wider than the island: it also holds Laval, the Rivière des Prairies
north bank and the south shore from Longueuil to Kahnawake, so "km2" figures below are for the whole box
(about 1 380 km2 of land and water, island itself 483 km2). Counts are unique OSM elements (deduped over tiles).
Raw reports: `build/osm/montreal.analysis.txt` / `.json` (`scad-city analyze --area montreal --json ...`).

Totals: 8.2 M elements, 2.43 M tagged; 1.49 M tagged elements are matched by a registered asset type
(trees 371 k, roads 299 k, residential buildings 547 k, hydrants 32 k, stop signs 29 k, traffic signals 25 k...),
0.94 M are not. Most of the unhandled count is noise (511 k tagged nodes with only descriptive tags, 96 k crossings,
87 k footways, 41 k service roads that have no sidewalk/crossing geometry, 20 k kerbs, 30 k entrances, offices and
shops as plain nodes). The list below is about what is **visible from a distance** or **covers area**.

How we handle things today (so the gaps are clear): `ground` paints landuse/leisure/natural wood as flat colored
polygons; `water` handles `natural=water` and riverbank; `road` makes bridge decks as straight slabs between terrain
heights; buildings get a height from `height` or `building:levels` x 3.2 m, clamped to 60 storeys; no building has
a roof shape other than the generic ones.

## Ranked list of missing generators

Rank = visual weight on an island-wide view (area or "landmark" value), then count. Selectors use OSM tag syntax.

### 1. Motorways, interchanges, viaducts (A-15, A-20, A-40, A-13, A-25, A-520, Turcot, Dorval)
- Numbers: motorway 557 km in 2 193 ways, motorway_link 281 km in 3 196 ways, trunk 78 km + 43 km links,
  512 `highway=motorway_junction` nodes, 4 301 layered ways, bridges: motorway 339 ways / 55 km, links 199 / 15 km,
  trunk 71 / 10 km; tunnels: 23 motorway ways / 4.5 km. Lanes: 3 lanes (902 ways), 4 (690), 2 (436), 5 (109).
  Dual carriageways are two separate one-way ways, with a median that OSM does not draw.
- Today: `road` draws them as ordinary roads, with a flat bridge deck. No ramps climbing, no concrete piers, no
  sound walls, no median barrier, no overhead signs.
- Generator `motorway` (or extend `road`): selector `way[highway~"^(motorway|trunk)(_link)?$"]`.
  Params: lanes, oneway, layer, bridge, tunnel, `z0`/`z1` (heights from terrain at ends or `layer` x 6 m),
  `shoulder` (m), `median` (jersey barrier on the shared edge, detected where two one-way ways run within 15 m).
  Variants: `at_grade` (cut with embankment), `viaduct` (deck, parapet, pier every 30 m), `ramp` (links:
  height ramps linearly between its two ends, which are on different layers), `tunnel_portal` (U-trench
  at the ends of `tunnel=yes`). Extras: jersey barrier line, light poles every 40 m (reuse `street_lamp` with a
  cobra arm), overhead sign gantry at `motorway_junction` nodes (`man_made=gantry`: 147 ways).

### 2. River bridges and tunnels (Jacques-Cartier, Champlain, Honoré-Mercier, Victoria, Lafontaine, Concorde...)
- Numbers: 64 bridge ways longer than 500 m; longest 2.3 km (Estacade du Pont-Champlain); `man_made=bridge`
  680 polygons (2.1 km2) + 14 relations; `bridge:support=pier` 28; `bridge:structure` values beam/trestle/arch/cable-stayed.
  Bridges by class: footway 725 ways, cycleway 224, tertiary 188, secondary 192, primary 97.
- Today: a thick flat slab.
- Generator `bridge`: selector `way[bridge][bridge!=no]` + `man_made=bridge` polygons (deck outline) and
  `bridge:support` nodes. Params: structure (`beam`, `truss`, `arch`, `cable_stayed`, `suspension`),
  `span` (m), `deck_width`, `clearance` over water (default 12 m, 35 m for the shipping channel), `pier_spacing`.
  Variants: `girder_beam` (box girder + round piers), `truss` (Jacques-Cartier, Victoria: a steel truss of
  boxes), `cable_stayed` (Champlain: 2 pylons + fan of cables). Deck profile is an arch curve between the abutments
  so ramps meet the road; the same generator also takes `man_made=pier` (534) and `bridge:support`.

### 3. Rivers, shores, canals and the St Lawrence (the water is 25 % of the box)
- Numbers: `natural=water` 677 polygons / 407 km2; river polygons (`water=river`) 17 / 227 km2, lakes 19 / 160 km2,
  canals 13 / 11 km2, rapids polygons 3 / 5 km2 (Lachine rapids), basins 98, ponds 171; `waterway=river` lines
  2 982 km in 435 ways, streams 532 km (1 814 ways), canals 61 km, 12 dams, 19 lock gates, 74 rapids ways, 56 dykes,
  `man_made=quay` 29 + `pier` 41 polygons, 14 breakwaters, 20 lighthouse nodes, 9 wastewater plants.
- Today: `water` handles `natural=water` polygons. Missing: `waterway=stream/canal/drain/ditch` as lines
  (stream 1 814, ditch 124), shore treatment (rock riprap, quay walls on the Old Port and Lachine canal), dams
  and lock gates (Lachine canal, Seaway), rapids foam, and the `place=island` polygons (island = 798 km2,
  an inland-sea problem: land is whatever is not water).
- Generators: `stream` (line, width from tag or 2 m, ground-level channel cut into the terrain, banks),
  `shore` (the `natural=water` outline: `quay` | `riprap` | `beach` | `reeds`, chosen from neighbors:
  `man_made=quay`/`pier`, `natural=beach`, default riprap), `dam_lock` (`waterway=dam|lock_gate|weir`),
  `rapids` (`water=rapids` / `waterway=rapids`: animated foam bands as texture on the water mesh).
  Water level: constant 0 for the St Lawrence is fine at this scale; terrain dips under the water polygon.

### 4. Skyscrapers and tall buildings
- Numbers: 556 k buildings, 132 km2 footprint. With a `height` tag: 3 229; with `building:levels`: 29 791.
  Levels >= 10: 670, >= 20: 124, >= 30: 22, >= 40: 10. Height >= 30 m: 81, >= 60 m: 44, >= 100 m: 22, >= 150 m: 11
  (1250 René-Lévesque 199 m, Place Victoria 190 m, Tour CIBC 184 m, Tour de Montréal 165 m, Tour Deloitte 135 m...).
  689 buildings have height >= 30 m or >= 10 storeys.
- Today: `building_commercial` extrudes a facade with floors up to 60 storeys, same window style for all.
- Generator `tower` (selector `building` with `height>=60` or `building:levels>=18`, or `building=skyscraper`):
  Params: height, levels, footprint, `crown` (`flat`, `setback` stepped, `spire`, `pyramid`, `gable`), `podium_levels`
  (lower 3-6 floors wider, from `building:part` polygons, 2 324 exist), `facade` (`curtain` glass grid, `precast`),
  `mech_penthouse` (rooftop box and antennas, tie to `man_made=mast` nodes: 2 164).
  Variants by name: Place Ville Marie cruciform, 1000 de la Gauchetière (pyramid with a skating rink dome), Stade (see 5).
  Use `building:part` + `min_height` to build stepped volumes. Build as proxy first: a single box with `height`.

### 5. Large single buildings and landmarks (stadium, mall, hangar, hospital, university)
- Numbers: 859 buildings with footprint >= 10 000 m2, 250 >= 20 000 m2. Top: Bombardier Aéronautique 126 000 m2,
  CF Carrefour Laval 123 000, YUL terminal relation 117 000, Postes Canada 97 000, Place Rosemère 93 000, Galeries d'Anjou
  88 000, Carrefour Angrignon 86 000, Place Vertu 74 000, Stade olympique 63 000, Place Versailles 62 000.
  `shop=mall` polygons 81 (2.3 km2), 18 `leisure=stadium` (Olympique 63 k, Saputo 28 k, Molson 25 k, Centre Bell 15 k),
  `amenity=hospital` 50 polygons (3.4 km2: Douglas 633 k m2, Maisonneuve-Rosemont 222 k), universities 36 polygons
  (7.4 km2, McGill 5.9 km2 as a relation with its Mont-Royal campus), colleges 54, schools 888 polygons (13.8 km2) +
  `building=school` 846, 496 `building=roof/pavilion` shelters.
- Today: any `building=*` becomes the generic box with the OSM class; very large flat roofs look like boxes.
- Generators: `big_box` (selector `building` with area >= 8 000 m2 and class in retail/commercial/warehouse/industrial:
  flat roof with rooftop HVAC units from a seed, loading docks on the long sides (reuse `loading_dock`), parking
  from `amenity=parking` around it); `stadium` (selector `leisure=stadium` + `building=stadium`: params `shape`
  (`ellipse`, `bowl`, `rect`), `roof` (`open`, `dome`, `tower_lean`), `tiers`; named variant `olympic` = the leaning
  tower 165 m + ellipse bowl, `arena` = box with curved roof); `campus` (selector `amenity=university|college|hospital|school`
  polygons: lawn ground, paths, and tell buildings inside to use `civic` style); `mall` (`shop=mall`: big_box + roof lights).

### 6. Mont-Royal park, the cross and the cemeteries
- Numbers: cemeteries 61 `landuse=cemetery` polygons (5.1 km2) + 3 `amenity=grave_yard`: Notre-Dame-des-Neiges 1.26 km2,
  Mont-Royal 0.66 km2 (both on the mountain), Saint-François d'Assise 0.71 km2; 52 `historic=tomb`, 180 memorials.
  `leisure=park` 2 468 (48.7 km2), `natural=wood` 3 282 (158 km2), `landuse=forest` 63 (4.1 km2), scrub 747 (10 km2).
  The Mont-Royal cross: no distinctive tag in this extract (searching "cross" finds only churches and street names): place
  it by hand as `man_made=tower`/`memorial` node in the placement layer.
- Today: all of these are a flat green/grey polygon.
- Generators: `cemetery` (landuse=cemetery: grid/curved rows of gravestones (instances of 3 stone types) following
  the nearest road direction, trees, small chapels; params `density` 0.05/m2, `style` (`lawn`, `old` irregular));
  `forest` (natural=wood, landuse=forest: instances of 3-4 tree species with density, trunk-only proxy at distance;
  one generator drives 158 km2: must use point instancing, not geometry per tree); `scrub`/`grassland`
  (`natural=scrub|grassland|heath`: low bushes, meadow tone); `landmark` (an explicit node-based asset list: `cross`
  steel lattice, `chalet` on the summit, `observatory`).

### 7. Airport (YUL, Dorval)
- Numbers: `aeroway=aerodrome` 3 (31 km2), `apron` 39 polygons (1.4 km2), `terminal` 6, `hangar` 7, 9 runway ways
  (06R/24L 2 923 m x 61 m; 06L/24R 3 348 m; the rest are short grass/unpaved strips), 211 taxiways (30 km), 186 taxilanes (19 km),
  150 parking positions, 59 holding positions, 62 gates, 37 helipads, `highway=raceway` 13 ways (22 km, Circuit Gilles-Villeneuve).
- Today: nothing (they fall in unhandled; the terminal is a generic building).
- Generators: `runway` (line + width: asphalt, centerline dashes, threshold bars, designators from `ref`),
  `taxiway` (line, yellow center line, edge lights as emissive dots), `apron` (polygon: concrete slab, stand lines),
  `airport_terminal` (aeroway=terminal: wide low box with glass front, jet bridges at the gate nodes `aeroway=gate`),
  `hangar` (arched roof, door), `control_tower` (`aeroway=control_center` / `man_made=tower` + `tower:type=air_traffic_control`).
  `raceway` variant for `highway=raceway` (curbs red/white).

### 8. Golf courses
- Numbers: `leisure=golf_course` 35 polygons (26.4 km2), 357 tees, 125 greens, 40 fairways, 34 bunkers, 253 holes (lines),
  37 pins, 1 049 `natural=sand` polygons (0.33 km2, mostly bunkers), `golf=*` tags everywhere.
- Today: `ground` flat green.
- Generator `golf` : selector `leisure=golf_course` (area) + children `golf=fairway|green|tee|bunker|rough`: tone
  the polygons (fairway light, green bright, bunker sand), mound the green using a small height offset,
  trees along the `golf=hole` line, pin and flag on `golf=pin` nodes. Params: `style` (`parkland`, `links`), `tree_density`.
  Cheap and a big area win: 26 km2 plus all the greens/sand.

### 9. Farmland, orchards, greenhouses (West Island and Laval, 80 km2)
- Numbers: `landuse=farmland` 285 (80 km2), farmyard 159 (2.2 km2), meadow 89 (5.2), greenhouse_horticulture 14 (1.2),
  vineyard 7, orchard 8, 396 `building=greenhouse`, 378 `building=farm_auxiliary`, quarry 10 (7.1 km2), landfill 21 (3.3 km2),
  military 16 (6.4 km2), brownfield 197, construction 223 (5.6 km2).
- Today: `ground` colors `farmland`/`meadow` flat if in `LANDUSE_TAGS`; no relief.
- Generators: `farm_field` (selector `landuse=farmland|meadow`: row stripes (furrows) oriented along the longest edge,
  crop tone from `crop=`, hedge/tree line on the edge; instanced rows, no geometry per plant), `orchard`/`vineyard`
  (regular tree rows), `greenhouse` (selector `building=greenhouse`: gable glass roof), `quarry`/`landfill`
  (polygon cut into terrain or heaped; the terrain agent can displace by `depth`), `construction` (crane + fence, dirt tone).

### 10. Port, rail yards, industry, tanks
- Numbers: `landuse=railway` 20 polygons (7.6 km2: Taschereau, Côte-Saint-Luc yard, Longueuil yard), rail 1 135 km in 2 312 ways,
  subway 123 km, light_rail 128 km (REM), 138 platforms; 26 `railway=construction` ways.
  `landuse=industrial` 571 (118 km2), 374 `man_made=storage_tank` polygons (+ 91 `building=storage_tank`; existing `storage_tank` 342 handled),
  `man_made=works` 194 (8 km2), wastewater plants 9 (1.5 km2, Jean-R.-Marcotte), substations 107 (2.7 km2), 10 silos, 4 chimneys,
  9 cranes, 14 water_works, and the refineries of the east end (no `man_made=petroleum_well`/refinery tag counted: check the tank clusters).
- Today: rail lines and tank cylinders exist; the yards and the port are flat grey polygons.
- Generators: `rail_yard` (landuse=railway polygon: ballast bed with fan of parallel tracks, switches from the
  1 982 `railway=switch` nodes), `container_port` (landuse=port|industrial near water with `harbour=yes`: stacked container boxes
  in colored rows, gantry cranes along `man_made=quay`, grain silo cluster), `refinery` (works with many tanks, flare stack, pipe racks),
  `wastewater` (circular clarifiers from `man_made=clarifier` 4, rect basins), `chimney` (tall tapered cylinder with stripes, from
  `man_made=chimney` nodes/polygons), `crane` (tower crane).

### 11. Beaches, marinas, piers, parks furniture
- Numbers: `natural=beach` 20 polygons (0.09 km2, Plage de l'Île Notre-Dame, Parc-nature du Bois-de-l'Île-Bizard...), `natural=sand` 1 049,
  `leisure=marina` 35 (0.79 km2: Royal St-Lawrence Yacht Club 89 k m2, Vieux-Port, Lachine), `leisure=slipway` 42, 534 `man_made=pier`,
  `leisure=nature_reserve` 50 (72 km2), `boundary=protected_area` 13.5 km2, `natural=wetland` 421 (14 km2), 388 `natural=tree_row`,
  `leisure=pitch` 3 448 (5.8 km2), `leisure=swimming_pool` 1 772.
- Today: boats exist (`boats.py`); no marina layout, no sand, wetland as flat color.
- Generators: `marina` (floating pontoons as a comb of narrow boxes, boats instanced in slips, from `leisure=marina` polygon + `man_made=pier`),
  `beach` (sand tone + gentle slope + lifeguard chairs + umbrellas), `wetland` (water tone + reed clumps instanced), `tree_row`
  (line: trees every `spacing`), `pitch` (sport markings: soccer / baseball diamond / tennis from `sport=`, 3 448 pitches).

### 12. Roads as ribbons with relief: details that read from the air
- Numbers: residential 6 426 km (32 175 ways), service 6 661 km, footway 8 684 km (238 910 ways, mostly sidewalks), tertiary 1 532 km,
  cycleway 1 009 km, secondary 907 km, primary 319 km, pedestrian 53 km, track 387 km, 3 170 steps, 96 433 crossings, 31 704 hydrants.
- Today: `road` + `traffic` exist for the PSC test block; at island scale only the proxy matters.
- Generators / flags: `road_lod` (a single flat mesh per tile, no markings: the whole network is 25 000 km), `sidewalk_strip`
  (when `sidewalk=both` on the parent, generate from the street polygon instead of 87 k footway ways), `crossing_zebra` for
  the 96 k crossings only near the camera (instances as payload), `tunnel_mouth`, and `subway_entrance` (245 nodes: the glass canopy
  of Montréal's metro; 123 km of subway).

### 13. Rest: small, but cheap
- 245 `railway=subway_entrance` (kiosk, see 12), 345 street cabinets, 330 manholes, 1 601 surveillance cameras, 134 `man_made=tower` nodes,
  2 164 `man_made=mast` (handled as `radio_mast`), 20 lighthouse nodes, 6 water towers, 4 chimneys, 81 billboards, 102 totems, 33 town halls,
  62 galleries, 37 museums: all point-like. Each is a node-based asset (few variants, instanced). Do these only after 1-12 are placed.

## What the numbers say about the tile budget (1 km tiles)
- 1 435 tile files hold data. The densest tile holds about 55 000 element entries (48 500 nodes, 6 400 ways: `t_em04_np04`); the average
  tile holds 15 000 (1.9 GB over 1 435 files, with the 50 m margin and members repeated across tiles).
- Area by landuse inside the box: residential 433 km2, industrial 118, farmland 80, retail 29, commercial 18, grass 13; natural wood 158 km2,
  parks 49 km2, water 407 km2: a proxy that is blue/green/grey/sand by landuse class paints 90 % of the island correctly.
- Order to implement (cost/benefit): (4) tower proxy, (1) motorway + (2) bridges (what you see from the Mont-Royal
  belvedere), (3) shore/stream, (6) forest/cemetery instancing, (5) stadium + big_box, (7) airport, (8) golf, (9) farm_field,
  (10) rail_yard/port, then (11)-(13).
