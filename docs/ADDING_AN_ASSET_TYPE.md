# Adding an asset type

An *asset type* turns some OSM elements into 3D geometry: trees, lamps, churches, mailboxes...
It is one Python class. You describe (1) what to ask OpenStreetMap for, (2) which parameters
the SVG may carry, (3) how to randomize the rest, and (4) how to build the mesh. The rest of
the pipeline (SVG layer, culling, planning, ninja edges, variants, USD layers, contact sheet)
comes for free. A complete, tiny example is in `examples/scad-city-mailbox/`.

## Anatomy

```python
from scad_city.assets.base import AssetType, Param, Part
from scad_city.mesh import box, cylinder
from scad_city.palette import hex_color

class PostBox(AssetType):
    name = "post_box"            # unique; used in SVG (city:asset), file names, CLI
    layer = "street_furniture"   # scene/SVG layer; types may share a layer
    kind = "instanced"           # "footprint" | "instanced" | "aggregate"
    geometry = "point"           # OSM geometry wanted: "point" | "line" | "polygon"
    variant_count = 3            # variants exposed in the USD `variant` variant set
    svg_color = "#c8102e"        # how it looks in the SVG (humans only)
    params = [Param("height", float, 1.35, "Box height (m)", range=(1.2, 1.5)), ...]

    def overpass(self):  return ['node["amenity"="post_box"]']
    def match(self, tags): return tags.get("amenity") == "post_box"
    def build(self, params, variant, rng): ...   # -> list[Part]
```

| piece | what it does |
|---|---|
| `overpass()` | Overpass QL statements, **without** bbox or `;`. `scad-city fetch` unions the statements of every registered type, so a new type is fetched automatically. |
| `match(tags)` | Does an OSM element with these tags belong to this type? Types are tried in registry order and the **first match wins**: put specific types before generic ones (a church before a generic building). |
| `svg_params(tags)` | Optional. Params the SVG should record, read from OSM tags (e.g. `{"height": 12.0}` from `height=*` / `building:levels`). Only put what OSM actually knows here. |
| `to_svg(el, osm, proj)` | Turns the element into `Shape`s (kind, rings in local meters, params, OSM id). The base class does this from `geometry` + `svg_params()`; override for special cases (e.g. one shape per way segment). |
| `generate(shapes_by_asset, seed)` | Optional. Invent extra shapes from the other layers (the built-in lamps are spaced along roads, trees scattered in parks). |
| `randomize(svg_params, rng)` | Full parameter set. The default keeps SVG values and draws the others from each `Param` (`choices`, else `range`, else `default`). Override for dependent params. |
| `build(params, variant, rng)` | **footprint / instanced**: returns `Part(build123d_shape, rgb)` centred on the origin, z up, ground at z=0. For footprint types `params["footprint"]` holds the ground rings (centred on their centroid). |
| `build_aggregate(shapes, params, variant, rng, extent, water)` + `sample(rng)` | **aggregate** types (road, ground...): one mesh from all shapes of the layer. `sample()` supplies fake shapes for contact sheets. |

`Param(name, type, default, help, choices=None, range=None, from_svg=False, placement=False)`:

- `from_svg=True` marks params that the SVG is allowed to set. Anything else is decided at
  plan time by randomization.
- `placement=True` marks per-instance placement params (`angle` in degrees, `scale`): the scene
  layer applies them as a transform on the instance prim, not inside the shared geometry.
- `range` is `(min, max)`, used by `random()`; `choices` wins over `range`.

### Kinds

- **instanced**: one shared *library* asset with `variant_count` variants, referenced by every
  point in the scene (`instanceable = true`). Switch a single prim's variant live in usdview.
- **footprint**: one asset *per OSM shape*; variants are alternative styles on the same
  footprint, so switching never moves the walls.
- **aggregate**: the whole layer is one mesh (variants optional).

## How the SVG carries params

`scad-city svg` writes one Inkscape layer per scene layer. A shape looks like:

```xml
<circle id="post_box-node-123" cx="12.5" cy="-40" r="1" city:asset="post_box" city:id="node/123"
        city:p-angle="90"/>
```

`city:asset` selects the type, `city:id` is the stable OSM id (random streams are seeded from
it, so the same shape always gets the same look), and every `city:p-<name>` attribute is one
param the SVG knows. Anything missing is randomized by `plan`. You can edit these attributes by
hand, delete shapes, or draw new ones in Inkscape (a shape with `city:asset` and no `city:id`
gets an id from a hash of its geometry). Keep the SVG small: put *only* what OSM knows (height,
levels, kind), never random decisions.

## Iterating with contact sheets

```sh
uv run scad-city assets describe post_box                  # params and ranges as the CLI sees them
uv run scad-city sheet post_box -n 12 --seed 0 --png build/sheets/post_box.png
uv run scad-city sheet post_box -n 12 --seed 1 --png ...   # another random draw: look for ugly corner cases
uv run scad-city sheet post_box -p height=1.5              # force a param on every sample
uv run scad-city sheet --update build/sheets/post_box.usda -p width=0.6 --png ...   # tweak the same sheet
uv run scad-city generate post_box --seed 3 -o /tmp/p.usda # one standalone asset (prints triangles)
```

A sheet shows randomized samples in a grid (footprint types: every variant on several sample
footprints). Its parameters (type, n, seed, overrides) are stored in the file, which is what
`--update` and `scad-city regen` read back. The PNG needs `usdrecord` (see the README); without
it you still get the `.usda` to open in usdview. Building a type module also works as a
script: `python -m scad_city.assets.tree --param height=9 --seed 3 -o out.usda` (add the
`if __name__ == "__main__": script_main(MyType())` footer).

## Registering

**Built-in** (lives in this repository): put the class in `src/scad_city/assets/my_type.py` and
add `("my_type", "MyType")` to `BUILTIN` in `src/scad_city/registry.py`. The order of that list
is the OSM matching priority.

**Plugin** (separate package, nothing to change here): declare an entry point in your
`pyproject.toml`; the target may be the class or an instance:

```toml
[project.entry-points."scad_city.assets"]
post_box = "scad_city_mailbox.post_box:PostBox"
```

and run scad-city with the package installed alongside it:
`uv run --with ./examples/scad-city-mailbox scad-city assets list`. Plugin types are appended after
the built-ins (so built-ins win ties) and are picked up by `fetch`, `svg`, `plan`, `sheet` and the
ninja build alike. Re-run `fetch` + `svg` so the SVG contains the new shapes.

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
