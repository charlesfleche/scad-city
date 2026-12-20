# scad-city-mailbox

Minimal external plugin for `scad-city`: adds a `post_box` asset type (OSM `amenity=post_box`).
See `docs/ADDING_AN_ASSET_TYPE.md` in the main repo.

```sh
uv run --with ./examples/scad-city-mailbox scad-city assets list
uv run --with ./examples/scad-city-mailbox scad-city sheet post_box -n 4 -o build/dev-plugin/post_box.usda
```
