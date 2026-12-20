"""SVG -> culling -> randomization -> param JSON files + build/scene.ninja (`scad-city plan`)."""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from . import registry, svgdoc
from .assets.base import Shape
from .util import make_rng, short_hash, slug, write_if_changed, write_json_if_changed

CMD = "uv run --no-sync scad-city"
BATCH = 8  # footprint assets per ninja edge


def _r(v: float) -> float:
    return round(v, 3)


def _rings(rings):
    return [[[_r(x), _r(y)] for x, y in ring] for ring in rings]


def cull_shapes(shapes: list[Shape], kind: str, cull) -> list[Shape]:
    """Keep what lies inside the cull area (centroid test for footprints/points, clipping for
    aggregates). `cull` None keeps everything."""
    if cull is None:
        return shapes
    out = []
    for s in shapes:
        if s.kind == "point":
            if cull.contains(Point(*s.rings[0][0])):
                out.append(s)
        elif kind == "footprint":
            # must lie fully inside the slab (small tolerance for shared edges)
            poly = Polygon(s.rings[0], s.rings[1:])
            if not poly.is_valid:
                poly = poly.buffer(0)
            if cull.buffer(0.3).contains(poly):
                out.append(s)
        else:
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


def plan(svg_path: Path, out_ninja: Path, depfile: Path | None = None) -> dict:
    """Write param specs and the inner ninja file. Returns stats (counts per type)."""
    doc = svgdoc.read_svg(svg_path)
    types = registry.all_types()
    seed = doc.seed
    build = out_ninja.parent  # everything generated for this area lives next to scene.ninja

    cull = unary_union([Polygon(r) for r in doc.cull]).buffer(0) if doc.cull else None
    by_type: dict[str, list[Shape]] = defaultdict(list)
    for s in doc.shapes:
        if s.asset in types:
            by_type[s.asset].append(s)
        else:
            print(f"warning: unknown asset type {s.asset!r} for {s.id}, ignored")

    if cull is not None:
        biggest = max(getattr(cull, "geoms", [cull]), key=lambda g: g.area)
        extent = [list(biggest.exterior.coords)[:-1]]
    else:
        pts = [p for s in doc.shapes if s.kind != "point" for p in s.rings[0]] or [(-100, -100), (100, 100)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        extent = [[(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]]
    ext_poly = Polygon(extent[0])
    x0, y0, x1, y1 = ext_poly.bounds
    center = [(x0 + x1) / 2, (y0 + y1) / 2]
    radius = math.hypot(x1 - x0, y1 - y0) / 2
    # oriented bounding rectangle -> (half long side, half short side, long axis angle in deg [0,180))
    mrr = list(ext_poly.minimum_rotated_rectangle.exterior.coords)
    e = sorted([(math.dist(mrr[i], mrr[i + 1]), mrr[i], mrr[i + 1]) for i in range(2)], reverse=True)
    ang = math.degrees(math.atan2(e[0][2][1] - e[0][1][1], e[0][2][0] - e[0][1][0])) % 180
    rect = [_r(e[0][0] / 2), _r(e[1][0] / 2), _r(ang)]
    rc = ext_poly.minimum_rotated_rectangle.centroid
    if rect[0] > 1.6 * rect[1]:
        center = [rc.x, rc.y]

    culled = {n: cull_shapes(by_type.get(n, []), t.kind, cull) for n, t in types.items()}
    # service roads inside parking lots are part of the parking surface: drop them
    parkings = unary_union([Polygon(g.rings[0], g.rings[1:]).buffer(0) for g in culled.get("ground", [])
                            if g.params.get("landuse") == "parking"] or [Polygon()])
    if not parkings.is_empty and "road" in culled:
        culled["road"] = [r for r in culled["road"]
                          if not (r.params.get("highway") == "service" and r.kind == "polyline"
                                  and LineString(r.rings[0]).intersection(parkings).length
                                  > 0.6 * LineString(r.rings[0]).length)]
    water = [{"rings": _rings(s.rings)} for s in culled.get("water", [])]

    edges: list[str] = []
    layer_items: dict[str, list[dict]] = {l: [] for l in registry.layers()}
    phonies: dict[str, list[str]] = {}
    counts = {}
    for name, t in types.items():
        shapes = culled[name]
        counts[name] = len(shapes)
        deps = " ".join(registry.source_files(t))
        tdir = build / "assets" / name
        outs: list[str] = []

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
            layer_items[t.layer].append({"name": name, "asset": str(tdir / f"{name}.usda"),
                                         "variant": "v0", "type": name})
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
                p = t.randomize(s.params, rng)
                x, y = s.rings[0][0]
                item_name = slug(s.id)
                layer_items[t.layer].append({
                    "name": item_name, "asset": str(tdir / f"{name}.usda"),
                    "variant": f"v{rng.randrange(t.variant_count)}", "position": [_r(x), _r(y), 0],
                    "angle": p.get("angle", 0.0), "scale": p.get("scale", 1.0),
                    "instanceable": True, "type": name, "meta": {"id": s.id, "params": p}})
        else:  # footprint
            used = set()
            batches: dict[int, list[tuple[str, str, int]]] = defaultdict(list)
            nbatch = max(1, math.ceil(len(shapes) / BATCH))
            for s in shapes:
                key = slug(s.id)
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
                params = t.randomize(s.params, rng)
                params["footprint"] = _rings([list(rel_poly.exterior.coords)[:-1]]
                                             + [list(r.coords)[:-1] for r in rel_poly.interiors])
                spec = {"type": name, "key": key, "kind": t.kind, "seed": seed,
                        "variants": t.variant_count, "params": params, "origin": [_r(c.x), _r(c.y)]}
                sp = build / "params" / name / f"{key}.json"
                write_json_if_changed(sp, spec)
                batches[int(short_hash(key, 6), 16) % nbatch].append((str(sp), key, t.variant_count))
                layer_items[t.layer].append({
                    "name": key, "asset": str(tdir / f"{key}.usda"),
                    "variant": f"v{rng.randrange(t.variant_count)}", "position": [_r(c.x), _r(c.y), 0],
                    "type": name, "meta": {"id": s.id, "svg_params": s.params}})
            # one ninja edge per batch: python + build123d start-up dominates small assets
            for i, members in sorted(batches.items()):
                members.sort()
                bouts = []
                for _, key, nvar in members:
                    bouts += [str(tdir / f"{key}.usda")] + [str(tdir / f"{key}.v{v}.usdc") for v in range(nvar)]
                outs.extend(bouts)
                edges.append(f"build {' '.join(bouts)}: batch {' '.join(m[0] for m in members)} | {deps}\n"
                             f"  outdir = {tdir}\n")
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
    sj = build / "params" / "scene.json"
    write_json_if_changed(sj, {"area": doc.area, "seed": seed, "center": [_r(v) for v in center],
                               "radius": _r(radius), "rect": rect, "focus": focus, "layers": list(layer_items), "svg": str(svg_path)})
    scene = build / "scene" / "scene.usda"
    asset_deps = " ".join(f"assets_{n}" for n in phonies)
    edges.append(f"build {scene}: scene {sj} {' '.join(layer_files)} | {core}\n")
    for n, outs in phonies.items():
        edges.append(f"build assets_{n}: phony {' '.join(outs)}\n")
    all_targets = [str(scene)]
    for cam, png in (("iso", "scene"), ("top", "scene_top"), ("close", "scene_close")):
        out = build / "renders" / f"{png}.png"
        edges.append(f"build {out}: render {scene} | {asset_deps}\n  camera = /World/cameras/{cam}\n"
                     f"  width = 1600\n")
        all_targets.append(str(out))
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
        write_if_changed(depfile, f"{out_ninja}: {svg_path} " + " ".join(files) + "\n")
    return counts
