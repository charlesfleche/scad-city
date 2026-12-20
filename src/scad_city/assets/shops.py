"""Shops and food: storefront signs attached to the nearest building facade, café / restaurant terraces
on the sidewalk in front of them, and loading-dock markers.

`ShopSign` is an instanced prop whose origin is a point of the facade (front = outward normal). The
facade is found while the osm layer is built (nearest wall that is not shared with another building).
Cafés, restaurants, bars and pubs also get a `TerraceSet` (tables + chairs + umbrella) in front.
"""

from __future__ import annotations

import math

from ..mesh import Model
from ..util import make_rng
from .base import Param, Shape
from .props import Prop, c, facade, locate, placement
from .street_util import facing_angle

FOOD = {"restaurant", "cafe", "bar", "pub", "fast_food", "ice_cream", "biergarten"}
CATEGORY = {
    "coffee_cup": {"cafe", "coffee", "tea"},
    "croissant": {"bakery", "pastry", "confectionery", "chocolate"},
    "scissors": {"hairdresser", "beauty", "barber", "tailor", "clothes", "fashion"},
    "burger": {"fast_food", "ice_cream"},
    "fork_and_knife": {"restaurant", "food_court", "caterer"},
    "beer_mug": {"bar", "pub", "alcohol", "biergarten", "brewery", "wine"},
    "shopping_basket": {"convenience", "supermarket", "greengrocer", "deli", "butcher", "general", "grocery", "variety_store",
                        "seafood", "farm"},
    "bicycle": {"bicycle"},
    "medical_cross": {"pharmacy", "chemist", "optician", "doctors", "dentist", "clinic", "hearing_aids", "medical_supply"},
    "wrench": {"car_repair", "car", "hardware", "tyres", "doityourself", "car_parts", "locksmith"},
}
VARIANTS = ["coffee_cup", "croissant", "scissors", "burger", "fork_and_knife", "beer_mug", "shopping_basket", "bicycle",
            "medical_cross", "wrench", "awning_red", "awning_teal", "awning_yellow", "chalkboard_sign"]
SHOP_AMENITY = FOOD | {"pharmacy", "dentist", "doctors", "clinic", "car_wash", "veterinary", "bank"}


def category(tags: dict) -> str:
    for k in ("shop", "amenity", "craft", "office"):
        if tags.get(k):
            return tags[k]
    return ""


class ShopSign(Prop):
    name = "shop_sign"
    variant_names = VARIANTS
    variant_count = len(VARIANTS)
    guide_color = "#e8b030"
    guide_radius = 0.7
    params = placement([Param("cat", str, "", "OSM category (shop / amenity value)", from_osm=True)])

    def overpass(self):
        return ['nwr["shop"]', 'nwr["amenity"~"^(restaurant|cafe|bar|pub|fast_food|ice_cream|pharmacy|biergarten)$"]']

    def match(self, tags):
        if tags.get("shop") and tags["shop"] not in ("vacant", "no", "yes") and not tags.get("disused:shop"):
            return True
        return tags.get("amenity") in SHOP_AMENITY and tags.get("amenity") != "bank"

    def variant_for(self, tags):
        cat = category(tags)
        for v, cats in CATEGORY.items():
            if cat in cats:
                return v
        rng = make_rng("shop", tags.get("name", ""), cat)
        return rng.choice(["awning_red", "awning_teal", "awning_yellow", "chalkboard_sign"])

    def to_guide(self, el, osm, proj):
        pt = locate(el, osm, proj)
        if pt is None:
            return []
        tags = el.get("tags", {})
        f = facade(osm, proj, pt.x, pt.y)
        if f is None:
            return []
        (qx, qy), (nx, ny) = f
        v = self.variant_for(tags)
        p = {"variant": v, "angle": facing_angle(nx, ny), "cat": category(tags)}
        return [Shape("point", [[(round(qx + nx * 0.02, 2), round(qy + ny * 0.02, 2))]], p, f"{el['type']}/{el['id']}", self.name)]

    # ---- icons, drawn on a board in the YZ plane (u = along +Y, v = up) ---------------------------
    def build(self, params, variant, rng):
        m = Model()
        name = VARIANTS[variant]
        if name.startswith("awning"):
            return self._awning(m, name)
        if name == "chalkboard_sign":
            return self._chalkboard(m)
        BOARD = {"coffee_cup": "#6b4a30", "croissant": "#2f7a57", "scissors": "#7a3f9e", "burger": "#d84a3a",
                 "fork_and_knife": "#a8352a", "beer_mug": "#2f4f7a", "shopping_basket": "#2f9e6f", "bicycle": "#e0703a",
                 "medical_cross": "#f4f1e6", "wrench": "#3f78c8"}[name]
        zc, yc = 3.15, 0.95
        steel = c("#2a2a2e")
        m.bar(steel, (0.0, 0.02, zc + 0.35), (0.0, yc + 0.05, zc + 0.5), 0.05, 0.05)  # bracket arm
        m.bar(steel, (0.0, 0.02, zc - 0.55), (0.0, yc - 0.3, zc - 0.05), 0.04, 0.04)
        for u in (-0.38, 0.38):  # chains
            m.bar(steel, (0, yc + u, zc + 0.45), (0, yc + u, zc + 0.5), 0.02, 0.02)
        m.box(c(BOARD), -0.06, 0.06, yc - 0.5, yc + 0.5, zc - 0.5, zc + 0.5)  # board
        m.box(c("#f4f1e6") if name != "medical_cross" else c("#2f9e6f"), -0.075, 0.075, yc - 0.46, yc - 0.42, zc - 0.46, zc + 0.46)
        for side in (-1, 1):
            self._icon(m, name, side, yc, zc)
        return m.parts()

    @staticmethod
    def _pl(m, side, yc, zc):
        """Helpers drawing flat shapes on the board face `side` (+1 / -1)."""
        x0 = 0.06 * side
        t = 0.03 * side

        def box(col, u0, u1, v0, v1):
            m.box(c(col), min(x0, x0 + t), max(x0, x0 + t), yc + u0, yc + u1, zc + v0, zc + v1)

        def disc(col, u, v, r, n=10, thick=0.03):
            m.tube(c(col), (x0, yc + u, zc + v), (x0 + t, yc + u, zc + v), r, n=n)

        def seg(col, a, b, w=0.05, r=None):
            m.tube(c(col), (x0 + t * 0.5, yc + a[0], zc + a[1]), (x0 + t * 0.5, yc + b[0], zc + b[1]), r or w / 2, n=5)
        return box, disc, seg

    def _icon(self, m, name, side, yc, zc):
        box, disc, seg = self._pl(m, side, yc, zc)
        W = "#f4f1e6"
        if name == "coffee_cup":
            box(W, -0.2, 0.18, -0.25, 0.12)
            box("#6b4a30", -0.2, 0.18, 0.1, 0.12)
            box(W, 0.18, 0.3, -0.12, 0.0)
            box("#6b4a30", 0.19, 0.25, -0.1, -0.02)
            box(W, -0.32, 0.32, -0.32, -0.25)
            seg(W, (-0.1, 0.2), (-0.05, 0.3), 0.04)
            seg(W, (0.08, 0.2), (0.13, 0.32), 0.04)
        elif name == "croissant":
            pts = [(-0.34, -0.12), (-0.2, 0.08), (0.0, 0.16), (0.2, 0.08), (0.34, -0.12)]
            for i, (a, b) in enumerate(zip(pts, pts[1:])):
                seg("#f2b84a", a, b, 0.2 if i in (1, 2) else 0.13)
            for a in (-0.1, 0.1):
                seg("#d98b2a", (a - 0.04, 0.0), (a + 0.04, 0.2), 0.03)
        elif name == "scissors":
            seg(W, (-0.3, -0.3), (0.25, 0.32), 0.05)
            seg(W, (0.3, -0.3), (-0.25, 0.32), 0.05)
            disc(W, -0.26, -0.3, 0.12)
            disc("#7a3f9e", -0.26, -0.3, 0.06)
            disc(W, 0.26, -0.3, 0.12)
            disc("#7a3f9e", 0.26, -0.3, 0.06)
        elif name == "burger":
            box("#f2b84a", -0.3, 0.3, 0.0, 0.07)  # (flat bun halves)
            m.blob(c("#f2b84a"), (0.06 * side, yc, zc + 0.16), 0.035, 0.32, 0.17, n=8, rings=3)
            box("#6b3b22", -0.32, 0.32, -0.02, 0.06)
            box("#8fd16a", -0.34, 0.34, -0.08, -0.02)
            box("#f2c230", -0.3, 0.3, -0.12, -0.08)
            box("#f2b84a", -0.3, 0.3, -0.24, -0.12)
        elif name == "fork_and_knife":
            box(W, -0.27, -0.23, -0.34, 0.1)
            for u in (-0.32, -0.25, -0.18):
                box(W, u - 0.015, u + 0.015, 0.1, 0.34)
            box(W, -0.32, -0.18, 0.06, 0.14)
            box(W, 0.2, 0.24, -0.34, 0.12)
            box(W, 0.24, 0.34, -0.02, 0.34)
        elif name == "beer_mug":
            box("#f2c230", -0.22, 0.14, -0.3, 0.14)
            box(W, -0.24, 0.16, 0.14, 0.22)
            for u in (-0.15, 0.0, 0.1):
                m.blob(c(W), (0.07 * side, yc + u, zc + 0.26), 0.04, 0.09, 0.08, n=6, rings=2)
            box(W, 0.14, 0.3, -0.16, -0.1)
            box(W, 0.26, 0.32, -0.16, 0.06)
            box(W, 0.14, 0.3, 0.0, 0.06)
        elif name == "shopping_basket":
            seg(W, (-0.3, 0.0), (-0.22, -0.3), 0.06)
            seg(W, (0.3, 0.0), (0.22, -0.3), 0.06)
            box(W, -0.34, 0.34, -0.04, 0.04)
            box(W, -0.24, 0.24, -0.32, -0.26)
            seg(W, (-0.3, 0.02), (0.0, 0.32), 0.05)
            seg(W, (0.3, 0.02), (0.0, 0.32), 0.05)
        elif name == "bicycle":
            for u in (-0.22, 0.22):
                disc(W, u, -0.15, 0.17)
                disc("#e0703a", u, -0.15, 0.12)
            seg(W, (-0.22, -0.15), (0.0, 0.05), 0.04)
            seg(W, (0.0, 0.05), (0.22, -0.15), 0.04)
            seg(W, (-0.22, -0.15), (0.05, -0.15), 0.04)
            seg(W, (0.14, 0.1), (0.22, -0.15), 0.04)
            box(W, 0.08, 0.2, 0.09, 0.13)
        elif name == "medical_cross":
            box("#2f9e6f", -0.1, 0.1, -0.34, 0.34)
            box("#2f9e6f", -0.34, 0.34, -0.1, 0.1)
        elif name == "wrench":
            seg(W, (-0.28, -0.3), (0.12, 0.1), 0.09)
            disc(W, 0.18, 0.18, 0.17)
            box("#3f78c8", 0.1, 0.3, 0.2, 0.36)

    def _awning(self, m, name):
        cols = {"awning_red": ("#d84a3a", "#f4f1e6"), "awning_teal": ("#2f9e8f", "#f4f1e6"),
                "awning_yellow": ("#e8b030", "#3f78c8")}[name]
        W, n = 3.4, 8
        for i in range(n):
            x0 = -W / 2 + W * i / n
            x1 = x0 + W / n
            m.solid(c(cols[i % 2]), [(x0, 0.0, 3.1), (x1, 0.0, 3.1), (x1, 1.3, 2.55), (x0, 1.3, 2.55),
                                    (x0, 0.0, 3.0), (x1, 0.0, 3.0), (x1, 1.3, 2.45), (x0, 1.3, 2.45)],
                    [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 3, 7, 4]])
            m.box(c(cols[i % 2]), x0, x1, 1.3, 1.34, 2.3, 2.55)  # valance
        for sx in (-W / 2, W / 2):
            m.bar(c("#2a2a2e"), (sx, 0.02, 2.95), (sx, 1.25, 2.5), 0.04, 0.04)
        m.box(c("#2a2a2e"), -W / 2, W / 2, 0.0, 0.12, 3.1, 3.55)  # fascia board
        m.box(c(cols[1]), -W / 2 + 0.3, W / 2 - 0.3, 0.12, 0.15, 3.18, 3.48)
        m.box(c(cols[0]), -W / 2 + 0.5, W / 2 - 0.5, 0.15, 0.17, 3.28, 3.38)
        return m.parts()

    def _chalkboard(self, m):
        wood, black = c("#8a6845"), c("#2a3a34")
        for sx in (-0.3, 0.3):
            m.bar(wood, (sx, -0.45, 0.0), (sx, 0.0, 0.95), 0.05, 0.05)
            m.bar(wood, (sx, 0.45, 0.0), (sx, 0.0, 0.95), 0.05, 0.05)
        m.bar(wood, (-0.32, 0.0, 0.5), (0.32, 0.0, 0.5), 0.04, 0.04)
        for sy in (-1, 1):
            m.solid(black, [(-0.28, sy * 0.4 + sy * 0.03, 0.12), (0.28, sy * 0.4 + sy * 0.03, 0.12), (0.28, sy * 0.03, 0.9),
                            (-0.28, sy * 0.03, 0.9), (-0.28, sy * 0.4, 0.1), (0.28, sy * 0.4, 0.1), (0.28, 0.0, 0.88),
                            (-0.28, 0.0, 0.88)],
                    [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 3, 7, 4]])
        for k, w in enumerate((0.36, 0.28, 0.4)):
            m.box(c("#f4f1e6"), -w / 2, w / 2, 0.215 - 0.02 * k, 0.24 - 0.02 * k, 0.6 - k * 0.12, 0.64 - k * 0.12)
        return m.parts()


class TerraceSet(Prop):
    name = "terrace_set"
    variant_names = ["bistro_set_red_umbrella", "bistro_set_teal_umbrella", "bistro_set_open", "long_table_benches"]
    variant_count = 4
    guide_color = "#d84a3a"
    guide_radius = 1.4
    DENSITY = {"cafe": 0.9, "restaurant": 0.8, "bar": 0.6, "pub": 0.7, "biergarten": 1.0, "fast_food": 0.2, "ice_cream": 0.5}

    def match(self, tags):
        return False  # only generated

    def overpass(self):
        return []

    def generate(self, shapes_by_asset, seed):
        out = []
        for s in shapes_by_asset.get("shop_sign", []):
            cat = s.params.get("cat", "")
            if make_rng(seed, "terrace", s.id).random() > self.DENSITY.get(cat, 0.0):
                continue
            a = math.radians(float(s.params.get("angle", 0.0)))
            nx, ny = -math.sin(a), math.cos(a)
            x, y = s.rings[0][0]
            rng = make_rng(seed, "terrace", s.id, "v")
            out.append(Shape("point", [[(round(x + nx * 2.3, 2), round(y + ny * 2.3, 2))]],
                             {"angle": s.params.get("angle", 0.0), "variant": rng.choice(self.get_variant_names())},
                             f"gen/terrace/{s.id}", self.name))
        return out

    @staticmethod
    def _table(m, x, y, col="#f4f1e6", top="#8a6845"):
        m.cyl(c(top), x, y, 0.38, 0.38, 0.72, 0.77, n=8, bottom=True)
        m.cyl(c("#2a2a2e"), x, y, 0.04, 0.04, 0.0, 0.72, n=5)
        m.cyl(c("#2a2a2e"), x, y, 0.22, 0.22, 0.0, 0.04, n=6)

    @staticmethod
    def _chair(m, x, y, face, col="#2f4f7a"):
        ca, sa = math.cos(face), math.sin(face)
        rot = lambda u, v: (x + u * ca - v * sa, y + u * sa + v * ca)
        for u, v in ((-0.17, -0.17), (0.17, -0.17), (-0.17, 0.17), (0.17, 0.17)):
            px, py = rot(u, v)
            m.bar(c("#2a2a2e"), (px, py, 0.0), (px, py, 0.45), 0.03, 0.03)
        m.box(c(col), x - 0.2, x + 0.2, y - 0.2, y + 0.2, 0.43, 0.48)  # seat
        corners = [rot(-0.2, 0.2), rot(0.2, 0.2)]
        m.box(c(col), min(p[0] for p in corners) - 0.02, max(p[0] for p in corners) + 0.02,
              min(p[1] for p in corners) - 0.02, max(p[1] for p in corners) + 0.02, 0.5, 0.88)  # backrest

    def build(self, params, variant, rng):
        m = Model()
        if variant == 3:
            m.box(c("#c9a06a"), -1.1, 1.1, -0.4, 0.4, 0.72, 0.78)
            for sy in (-0.7, 0.7):
                m.box(c("#b98b56"), -1.0, 1.0, sy - 0.17, sy + 0.17, 0.42, 0.47)
            for sx in (-0.8, 0.8):
                m.box(c("#6d5238"), sx - 0.05, sx + 0.05, -0.7, 0.7, 0.0, 0.42)
                m.box(c("#6d5238"), sx - 0.05, sx + 0.05, -0.05, 0.05, 0.42, 0.72)
            return m.parts()
        for tx in (-0.9, 0.9):
            self._table(m, tx, 0.0)
            self._chair(m, tx - 0.6, 0.0, math.pi / 2, "#2f4f7a" if tx < 0 else "#d84a3a")
            self._chair(m, tx + 0.6, 0.0, -math.pi / 2, "#2f4f7a" if tx < 0 else "#d84a3a")
        if variant in (0, 1):
            col = ("#d84a3a", "#2f9e8f")[variant]
            m.cyl(c("#8a6845"), 0, -0.7, 0.04, 0.04, 0.0, 2.3, n=5)
            m.cyl(c(col), 0, -0.7, 1.7, 0.05, 2.1, 2.6, n=8, bottom=True)
            m.cyl(c("#f4f1e6"), 0, -0.7, 1.72, 1.6, 2.05, 2.1, n=8)
            m.box(c("#5a5f68"), -0.3, 0.3, -1.0, -0.4, 0.0, 0.06)
        return m.parts()


class LoadingDock(Prop):
    name = "loading_dock"
    variant_names = ["grey_roll_up_door", "yellow_roll_up_door", "open_dark_bay"]
    variant_count = 3
    guide_color = "#f2c230"
    guide_radius = 1.2
    TAGS = {"amenity": {"loading_dock"}}

    def to_guide(self, el, osm, proj):
        pt = locate(el, osm, proj)
        f = facade(osm, proj, pt.x, pt.y, maxd=20.0, clear=3.0) if pt else None
        if f is None:
            return []
        (qx, qy), (nx, ny) = f
        return [Shape("point", [[(round(qx, 2), round(qy, 2))]], {"angle": facing_angle(nx, ny)}, f"{el['type']}/{el['id']}", self.name)]

    def build(self, params, variant, rng):
        m = Model()
        conc, bump, yel = c("#b9b4a6"), c("#2a2a2e"), c("#f2c230")
        m.box(conc, -1.9, 1.9, 0.0, 1.4, 0.0, 1.1)  # raised apron
        m.box(c("#cfc9b9"), -1.9, 1.9, 0.0, 1.4, 1.1, 1.15)
        m.box(yel, -1.9, 1.9, 1.38, 1.42, 1.1, 1.15)
        for sx in (-1.2, 1.2):
            m.box(bump, sx - 0.2, sx + 0.2, 1.4, 1.52, 0.5, 0.9)  # rubber bumpers
        for sx in (-1.7, 1.7):
            m.cyl(yel, sx, 1.55, 0.09, 0.09, 0.0, 0.9, n=6)
        # door frame and roll-up door above the apron
        m.box(c("#8f959e"), -1.45, 1.45, 0.0, 0.14, 1.15, 4.3)
        if variant == 2:
            m.box(c("#1f2227"), -1.3, 1.3, 0.14, 0.16, 1.15, 4.0)
        else:
            col = c("#aeb4bc") if variant == 0 else c("#e8b030")
            for k in range(8):
                z0 = 1.15 + k * 0.36
                m.box(col if k % 2 == 0 else c("#9aa0a8") if variant == 0 else c("#d49f26"), -1.3, 1.3, 0.14, 0.2, z0, z0 + 0.34)
        m.bar(c("#2a2a2e"), (1.7, 0.1, 4.3), (1.7, 0.7, 4.5), 0.05, 0.05)
        m.box(c("#ffe9a6"), 1.55, 1.85, 0.6, 0.9, 4.45, 4.55)
        return m.parts()
