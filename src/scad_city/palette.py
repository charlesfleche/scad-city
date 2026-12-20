"""Shared colors (linear-ish 0-1 RGB) for the toy-diorama look: saturated pastels."""

from __future__ import annotations


def hex_color(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def shade(c, k: float):
    """Multiply a color by k (clamped)."""
    return tuple(min(1.0, max(0.0, v * k)) for v in c)


GROUND_BASE = hex_color("#d8c79a")
SOIL = hex_color("#8d6e4b")
WATER = hex_color("#4aa3d8")
WATER_DEEP = hex_color("#2f7fb5")
ASPHALT = hex_color("#585d6b")
SIDEWALK = hex_color("#c9c3b4")
RAIL_BED = hex_color("#8b8478")
RAIL = hex_color("#4a4a52")
ROOF = hex_color("#6f6a66")
TRUNK = hex_color("#7a5230")

LANDUSE = {
    "park": "#8fd16a", "garden": "#8fd16a", "grass": "#9ad77a", "recreation_ground": "#9ad77a",
    "playground": "#b7e07a", "pitch": "#6cc070", "forest": "#5fb35f", "wood": "#5fb35f",
    "village_green": "#8fd16a", "cemetery": "#9cc88a", "meadow": "#a5d982",
    "parking": "#9a9ca8", "industrial": "#bfae9a", "railway": "#a39b8f", "retail": "#e9c4c4",
    "commercial": "#e9d0c0", "residential": "#e6d9b8", "construction": "#d3b894",
    "brownfield": "#c9b48a", "default": "#ddd2b0",
}

BRICK = ["#c4553a", "#b8452f", "#d0694a", "#a8503c", "#cf7f55", "#c0613f"]
CREAM = ["#efdfb4", "#e8d3a0", "#f2e6c6", "#dcc79a"]
PASTEL = ["#f2a7a0", "#9fd0e8", "#f5d68a", "#b7e0a8", "#d9b3e6", "#f4b98a"]
INDUSTRIAL = ["#a85d45", "#8f9aa6", "#b9a68c", "#7d8a97"]
STONE = ["#c8c0ae", "#bdb5a2", "#d2cab8"]
LEAVES = ["#4fb85a", "#68c453", "#3fa66b", "#86cf4e", "#e0a43c"]

# --- building colors (appended) ---
TRIM_LIGHT = "#f4ebd3"
TRIM_STONE = "#d9cdb2"
GLASS = ["#3f5f80", "#4a6c8c", "#35557a"]
GLASS_WARM = "#e8c878"
DOORS = ["#3f6b4f", "#7a2f2f", "#2f4f7a", "#5a3d2b", "#c08a2c"]
AWNINGS = ["#d84a3a", "#2f9e8f", "#e8b030", "#3f78c8", "#e0703a"]
BRICK_FACTORY = ["#a8452f", "#94402c", "#b5573a", "#8a4a38", "#a05a3c"]
CONCRETE = ["#b8b2a4", "#a9b0b4", "#c4b9a0"]
COPPER = "#5fae98"
SLATE = "#5b6272"
TAR = "#6a6c76"
IRON = "#46464f"

# roof colors: light and colorful so the diorama reads from above
ROOFS_WARM = ["#c9805f", "#b8694a", "#cfa66e", "#b9a98c", "#9d958a"]       # terracotta, sand, warm grey
ROOFS_COOL = ["#5f7ea8", "#4f9a98", "#7b8aa4", "#8e9aa8", "#6f9e8c"]       # slate blue, teal, ...
ROOFS_BIG = ["#9c9084", "#b0a08a", "#a9674f", "#5f6168", "#74706c", "#8c5a48"]   # warm grey, beige, terracotta, tar paper

# --- Montreal / Pointe-Saint-Charles additions ---
BRICK_BROWN = ["#8c4a36", "#7d4232", "#94523b", "#86503e"]
BRICK_YELLOW = ["#d6b373", "#cfa968", "#dcc080"]
BRICK_DARK = ["#7a3b2e", "#6e3a30", "#84402f"]
LIMESTONE = ["#b8b4a8", "#aeaaa0", "#c2bdae", "#a9a79f"]       # grey Montreal limestone
LIMESTONE_WARM = ["#c9bfa6", "#bfb59c"]
TIN_ROOF = "#aeb7c0"        # silver tin roof (Quebec churches)
TIN_ROOF_DARK = "#8f98a3"
IRON_GREEN = "#2c4a3c"
IRON_BLACK = "#2a2a30"
CONCRETE_LIGHT = "#bdbab2"
CONCRETE_DARK = "#8f8d88"
HOLDS = ["#e63946", "#f4a261", "#ffd23f", "#2ec4b6", "#4361ee", "#9b5de5", "#f15bb5", "#80ed99"]
WOOD_POLE = "#6a5238"

# --- moodboard palette (docs/MOODBOARD.md section 4): Pointe-Saint-Charles materials in EoW saturation ---
BRICK = ["#a5503a", "#b0583f", "#9a4a36", "#b4613f", "#a85a42", "#ad5640"]            # red-orange
BRICK_BROWN = ["#7a4b3a", "#84523f", "#6e4334", "#8a5842"]
BRICK_YELLOW = ["#c9a66b", "#d0ad72", "#c4a062"]
BRICK_DARK = ["#7a3b2e", "#6e3a30", "#84402f"]
BRICK_FACTORY = ["#9a5a46", "#8f4f3c", "#a46248", "#95573f", "#9d5c44"]
PASTEL = ["#d8c9a6", "#cfd8c8", "#e0b8a8", "#b8c8d4", "#d9bfb0", "#c9d6b8"]  # muted clapboard siding
ROOFS_TAR = ["#5a5a5e", "#66666b", "#4f5258", "#6a655e", "#4c5160", "#74706c"]  # flat tar / slate roofs
SIDEWALK_WARM = "#cfc8ba"
LIMESTONE = ["#9a9a92", "#a6a69c", "#8f8f88", "#a2a198"]       # Saint-Charles grey cut stone
LIMESTONE_WARM = ["#b5ab94", "#aba18a"]
COPPER = "#6fa79a"                                              # green copper caps
SLATE = "#4c5160"                                               # slate gables
CONCRETE_LIGHT = "#c9c6bc"     # silo concrete
CONCRETE_DARK = "#a8a59a"      # stains / top ring
IRON_BLACK = "#2b2f2b"
IRON_GREEN = "#2b3a30"
