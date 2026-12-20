"""USD scaffolding of the tile hierarchy: /World/tiles/<tile>/<layer>/<prim>.

    def Xform "World" (kind = "group")
      def Xform "tiles" (kind = "group")
        def Xform "t_ep02_nm03" (kind = "assembly")      translate = south-west corner of the tile (island meters)
          def Xform "buildings" (kind = "group")          one per scene layer (`registry.layers()`)
            def Xform "way_123" (kind = "group") ...      one per OSM element, geometry in TILE-LOCAL meters

Both the OSM layers (`guide.py`) and the generated tile layers (`usdio.write_tile_layer`) define these
prims with identical values, so each file composes on its own and together they agree.
"""

from __future__ import annotations

from collections.abc import Iterable

from pxr import Sdf

from . import grid, usdio


def define_tile(layer: Sdf.Layer, tile: str, layer_names: Iterable[str] = ()) -> Sdf.PrimSpec:
    """`def` /World, /World/tiles, the tile (translated to its south-west corner) and the given layer prims."""
    for path, kind in (("/World", "group"), (f"{grid.TILES_ROOT}", "group")):
        usdio.sdf_prim(layer, path, "Xform").kind = kind
    spec = usdio.sdf_prim(layer, grid.tile_prim_path(tile), "Xform")
    spec.kind = "assembly"
    ox, oy = grid.origin_of_name(tile)
    if "xformOp:translate" not in spec.attributes and (ox or oy):  # idempotent: the selection layer may add to a tile
        usdio.sdf_xform_ops(spec, (ox, oy, 0.0))
    for name in layer_names:
        define_layer_prim(layer, tile, name)
    return spec


def define_layer_prim(layer: Sdf.Layer, tile: str, name: str) -> Sdf.PrimSpec:
    spec = usdio.sdf_prim(layer, f"{grid.tile_prim_path(tile)}/{name}", "Xform")
    spec.kind = "group"
    return spec
