# Third-party assets

| file | what | author | licence |
|---|---|---|---|
| `garden_gnome_4k.obj` | the garden gnome (Wavefront OBJ, 4k, 14,457 vertices, 30 units tall, no materials) | Bhargav Kubal, via [Poly Haven](https://polyhaven.com/a/garden_gnome) | CC0 1.0 (public domain) |

The scene does **not** convert the file: `scenes/placements.usda` places `garden_gnome`, whose library layer
(`build/<area>/assets/garden_gnome/`) *references* it directly, `@../../../../third-party/garden_gnome_4k.obj@</default_mesh_0>`,
and only authors a `displayColor` over it. USD reads the OBJ through a file-format plugin, `usdObj`, an example plugin of the
OpenUSD source tree. Tools that open the scene need its folder on the plugin path:

    export PXR_PLUGINPATH_NAME=$USD_ROOT/share/usd/examples/plugin/usdObj/resources

`scad-city render` (usdrecord) sets it from `usd_root` / `$SCAD_CITY_USD_ROOT`; for `usdview` export it yourself. The pip
`usd-core` used by the Python steps (plan, stats, cameras) has no OBJ plugin: the reference stays unresolved there, with a
USD warning, and nothing else is affected.
