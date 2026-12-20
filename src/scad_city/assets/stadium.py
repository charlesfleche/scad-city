"""Stadiums and arenas (`building=stadium`), and the leaning tower of the Olympic Stadium (Tour de Montreal).

`Stadium` has three named variants: `olympic_bowl` (concrete ribbed oval, white fabric roof ring, selected for the
Stade olympique: OSM way 108505523 / name), `open_bowl` (stands round a green field, floodlight masts: Saputo,
Molson) and `arena_dome` (a boxy arena with a shallow curved roof: Centre Bell). `OlympicTower` is the 165 m
tower leaning 45 degrees over the stadium (`building=office` named Tour de Montreal): a tapering inclined
concrete mast with its cable fan; `to_guide` records the direction of the stadium (`lean`, degrees).
Both are footprint types, stylized, a couple of thousand triangles.
"""

from __future__ import annotations

import math

from shapely.affinity import scale as sscale
from shapely.geometry import Polygon

from ..mesh import flat_parts
from ..palette import hex_color, shade
from ..trim import extrude_geom_nb
from .base import Param, Part
from .building import BuildingBase, Builder, footprint_polygon, mrr_info

C = hex_color
STADIUM_STYLES = ["olympic", "open", "arena"]
VARIANTS = ["olympic_bowl", "open_bowl", "arena_dome"]
OLYMPIC_STADIUM_ID = 108505523
OLYMPIC_TOWER_ID = 20213158


class Stadium(BuildingBase):
    name = "stadium"
    layer = "large"
    height_range = (20.0, 45.0)
    palette = ["#bdb9b0"]
    guide_color = "#7aa0c8"
    min_area = 500.0
    sample_scale = 6.0
    variant_count = len(VARIANTS)
    variant_names = list(VARIANTS)

    def __init__(self):
        super().__init__()
        self.params.append(Param("style", str, "open", "olympic (ribbed concrete bowl + fabric roof), open (stands round a pitch), arena",
                                 choices=STADIUM_STYLES, from_osm=True))

    def match(self, tags):
        return tags.get("building") == "stadium"

    def osm_params(self, tags):
        out = super().osm_params(tags)
        text = (tags.get("name", "") + " " + tags.get("alt_name", "")).lower()
        if "olympi" in text:
            out["style"] = "olympic"
        elif "centre bell" in text or "arena" in text or "aréna" in text or "colisée" in text:
            out["style"] = "arena"
        else:
            out["style"] = "open"
        return out

    def to_guide(self, el, osm, proj):
        shapes = super().to_guide(el, osm, proj)
        for s in shapes:
            if el.get("id") == OLYMPIC_STADIUM_ID:
                s.params["style"] = "olympic"
        return shapes

    def default_variant(self, osm_params, rng):
        return {"olympic": 0, "open": 1, "arena": 2}.get(osm_params.get("style", "open"), 1)

    def style(self, poly, variant, rng):
        return None

    def build_detailed(self, poly, h, variant, rng):
        style = ["olympic", "open", "arena"][variant % 3]
        params = getattr(self, "params_now", {})
        if not params.get("height") or float(params.get("height") or 0) < 8:
            h = {"olympic": 52.0, "open": 24.0, "arena": 32.0}[style]
        parts: list[Part] = []
        b = Builder()
        {"olympic": self.olympic, "open": self.open_bowl, "arena": self.arena}[style](parts, b, poly, h, rng)
        return parts + b.parts()

    # ---- helpers ---------------------------------------------------------------
    @staticmethod
    def ring_points(poly, n):
        ext = poly.exterior
        pts = [ext.interpolate(i / n, normalized=True) for i in range(n)]
        c = poly.centroid
        out = []
        for p in pts:
            dx, dy = p.x - c.x, p.y - c.y
            d = math.hypot(dx, dy) or 1.0
            out.append((p.x, p.y, dx / d, dy / d))
        return out

    def olympic(self, parts, b, poly, h, rng):
        concrete, dark, fabric = C("#cfcac0"), C("#a9a59c"), C("#f4f1ea")
        c = poly.centroid
        # flared wall: three stepped rings (wide base, leaning in), like the sloped bowl
        rings = [(poly, 0.0, h * 0.35), (sscale(poly, 0.94, 0.94, origin=c), h * 0.35, h * 0.7), (sscale(poly, 0.88, 0.88, origin=c), h * 0.7, h)]
        for i, (g, z0, z1) in enumerate(rings):
            for s in extrude_geom_nb(g, z0, z1, top=False):
                parts.append(Part(s, shade(concrete, 1.0 - 0.05 * i)))
        top = sscale(poly, 0.88, 0.88, origin=c)
        for s in extrude_geom_nb(top.difference(sscale(poly, 0.8, 0.8, origin=c)), h, h + 1.2):
            parts.append(Part(s, dark))  # rim beam
        # radial buttress ribs and arched openings
        for x, y, nx, ny in self.ring_points(poly, 44):
            t = (-ny, nx)
            b.box((x, y), t, (nx, ny), -0.9, 0.9, -0.3, 1.8, 0.0, h * 0.72, shade(concrete, 1.08))
            b.box((x, y), t, (nx, ny), -2.0, 2.0, -0.2, 0.3, h * 0.12, h * 0.3, C("#5b6472"), skip=("back",))
        # white fabric roof: a sloped annulus (rim -> inner opening) as a fan of quads
        inner = sscale(poly, 0.5, 0.5, origin=c)
        n = 44
        ro = self.ring_points(top, n)
        ri = self.ring_points(inner, n)
        r = b._r(fabric)
        for i in range(n):
            a0, a1 = ro[i], ro[(i + 1) % n]
            b0, b1 = ri[i], ri[(i + 1) % n]
            zo, zi = h + 1.2, h + 9.0
            r.poly([(a0[0], a0[1], zo), (a1[0], a1[1], zo), (b1[0], b1[1], zi), (b0[0], b0[1], zi)])
        # the pitch seen through the opening
        parts += flat_parts(sscale(poly, 0.4, 0.4, origin=c), 1.0, C("#4fae5c"))

    def open_bowl(self, parts, b, poly, h, rng):
        stands, rim = C("#c9c6bd"), C("#e8e5dc")
        c = poly.centroid
        outer = poly
        mid = sscale(poly, 0.86, 0.86, origin=c)
        inner = sscale(poly, 0.62, 0.62, origin=c)
        for s in extrude_geom_nb(outer, 0, h * 0.6, top=False):
            parts.append(Part(s, stands))
        for s in extrude_geom_nb(mid, h * 0.6, h, top=False):
            parts.append(Part(s, shade(stands, 0.94)))
        # stand tiers: coloured seating rows as a stepped annulus
        seat = [C("#d84a3a"), C("#3f78c8"), C("#e8b030")][int(poly.area) % 3]
        k = 6
        for i in range(k):
            g0 = sscale(poly, 0.84 - 0.2 * i / k, 0.84 - 0.2 * i / k, origin=c)
            g1 = sscale(poly, 0.84 - 0.2 * (i + 1) / k, 0.84 - 0.2 * (i + 1) / k, origin=c)
            z = h * 0.55 - i * h * 0.07
            ring = g0.difference(g1)
            if not ring.is_empty:
                parts += flat_parts(ring, z, seat if i % 2 == 0 else shade(seat, 0.85))
        parts += flat_parts(inner, 0.6, C("#4fae5c"))
        for s in extrude_geom_nb(outer.difference(sscale(poly, 0.93, 0.93, origin=c)), h * 0.6, h * 0.6 + 1.0):
            parts.append(Part(s, rim))
        for x, y, nx, ny in self.ring_points(poly, 4):  # floodlight masts at the corners
            b.column((x - nx * 3, y - ny * 3), 0.7, 0.4, 0.0, h + 14.0, C("#8a8d93"), n=5)
            b.box((x - nx * 3, y - ny * 3), (-ny, nx), (nx, ny), -3.0, 3.0, -0.6, 0.6, h + 13.0, h + 15.5, C("#f4e9b8"))
        # pitch lines
        info = mrr_info(inner)
        if info:
            (ctr, ul, us, L, S, fill) = info
            b.box(ctr, ul, us, -0.15, 0.15, -S * 0.4, S * 0.4, 0.65, 0.7, C("#f4f4ee"))

    def arena(self, parts, b, poly, h, rng):
        wall, roof = C("#b9bec6"), C("#8a909a")
        for s in extrude_geom_nb(poly, 0, h, top=False):
            parts.append(Part(s, wall))
        info = mrr_info(poly)
        if info:
            (ctr, ul, us, L, S, fill) = info
            rise = min(S * 0.12, 7.0)
            prof = [(-S / 2 + S * i / 8, h + rise * math.sin(math.pi * i / 8)) for i in range(9)]
            o = (ctr[0] - ul[0] * L / 2, ctr[1] - ul[1] * L / 2)
            b.prism(o, us, ul, prof, 0.0, L, roof, back=False)
        else:
            parts += flat_parts(poly, h, roof)
        # a lit glass band and concourse
        for x, y, nx, ny in self.ring_points(poly, 24):
            t = (-ny, nx)
            b.box((x, y), t, (nx, ny), -1.5, 1.5, -0.2, 0.3, h * 0.3, h * 0.75, C("#2b3a4c"), skip=("back",))


class OlympicTower(BuildingBase):
    name = "olympic_tower"
    layer = "large"
    height_range = (150.0, 175.0)
    palette = ["#cfcac0"]
    guide_color = "#c8b87a"
    min_area = 100.0
    sample_scale = 3.0
    variant_count = 1
    variant_names = ["leaning_concrete_mast"]

    def __init__(self):
        super().__init__()
        for p in self.params:
            if p.name == "height":
                p.default = 165.0
        self.params.append(Param("lean", float, 0.0, "Direction the tower leans (deg, 0 = +X, counter-clockwise)",
                                 from_osm=True, range=(0, 360)))

    def match(self, tags):
        return bool(tags.get("building")) and tags.get("name", "").lower() in ("tour de montréal", "tour olympique", "montreal tower")

    def to_guide(self, el, osm, proj):
        shapes = super().to_guide(el, osm, proj)
        st = osm.ways.get(OLYMPIC_STADIUM_ID)
        for s in shapes:
            c = Polygon(s.rings[0], s.rings[1:]).centroid
            if st is not None:
                pts = osm.way_points(st, proj)
                if len(pts) >= 4:
                    sc = Polygon(pts).centroid
                    s.params["lean"] = round(math.degrees(math.atan2(sc.y - c.y, sc.x - c.x)), 1)
        return shapes

    def style(self, poly, variant, rng):
        return None

    def build_detailed(self, poly, h, variant, rng):
        params = getattr(self, "params_now", {})
        h = max(60.0, min(h, 200.0))
        lean = math.radians(float(params.get("lean") or 0.0))
        d = (math.cos(lean), math.sin(lean))
        info = mrr_info(poly)
        w0 = min(info[4], info[3]) * 0.9 if info else 20.0
        w0 = max(10.0, min(w0, 34.0))
        parts: list[Part] = []
        b = Builder()
        concrete, dark = C("#d6d1c6"), C("#a9a59c")
        off = h * 0.8  # horizontal offset of the top (leaning ~40 degrees)
        n = 9
        pts = []
        for i in range(n + 1):
            f = i / n
            pts.append((d[0] * off * f, d[1] * off * f, h * f, w0 * (1 - 0.62 * f)))
        for i in range(n):
            (x0, y0, z0, wa), (x1, y1, z1, wb) = pts[i], pts[i + 1]
            col = concrete if i % 2 == 0 else shade(concrete, 0.93)
            b.bar((x0, y0, z0), (x1, y1, z1), (wa + wb) / 2, col, wz=(wa + wb) / 2 * 0.9, ends=False)
        # base block and the top viewing cabin
        for s in extrude_geom_nb(poly, 0, 8.0):
            parts.append(Part(s, dark))
        x, y, z, w = pts[-1]
        b.box((x, y), (-d[1], d[0]), d, -w * 0.8, w * 0.8, -w * 0.9, w * 0.9, z, z + 6.0, C("#7a90a8"))
        b.box((x, y), (-d[1], d[0]), d, -w * 0.9, w * 0.9, -w, w, z + 6.0, z + 7.0, dark)
        # cable fan down to the stadium rim (towards +d)
        for k in (-1, 0, 1):
            tx, ty = d[0] * (off + 95), d[1] * (off + 95)
            side = (-d[1] * k * 40.0, d[0] * k * 40.0)
            b.bar((x, y, z - 4.0), (tx + side[0], ty + side[1], 48.0), 0.9, C("#eceae4"), ends=True)
        return parts + b.parts()


if __name__ == "__main__":
    from .base import script_main
    script_main(Stadium())
