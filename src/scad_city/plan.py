"""Selection layer -> randomization -> param JSON files + build/<area>/scene.ninja (`scad-city plan`)."""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, unary_union

from . import guide, registry
from .assets.base import Shape
from .geo import Projection
from .util import make_rng, short_hash, slug, write_if_changed, write_json_if_changed

CMD = "uv run --no-sync scad-city"
BATCH = 8  # footprint assets per ninja edge


def _r(v: float) -> float:
    return round(v, 3)


def _rings(rings):
    return [[[_r(x), _r(y)] for x, y in ring] for ring in rings]


def clip_aggregate(shapes: list[Shape], cull) -> list[Shape]:
    """Clip lines/landuse polygons of aggregate types to the boundary (None keeps everything)."""
    if cull is None:
        return shapes
    out = []
    for s in shapes:
        if s.kind == "point":
            if cull.contains(Point(*s.rings[0][0])):
                out.append(s)
            continue
        geom = (Polygon(s.rings[0], s.rings[1:]) if s.kind == "polygon" else LineString(s.rings[0]))
        if not geom.is_valid:
            geom = geom.buffer(0)
        clipped = geom.intersection(cull)
        for i, g in enumerate(getattr(clipped, "geoms", [clipped])):
            if g.is_empty or g.geom_type not in ("Polygon", "LineString"):
                continue
            if g.geom_type == "Polygon":
                rings = [list(g.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in g.interiors]
                if g.area < 0.5:
                    continue
            else:
                rings = [list(g.coords)]
            out.append(Shape(s.kind, rings, s.params, s.id + (f"#c{i}" if i else ""), s.asset))
    return out


def drop_in_water(culled: dict[str, list[Shape]], types) -> int:
    """Point props (instanced types: trees, cars, people, lamps, OSM nodes...) standing in an active water
    polygon are not built, unless they lie on an active road/path (a bridge deck). Types declaring `on_water`
    (boats, ducks) are the opposite: dropped when NOT inside active water. Done at plan time so it covers
    generated and OSM-tagged points alike and follows the selection. Returns how many were dropped."""
    wpolys = [Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("water", []) if g.kind == "polygon"]
    water = unary_union(wpolys) if wpolys else Polygon()
    corridor = unary_union([LineString(r.rings[0]).buffer(float(r.params.get("width") or 7) / 2 + 2.4)
                            for r in culled.get("road", []) if r.kind == "polyline" and len(r.rings[0]) > 1] or [Polygon()])
    dropped = 0
    for name, t in types.items():
        if t.kind != "instanced" or not culled.get(name):
            continue
        shapes = culled[name]
        pts = [i for i, s in enumerate(shapes) if s.kind == "point"]
        xs = np.array([shapes[i].rings[0][0][0] for i in pts], dtype=float)
        ys = np.array([shapes[i].rings[0][0][1] for i in pts], dtype=float)
        in_water = shapely.contains_xy(water, xs, ys) if len(pts) and not water.is_empty else np.zeros(len(pts), bool)
        if t.on_water:
            gone = {i for i, w in zip(pts, in_water) if not w}
        else:
            on_deck = shapely.contains_xy(corridor, xs, ys) if len(pts) and not corridor.is_empty else np.zeros(len(pts), bool)
            gone = {i for i, w, d in zip(pts, in_water, on_deck) if w and not d}
        if gone:
            culled[name] = [s for i, s in enumerate(shapes) if i not in gone]
            dropped += len(gone)
    return dropped


def _rel(f: str) -> str:
    p = Path(f).resolve()
    return str(p.relative_to(Path.cwd())) if p.is_relative_to(Path.cwd()) else str(p)


STREETS = {"residential", "tertiary", "secondary", "primary", "unclassified", "living_street"}


def street_union(roads: list[Shape]):
    """Centerlines of the roads buildings face (not service roads / footways)."""
    lines = [LineString(r.rings[0]) for r in roads
             if r.kind == "polyline" and r.params.get("highway") in STREETS and len(r.rings[0]) > 1]
    return unary_union(lines) if lines else None


def street_front(poly: Polygon, streets, max_dist: float = 45.0) -> dict:
    """Footprint edge facing the nearest street: {front_edge, front_dist, front_pt}. `front_edge` is the
    index of the edge in the exterior ring as written to params (0 = first vertex); `front_pt` its
    midpoint (what buildings use: they re-orient/simplify the ring). Empty when no street is near."""
    if streets is None:
        return {}
    ring = list(orient(poly, 1.0).exterior.coords)[:-1]
    orig = list(poly.exterior.coords)[:-1]
    best, best_score = None, 1e18
    cands = []  # (score, a, b, d, n) of every street-facing edge (for the corner-lot side edge)
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        L = math.dist(a, b)
        if L < 4.0:
            continue
        m = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        n = ((b[1] - a[1]) / L, -(b[0] - a[0]) / L)  # outward for a CCW ring
        d = streets.distance(m)
        if d > max_dist:
            continue
        p = nearest_points(streets, m)[0]
        vx, vy = p.x - m.x, p.y - m.y
        if d > 0.5 and (vx * n[0] + vy * n[1]) < 0.35 * d:
            continue  # the street is not on the outer side of this edge
        score = d - 0.12 * min(L, 20.0)
        cands.append((score, a, b, d, n))
        if score < best_score:
            best, best_score = (a, b, d), score
    if best is None:
        return {}
    a, b, d = best
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    # index in the ring as written (the original orientation)
    idx = min(range(len(orig)), key=lambda i: Point(*mid).distance(
        LineString([orig[i], orig[(i + 1) % len(orig)]])))
    out = {"front_edge": idx, "front_dist": _r(d), "front_pt": [_r(mid[0]), _r(mid[1])]}
    # corner lot: a second street-facing edge turned away from the front (roughly perpendicular)
    fn = next(c[4] for c in cands if c[1] == a and c[2] == b)
    sides = sorted((c for c in cands if c[4][0] * fn[0] + c[4][1] * fn[1] < 0.5 and c[3] < 22.0
                    and c[0] < best_score + 14.0), key=lambda c: c[0])
    if sides:
        sa, sb = sides[0][1], sides[0][2]
        out["side_pt"] = [_r((sa[0] + sb[0]) / 2), _r((sa[1] + sb[1]) / 2)]
    return out


def _variant_index(forced, names: list[str], default: int) -> int:
    """`city:variant` override (a variant name or an index) or the randomly chosen one."""
    if forced is None or forced == "":
        return default
    if str(forced) in names:
        return names.index(str(forced))
    if str(forced).isdigit() and int(forced) < len(names):
        return int(forced)
    print(f"warning: unknown variant {forced!r}, using {names[default]}")
    return default


def plan(scene_path: Path, out_ninja: Path | None = None, depfile: Path | None = None) -> dict:
    """Write param specs and the inner ninja file. Returns stats (counts per type).

    `scene_path` is the selection layer (scenes/<area>/scene.usda). Only *active* prims with a
    `city:asset` are built; the boundary prim (or else the fetch bbox) is the slab / clip area."""
    data = guide.read_scene(scene_path)
    types = registry.all_types()
    seed = data.seed
    area = data.area
    if out_ninja is None:
        out_ninja = Path(f"build/{area}/scene.ninja")
    build = out_ninja.parent  # everything generated for this area lives next to scene.ninja
    by_type: dict[str, list[Shape]] = defaultdict(list)
    for s in data.shapes:
        by_type[s.asset].append(s)

    if data.boundary:
        extent_ring = data.boundary
    else:  # no /World/boundary: the fetched bbox
        proj = Projection(*data.origin)
        (x0, y0), (x1, y1) = proj.to_local(*data.bbox[:2]), proj.to_local(*data.bbox[2:])
        extent_ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    cull = Polygon(extent_ring).buffer(0)
    extent = [list(extent_ring)]
    ext_poly = Polygon(extent[0])
    x0, y0, x1, y1 = ext_poly.bounds
    center = [(x0 + x1) / 2, (y0 + y1) / 2]
    radius = math.hypot(x1 - x0, y1 - y0) / 2
    # oriented bounding rectangle -> (half long side, half short side, long axis angle in deg [0,180))
    mrr_poly = ext_poly.minimum_rotated_rectangle
    if mrr_poly.geom_type != "Polygon":  # degenerate boundary (point / collinear): fall back to the bbox
        mrr_poly = box(x0, y0, x1, y1)
    mrr = list(mrr_poly.exterior.coords)
    e = sorted([(math.dist(mrr[i], mrr[i + 1]), mrr[i], mrr[i + 1]) for i in range(2)], reverse=True)
    ang = math.degrees(math.atan2(e[0][2][1] - e[0][1][1], e[0][2][0] - e[0][1][0])) % 180
    rect = [_r(e[0][0] / 2), _r(e[1][0] / 2), _r(ang)]
    rc = mrr_poly.centroid
    if rect[0] > 1.6 * rect[1]:
        center = [rc.x, rc.y]

    # selection (deactivation) already happened in the USD layer; aggregates are clipped here
    culled = {n: (clip_aggregate(by_type.get(n, []), cull) if t.kind == "aggregate" else by_type.get(n, []))
              for n, t in types.items()}
    # service roads inside parking lots are part of the parking surface: drop them
    parkings = unary_union([Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("ground", [])
                            if g.params.get("landuse") == "parking"] or [Polygon()])
    if not parkings.is_empty and "road" in culled:
        culled["road"] = [r for r in culled["road"]
                          if not (r.params.get("highway") == "service" and r.kind == "polyline"
                                  and LineString(r.rings[0]).intersection(parkings).length
                                  > 0.6 * LineString(r.rings[0]).length)]
    water = [{"rings": _rings(s.rings)} for s in culled.get("water", [])]
    n_wet = drop_in_water(culled, types)
    if n_wet:
        print(f"skipped {n_wet} point props standing in water")

    streets = street_union(by_type.get("road", []))  # active roads, also just outside the boundary
    edges: list[str] = []
    blds: list[dict] = []  # building footprints + heights for the automatic cameras
    layer_items: dict[str, list[dict]] = {l: [] for l in registry.layers()}
    phonies: dict[str, list[str]] = {}
    counts = {}
    for name, t in types.items():
        shapes = culled[name]
        counts[name] = len(shapes)
        deps = " ".join(registry.source_files(t))
        tdir = build / "assets" / name
        outs: list[str] = []
        vnames = t.get_variant_names()

        def add_edge(rule, spec_path, key, nvar):
            usda = tdir / f"{key}.usda"
            usdcs = [tdir / f"{key}.v{i}.usdc" for i in range(nvar)]
            outs.extend(str(p) for p in [usda, *usdcs])
            edges.append(f"build {usda} {' '.join(map(str, usdcs))}: {rule} {spec_path} | {deps}\n"
                         f"  usda = {usda}\n")

        if t.kind == "aggregate":
            if not shapes:
                continue
            rng = make_rng(seed, name, "aggregate")
            spec = {"type": name, "key": name, "kind": t.kind, "seed": seed, "variants": t.variant_count,
                    "params": t.randomize({}, rng), "extent": _rings(extent),
                    "water": water if name != "water" else [],
                    "shapes": [{"kind": s.kind, "rings": _rings(s.rings), "params": s.params, "id": s.id}
                               for s in shapes]}
            sp = build / "params" / name / f"{name}.json"
            write_json_if_changed(sp, spec)
            add_edge("asset", sp, name, t.variant_count)
            layer_items[t.layer].append({"path": f"/World/{t.layer}/render", "asset": str(tdir / f"{name}.usda"),
                                         "variant": vnames[0], "type": name})
        elif t.kind == "instanced":
            if not shapes:
                continue
            lib = {"type": name, "key": name, "kind": t.kind, "seed": seed, "variants": t.variant_count,
                   "variant_params": [t.randomize({}, make_rng(seed, name, "lib", v))
                                      for v in range(t.variant_count)]}
            sp = build / "params" / name / f"{name}.json"
            write_json_if_changed(sp, lib)
            add_edge("library", sp, name, t.variant_count)
            for s in shapes:
                rng = make_rng(seed, name, s.id)
                sp_ = dict(s.params)
                forced = sp_.pop("variant", None)
                p = t.randomize(sp_, rng)
                vi = rng.randrange(t.variant_count)
                vi = _variant_index(forced, vnames, vi)
                # the OSM prim already sits at the point (its Xform translate): `render` only
                # carries the placement params
                layer_items[t.layer].append({
                    "path": f"{s.prim}/render", "asset": str(tdir / f"{name}.usda"),
                    "variant": vnames[vi], "angle": p.get("angle", 0.0), "scale": p.get("scale", 1.0),
                    "instanceable": True, "type": name,
                    "meta": {"id": s.id, "params": p, "variant_index": vi}})
        else:  # footprint
            used = set()
            batches: dict[int, list[tuple[str, str, int]]] = defaultdict(list)
            nbatch = max(1, math.ceil(len(shapes) / BATCH))
            for s in shapes:
                key = slug(s.prim.rsplit("/", 1)[-1])
                while key in used:
                    key += "_"
                used.add(key)
                poly = Polygon(s.rings[0], s.rings[1:])
                if not poly.is_valid:
                    poly = poly.buffer(0)
                    if poly.geom_type != "Polygon":
                        continue
                c = poly.centroid
                rel_poly = translate(poly, -c.x, -c.y)
                rng = make_rng(seed, name, s.id)
                sp_ = dict(s.params)
                forced = sp_.pop("variant", None)
                params = t.randomize(sp_, rng)
                vi = _variant_index(forced, vnames, rng.randrange(t.variant_count))
                params["footprint"] = _rings([list(rel_poly.exterior.coords)[:-1]]
                                             + [list(r.coords)[:-1] for r in rel_poly.interiors])
                if name.startswith("building"):
                    blds.append({"id": s.id, "type": name, "poly": poly,
                                 "height": float(params.get("height") or 10.0)})
                    fr = street_front(poly, streets)
                    if fr:
                        for k in ("front_pt", "side_pt"):
                            if k in fr:
                                fr[k] = [_r(fr[k][0] - c.x), _r(fr[k][1] - c.y)]
                        params.update(fr)
                spec = {"type": name, "key": key, "kind": t.kind, "seed": seed,
                        "variants": t.variant_count, "params": params, "origin": [_r(c.x), _r(c.y)]}
                sp = build / "params" / name / f"{key}.json"
                write_json_if_changed(sp, spec)
                batches[int(short_hash(key, 6), 16) % nbatch].append((str(sp), key, t.variant_count))
                layer_items[t.layer].append({
                    "path": f"{s.prim}/render", "asset": str(tdir / f"{key}.usda"),
                    "variant": vnames[vi], "position": [_r(c.x), _r(c.y), 0],
                    "type": name, "meta": {"id": s.id, "osm_params": s.params, "variant_index": vi}})
            # one ninja edge per batch: python + build123d start-up dominates small assets
            for i, members in sorted(batches.items()):
                members.sort()
                bouts = []
                for _, key, nvar in members:
                    bouts += [str(tdir / f"{key}.usda")] + [str(tdir / f"{key}.v{v}.usdc") for v in range(nvar)]
                outs.extend(bouts)
                edges.append(f"build {' '.join(bouts)}: batch {' '.join(m[0] for m in members)} | {deps}\n"
                             f"  outdir = {tdir}\n")
        if outs:  # an empty phony would be dirty forever
            phonies[name] = outs

    # layers + scene
    core = " ".join(registry.core_files())
    layer_files = []
    for layer, items in layer_items.items():
        lp = build / "params" / "layers" / f"{layer}.json"
        write_json_if_changed(lp, {"layer": layer, "items": items, "seed": seed})
        lf = build / "scene" / "layers" / f"{layer}.usda"
        layer_files.append(str(lf))
        deps_l = " ".join(f"assets_{n}" for n, t in types.items() if t.layer == layer and n in phonies)
        edges.append(f"build {lf}: layer {lp} | {core} || {deps_l}\n")
    civic_polys = sorted((Polygon(g.rings[0]) for g in culled.get("building_civic", [])), key=lambda p: -p.area)
    # many civic buildings: look at the largest one that is not a huge slab (church/school, not an arena)
    civic = [p.centroid for p in ([q for q in civic_polys if q.area < 4000][:1] if len(civic_polys) > 4 else civic_polys)]
    focus = [_r(sum(p.x for p in civic) / len(civic)), _r(sum(p.y for p in civic) / len(civic))] if civic else center
    from .cameras import plan_cameras
    wpolys = [Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("water", []) if g.kind == "polygon"]
    cameras = plan_cameras(ext_poly, sorted(blds, key=lambda b: b["id"]),
                           [w for w in wpolys if w.geom_type == "Polygon" and not w.is_empty])
    sj = build / "params" / "scene.json"
    write_json_if_changed(sj, {"area": area, "seed": seed, "center": [_r(v) for v in center],
                               "radius": _r(radius), "rect": rect, "focus": focus, "cameras": cameras, "layers": list(layer_items),
                               "selection": str(scene_path)})
    scene = build / "scene" / "scene.usda"
    asset_deps = " ".join(f"assets_{n}" for n in phonies)
    # the scene and its renders also depend on the selection layer and the OSM layer files
    src = " ".join(_rel(f) for f in data.layer_files)
    edges.append(f"build {scene}: scene {sj} {' '.join(layer_files)} | {core} {src}\n")
    for n, outs in phonies.items():
        edges.append(f"build assets_{n}: phony {' '.join(outs)}\n")
    all_targets = [str(scene)]
    for cam, png in (("iso", "scene"), ("top", "scene_top"), ("close", "scene_close"), ("close_street", "scene_close_street"),
                     *((c, f"scene_{c}") for c in cameras if c not in ("iso", "top"))):
        out = build / "renders" / f"{png}.png"
        edges.append(f"build {out}: render {scene} | {asset_deps} {src}\n  camera = /World/cameras/{cam}\n"
                     f"  width = 1600\n")
        all_targets.append(str(out))
    # the selection layer seen from above with the flat guides on (review the selection as an image)
    selview = build / "selection" / "view.usda"
    edges.append(f"build {selview}: selview {sj} | {core} {src}\n")
    sel_png = build / "renders" / "selection.png"
    edges.append(f"build {sel_png}: render_guides {selview}\n  camera = /World/cameras/top\n  width = 1600\n")
    all_targets.append(str(sel_png))
    # animated sun: sun.usda (light animation) + scene_animated.usda (sun over scene), and 8 frames of the day
    sun_usd, animated = build / "scene" / "sun.usda", build / "scene" / "scene_animated.usda"
    edges.append(f"build {sun_usd} {animated}: sun {scene} | {src} {core} {_rel(str(Path(__file__).with_name('sun.py')))}\n"
                 f"  area = {area}\n  sun_file = {sun_usd}\n")
    sun_png = build / "renders" / "sun_strip.png"
    edges.append(f"build {sun_png}: sun_strip {animated} | {asset_deps}\n  camera = /World/cameras/iso\n")
    all_targets += [str(sun_usd), str(animated), str(sun_png)]
    # opt-in (`ninja sun_gif`, not in `all`): animated GIF of the whole day from the overview camera
    sun_gif = build / "renders" / "sun.gif"
    edges.append(f"build {sun_gif}: sun_gif {animated} | {asset_deps}\n  camera = /World/cameras/iso\n"
                 f"build sun_gif: phony {sun_gif}\n")
    stats = build / "stats.txt"
    edges.append(f"build {stats}: stats {scene} | {asset_deps}\n")
    all_targets.append(str(stats))
    # contact sheets for every asset type
    sheet_srcs = {n: " ".join(registry.source_files(t)) for n, t in types.items()}
    for n, t in types.items():
        su = build / "sheets" / f"{n}.usda"
        sp = build / "sheets" / f"{n}.png"
        lib_dep = f" || assets_{n}" if t.kind == "instanced" and n in phonies else ""
        edges.append(f"build {su}: sheet | {sheet_srcs[n]}{lib_dep}\n  type = {n}\n")
        edges.append(f"build {sp}: render {su}\n  camera = /World/cameras/iso\n")
        all_targets += [str(su), str(sp)]

    header = f"""# generated by `scad-city plan`: do not edit
ninja_required_version = 1.7
pool gpu
  depth = 1
width = 1200
rule asset
  command = {CMD} asset $in -o $usda
  description = ASSET $usda
rule batch
  command = {CMD} asset $in --outdir $outdir
  description = ASSETS $outdir ($in)
rule library
  command = {CMD} asset $in -o $usda
  description = LIBRARY $usda
rule layer
  command = {CMD} layer $in -o $out
  description = LAYER $out
rule scene
  command = {CMD} scene $in -o $out
  description = SCENE $out
rule sheet
  command = {CMD} sheet $type -n 12 --seed 0 -o $out
  description = SHEET $out
rule render
  command = {CMD} render $in -o $out --camera $camera -w $width
  description = RENDER $out
  pool = gpu
rule selview
  command = {CMD} selection-view $in -o $out
  description = SELECTION VIEW $out
rule render_guides
  command = {CMD} render $in -o $out --camera $camera -w $width --guides
  description = RENDER (guides) $out
  pool = gpu
rule sun
  command = {CMD} sun --area $area --scene $in -o $sun_file
  description = SUN $sun_file
rule sun_strip
  command = {CMD} sun-strip $in -o $out --camera $camera
  description = SUN STRIP $out
  pool = gpu
rule sun_gif
  command = {CMD} sun-preview $in -o $out --camera $camera
  description = SUN GIF $out
  pool = gpu
rule stats
  command = {CMD} stats $in > $out
  description = STATS $out
"""
    footer = f"build all: phony {' '.join(all_targets)}\ndefault all\n"
    write_if_changed(out_ninja, header + "".join(edges) + footer)

    if depfile:
        pkg = Path(__file__).parent
        files = sorted(str(p.relative_to(Path.cwd())) if p.is_relative_to(Path.cwd()) else str(p)
                       for p in pkg.rglob("*.py"))
        write_if_changed(depfile, f"{out_ninja}: " + " ".join(_rel(f) for f in data.layer_files) + " " + " ".join(files) + "\n")
    return counts
