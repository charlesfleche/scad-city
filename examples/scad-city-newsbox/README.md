# scad-city-newsbox

Minimal external plugin for `scad-city`: adds a `news_box` asset type (OSM `vending=newspapers`).
See `docs/ADDING_AN_ASSET_TYPE.md` in the main repo.

```sh
uv run --with ./examples/scad-city-newsbox scad-city assets list
uv run --with ./examples/scad-city-newsbox scad-city sheet news_box -n 4 -o build/dev-plugin/news_box.usda
```
