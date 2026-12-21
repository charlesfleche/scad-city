"""The `scad-city` command line: one subcommand per pipeline step."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click


def _parse_params(items) -> dict:
    out = {}
    for it in items:
        k, _, v = it.partition("=")
        out[k.strip()] = v.strip()
    return out


@click.group()
def main():
    """Procedural 3D city blocks from OpenStreetMap, as an OpenUSD scene."""


# ---- asset types ---------------------------------------------------------------------
@main.group()
def assets():
    """Inspect registered asset types."""


@assets.command("list")
def assets_list():
    """List asset types (in OSM matching order)."""
    from . import registry

    for t in registry.all_types().values():
        click.echo(f"{t.name:22} layer={t.layer:18} kind={t.kind}")


@assets.command("describe")
@click.argument("name")
def assets_describe(name):
    """Show params, layer, kind and OSM queries of an asset type."""
    from . import registry

    click.echo(registry.get(name).describe())


# ---- OSM -> osm.usda, selection ------------------------------------------------------
def _statements() -> list[str]:
    from . import registry

    st = []
    for t in registry.all_types().values():
        st += [x for x in t.overpass() if x not in st]
    return st


def _bbox(text):
    try:
        box = [float(v) for v in text.split(",")]
        assert len(box) == 4
    except (ValueError, AssertionError):
        raise click.UsageError("--bbox must be S,W,N,E (four numbers)") from None
    return box


@main.command()
@click.option("--area", required=True, help="Area name: build/osm/<area>.json and <area>.meta.json")
@click.option("--bbox", required=True, help="south,west,north,east")
@click.option("--force", is_flag=True, help="Download again even if the cache exists")
def download(area, bbox, force):
    """Download and cache the raw OSM data of a bbox (Overpass; everything, tagged or not).

    Writes build/osm/<area>.json (raw Overpass JSON) and build/osm/<area>.meta.json (bbox, time,
    endpoint, query, counts). Nothing is downloaded when the cache exists, unless --force.
    """
    from . import osm

    cache, _ = osm.cache_paths(area)
    if cache.exists() and not force:
        click.echo(f"{cache}: cached (use --force to download again)")
        return
    data, meta = osm.download(area, _bbox(bbox), _statements(), force)
    c = meta["counts"]
    click.echo(f"{cache}: {c['node']} nodes, {c['way']} ways, {c['relation']} relations ({c['tagged']} tagged), {meta['query_mode']} query")


@main.command()
@click.option("--pbf", "pbf_file", default="build/osm/pbf/quebec-latest.osm.pbf", show_default=True, type=click.Path(exists=True))
@click.option("--area", default="montreal", show_default=True, help="Writes build/osm/<area>/<tile>.json and build/osm/<area>.meta.json")
def extract(pbf_file, area):
    """Cut a Geofabrik PBF into one Overpass-format JSON file per 1 km island tile."""
    from . import pbf

    m = pbf.extract(pbf_file, Path("build/osm") / area, Path("build/osm") / f"{area}.meta.json",
                    scan_cache=Path(pbf_file).with_suffix(".scan.pkl"))  # the 35 min PBF scan is kept for re-runs
    click.echo(f"{m['tiles']} tiles, {m['bytes'] / 1e6:.0f} MB, {m['unique']} unique elements")


@main.command("import")
@click.option("--area", required=True, help="Area name: scenes/<area>/osm.usda + osm/<tile>.usdc; cache build/osm/<area>.json or the tile folder build/osm/<area>/")
@click.option("--bbox", default=None, help="south,west,north,east (only to download a missing cache)")
@click.option("--format", "fmt", type=click.Choice(["auto", "usda", "usdc"]), default="auto", show_default=True,
              help="format of the per-tile OSM layers (auto = usdc)")
@click.option("--seed", default=None, type=int, help="Seed of generated elements and randomization (kept if omitted)")
def import_cmd(area, bbox, fmt, seed):
    """Build scenes/<area>/osm.usda + osm/<tile>.usdc (flat guide shapes, one layer per 1 km tile) from the OSM cache.

    The cache is one Overpass JSON (build/osm/<area>.json, downloaded if missing) or a folder of per-tile Overpass JSON
    files (build/osm/<area>/<tile>.json, see `extract`). Re-running only rewrites the OSM layers; your selection layer
    scenes/<area>/scene.usda is untouched.
    """
    from . import osm
    from .fetchbuild import build_osm_layer, previous_meta, tile_files

    folder = Path("scenes") / area
    tiles = tile_files(area)
    data = None if tiles else osm.load_cache(area)
    if data is None and not tiles:
        box = _bbox(bbox) if bbox else (osm.cached_meta(area).get("bbox") or previous_meta(folder).get("bbox"))
        if not box:
            raise click.UsageError(f"no cache build/osm/{area}.json or build/osm/{area}/: give --bbox S,W,N,E (or run `download`)")
        data, _ = osm.download(area, box, _statements())
        click.echo(f"downloaded {len(data['elements'])} OSM elements")
    elif data is not None and bbox and data.get("scad_city", {}).get("bbox") != _bbox(bbox):
        click.echo("note: --bbox ignored, the cache has its own bbox (run `download --force` to change it)")
    out, counts = build_osm_layer(data, folder, area, seed, sys.argv[1:], fmt, tile_jsons=tiles)
    click.echo(f"{out}: " + ", ".join(f"{n}={c}" for n, c in counts.items() if c))


@main.command()
@click.option("--area", required=True)
@click.option("--bbox", default=None, help="south,west,north,east")
@click.option("--force", is_flag=True)
@click.option("--format", "fmt", type=click.Choice(["auto", "usda", "usdc"]), default="auto")
@click.option("--seed", default=None, type=int)
@click.option("--offline", is_flag=True, help="Ignored (kept for old command lines)")
@click.pass_context
def fetch(ctx, area, bbox, force, fmt, seed, offline):
    """Deprecated: `download` then `import`."""
    click.echo("note: `fetch` is deprecated, use `download` then `import`", err=True)
    if bbox:
        ctx.invoke(download, area=area, bbox=bbox, force=force)
    ctx.invoke(import_cmd, area=area, bbox=bbox, fmt=fmt, seed=seed)


@main.command()
@click.option("--area", required=True)
@click.option("--json", "json_out", default=None, type=click.Path(), help="Also write the full report as JSON")
@click.option("--top", default=None, type=int, help="Only the N biggest unhandled groups in the text")
def analyze(area, json_out, top):
    """Report which asset type handles each OSM element and group the unhandled ones by tag."""
    from . import analyze as an
    from . import osm

    from . import pbf

    data = osm.load_cache(area) or pbf.load_tiles(area)  # a tile folder (extract) when there is no single file
    if data is None:
        raise click.ClickException(f"no cache build/osm/{area}.json: run `scad-city download --area {area} --bbox ...`")
    r = an.analyze(data)
    click.echo(an.format_text(r, top))
    if json_out:
        Path(json_out).write_text(json.dumps(r, indent=1))


@main.command()
@click.option("--area", default=None, help="Area name: edits scenes/<area>/scene.usda")
@click.option("--scene", "scene_file", default=None, type=click.Path(), help="Selection layer (instead of --area)")
@click.option("--keep-polygon", default=None, help='"lat,lon lat,lon ...": deactivate everything outside')
@click.option("--deactivate", "deactivate", multiple=True, help="Prim path, name (way_123) or OSM id (way/123)")
@click.option("--activate", "activate", multiple=True, help="Re-activate prims (undo --deactivate / the polygon)")
@click.option("--set", "set_", nargs=2, multiple=True, metavar="PRIM PARAM=VALUE",
              help="Override a param: --set way_123 height=30")
def select(area, scene_file, keep_polygon, deactivate, activate, set_):
    """Edit the selection layer scenes/<area>/scene.usda (sublayers osm.usda) non-destructively."""
    from . import select as sel

    if bool(area) == bool(scene_file):
        raise click.UsageError("give --area NAME or --scene FILE")
    path = Path(scene_file) if scene_file else Path("scenes") / area / "scene.usda"
    try:
        for line in sel.run(path, keep_polygon, deactivate, activate, set_):
            click.echo(line)
    except (ValueError, KeyError) as e:
        raise click.ClickException(str(e.args[0] if e.args else e))


# ---- selection layer -> ninja ----------------------------------------------------------
@main.command()
@click.argument("scene_file", type=click.Path(exists=True))
@click.option("-o", "--output", default=None, help="Default: build/<area>/scene.ninja (all generated files go next to it)")
@click.option("--depfile", default=None, help="Write a ninja depfile (python sources)")
def plan(scene_file, output, depfile):
    """Compose the selection layer, randomize params, write param files and the inner ninja build."""
    from .plan import plan as run_plan

    counts = run_plan(Path(scene_file), Path(output) if output else None, Path(depfile) if depfile else None)
    click.echo("planned: " + ", ".join(f"{n}={c}" for n, c in counts.items() if c))


# ---- generation steps (run by ninja) ---------------------------------------------------
@main.command("asset")
@click.argument("specs", nargs=-1, required=True, type=click.Path(exists=True))
@click.option("-o", "--output", default=None, help="<key>.usda (single spec; .vN.usdc files go alongside)")
@click.option("--outdir", default=None, help="Batch mode: write <outdir>/<key>.usda for every spec")
def asset_cmd(specs, output, outdir):
    """Generate assets (all variants) from param spec JSON files."""
    from .assetgen import argv, build_asset, load_spec

    if (output is None) == (outdir is None) or (output and len(specs) > 1):
        raise click.UsageError("use either -o with one spec, or --outdir with any number")
    for spec in specs:
        s = load_spec(spec)
        out = output or str(Path(outdir) / f"{s['key']}.usda")
        meshes = build_asset(s, out, argv())
        if sys.stdout.isatty():  # keep ninja output quiet
            click.echo(f"{out}: {sum(m.triangle_count for m in meshes)} triangles, {len(meshes)} variants")


main.add_command(asset_cmd, "library")


@main.command()
@click.argument("type_name")
@click.option("--param", "-p", multiple=True, help="name=value override (repeatable)")
@click.option("--seed", default=0, type=int)
@click.option("-o", "--output", required=True)
def generate(type_name, param, seed, output):
    """Generate one standalone sample asset: `generate tree -p height=9 --seed 3 -o tree.usda`."""
    from . import registry
    from .assetgen import argv, build_asset, sample_spec

    t = registry.get(type_name)
    meshes = build_asset(sample_spec(t, seed, _parse_params(param)), output, argv())
    click.echo(f"{output}: {sum(m.triangle_count for m in meshes)} triangles")


@main.command()
@click.argument("manifest", type=click.Path(exists=True))
@click.option("-o", "--output", required=True)
def tile(manifest, output):
    """Write the scene layer of one tile (render prims + proxy) from its manifest JSON."""
    from . import usdio
    from .assetgen import argv

    m = json.loads(Path(manifest).read_text())
    inst = m.get("instancers", [])
    usdio.write_tile_layer(output, m["tile"], m["items"], m.get("proxy"),
                           {"command": argv(), "tile": m["tile"], "seed": m["seed"],
                            "count": len(m["items"]) + sum(len(i["ids"]) for i in inst)}, inst)


@main.command()
@click.argument("scene_json", type=click.Path(exists=True))
@click.argument("layers", nargs=-1, type=click.Path())  # the tile layers
@click.option("-o", "--output", required=True)
def scene(scene_json, layers, output):
    """Assemble the scene root (sublayers, cameras, lights)."""
    from . import usdio
    from .assetgen import argv

    m = json.loads(Path(scene_json).read_text())
    ground = None
    if m.get("terrain"):
        from .terrain import Terrain

        terr = Terrain.load(m["terrain"])
        ground = lambda x, y: float(terr.height(x, y))
    island = m.get("island")  # an island scene does not sublayer the OSM layers (the selection): they are 30 GB
    usdio.write_scene(output, list(layers), None if island else m["selection"], m["center"], m["radius"] * 0.5,
                      {"command": argv(), "area": m["area"], "seed": m["seed"]}, focus=m.get("focus"), rect=m.get("rect"), cams=m.get("cameras"),
                      ground=ground, placements=m.get("placements"),
                      street=(None if island else _street_focus(m["selection"])) or (m["center"][0], m["center"][1], 0.0))


def _street_focus(selection):
    """(x, y, azimuth) of the densest group of active utility poles: the `close_street` camera looks
    along that street. None when there are no poles."""
    import math

    from pxr import Usd, UsdGeom

    from . import guide

    stage = Usd.Stage.Open(str(selection))
    cache = UsdGeom.XformCache()
    pts = []
    for p, _ in guide.layer_prims(stage, "utilities"):
        a = p.GetAttribute("city:asset")
        if a and a.Get() == "utility_pole":
            t = cache.GetLocalToWorldTransform(p).ExtractTranslation()
            pts.append((float(t[0]), float(t[1])))
    if not pts:
        return None
    houses = []  # a residential street: plenty of plexes around (outline centroids)
    for h, (ox, oy) in guide.layer_prims(stage, "residential"):
        o = h.GetAttribute("city:outline")
        if o and o.Get():
            houses.append((ox + sum(q[0] for q in o.Get()) / len(o.Get()), oy + sum(q[1] for q in o.Get()) / len(o.Get())))
    big = []  # factories and the like: keep the camera clear of their walls
    for layer in ("industrial", "commercial", "civic"):
        for h, (ox, oy) in guide.layer_prims(stage, layer):
            o = h.GetAttribute("city:outline")
            if o and o.Get() and len(o.Get()) > 2:
                xs, ys = [q[0] for q in o.Get()], [q[1] for q in o.Get()]
                area = abs(sum(xs[i] * ys[(i + 1) % len(xs)] - xs[(i + 1) % len(xs)] * ys[i] for i in range(len(xs)))) / 2
                if area > 1200:
                    big.append((ox + sum(xs) / len(xs), oy + sum(ys) / len(ys), math.sqrt(area)))
    homey = [q for q in pts if sum(math.dist(q, h) < 40 for h in houses) >= 10
             and all(math.dist(q, (b[0], b[1])) > b[2] * 0.7 + 70 for b in big)] or pts
    best = max(homey, key=lambda q: sum(math.dist(q, o) < 45 for o in pts))
    near = [o for o in pts if math.dist(best, o) < 45]
    cx, cy = sum(o[0] for o in near) / len(near), sum(o[1] for o in near) / len(near)
    sxx = sum((o[0] - cx) ** 2 for o in near)
    syy = sum((o[1] - cy) ** 2 for o in near)
    sxy = sum((o[0] - cx) * (o[1] - cy) for o in near)
    ang = 0.5 * math.atan2(2 * sxy, sxx - syy)  # principal direction of the poles (the street)
    dx, dy = math.cos(ang), math.sin(ang)  # the camera stands behind the group looking down the street
    return (round(cx, 2), round(cy, 2), round(math.degrees(math.atan2(-dx, dy)), 1))


@main.command("selection-view")
@click.argument("scene_json", type=click.Path(exists=True))
@click.option("-o", "--output", required=True)
def selection_view(scene_json, output):
    """A stage over the selection layer (cameras, lights) to render it with `render --guides`."""
    from . import select as sel

    m = json.loads(Path(scene_json).read_text())
    sel.write_view(Path(output), Path(m["selection"]))


@main.command()
@click.argument("type_name", required=False)
@click.option("-n", default=12, show_default=True, help="Number of samples")
@click.option("--seed", default=0, type=int, show_default=True)
@click.option("-p", "--param", multiple=True, help="name=value forced on every sample")
@click.option("-o", "--output", default=None, help="Default: build/sheets/<type>.usda")
@click.option("--png", default=None, help="Also render a PNG")
@click.option("--update", "update", default=None, type=click.Path(exists=True),
              help="Regenerate an existing sheet from its stored metadata")
def sheet(type_name, n, seed, param, output, png, update):
    """Contact sheet: randomized samples of an asset type in a grid."""
    from . import usdio
    from .assetgen import argv
    from .render import render
    from .sheet import make_sheet

    overrides = _parse_params(param)
    if update:
        meta = usdio.get_layer_meta(update)
        type_name, n, seed = meta["type"], int(meta["n"]), int(meta["seed"])
        overrides = {**(meta.get("overrides") or {}), **overrides}
        output = output or update
    if not type_name:
        raise click.UsageError("TYPE_NAME or --update is required")
    output = output or f"build/sheets/{type_name}.usda"
    tris = make_sheet(type_name, n, seed, output, overrides,
                      ["sheet", type_name, "-n", str(n), "--seed", str(seed), "-o", str(output)]
                      + [x for p in param for x in ("-p", p)])
    click.echo(f"{output}: {tris} triangles")
    if png:
        render(str(output), png)


@main.command()
@click.argument("stage", type=click.Path(exists=True))
@click.option("-o", "--output", required=True)
@click.option("--camera", default="/World/cameras/iso", show_default=True)
@click.option("-w", "--width", default=1280, show_default=True)
@click.option("--guides", is_flag=True, help="Show guide prims (the flat OSM shapes of a selection layer)")
@click.option("--proxy", is_flag=True, help="Show the tile proxies (purpose proxy) instead of the scene geometry")
def render(stage, output, camera, width, guides, proxy):
    """Render a stage to PNG with usdrecord (Storm)."""
    from .render import render as do_render

    if do_render(stage, output, camera, width, guides, proxy):
        click.echo(output)


@main.command()
@click.argument("file", type=click.Path(exists=True))
def regen(file):
    """Regenerate a USD file from the command stored in its layer metadata."""
    from . import usdio

    meta = usdio.get_layer_meta(file)
    cmd = meta.get("command")
    if not cmd:
        raise click.ClickException(f"{file} has no scad_city command metadata")
    click.echo("regen: scad-city " + " ".join(cmd))
    sys.argv = ["scad-city", *cmd]
    main.main(args=cmd, standalone_mode=False)


@main.command()
@click.argument("stage", type=click.Path(exists=True))
def stats(stage):
    """Triangle count per scene layer (summed over tiles), and of the tile proxies."""
    from . import usdio

    from pxr import Usd

    st = Usd.Stage.Open(str(stage))
    counts = usdio.triangle_counts(stage, st)
    for k, v in counts.items():
        click.echo(f"{k:20} {v:9,d}")
    click.echo(f"{'TOTAL':20} {sum(counts.values()):9,d}")
    click.echo(f"{'(tile proxies)':20} {usdio.proxy_triangles(st):9,d}")


@main.command()
@click.option("--area", required=True, help="Area name (scenes/<area>/osm.usda gives the latitude/longitude)")
@click.option("--date", "date_s", default=None, help="YYYY-MM-DD (default: the summer solstice of this year)")
@click.option("--duration", default=30.0, show_default=True, help="Animation length in seconds (sunrise -> sunset)")
@click.option("--fps", default=60.0, show_default=True)
@click.option("--lat", default=None, type=float, help="Override the latitude (default: the area origin)")
@click.option("--lon", default=None, type=float, help="Override the longitude")
@click.option("--scene", default=None, type=click.Path(), help="Scene stage to read the light paths from (default: build/<area>/scene/scene.usda)")
@click.option("-o", "--output", default=None, help="Default: build/<area>/scene/sun.usda (scene_animated.usda is written next to it)")
def sun(area, date_s, duration, fps, lat, lon, scene, output):
    """Add an animated sun: real sunrise -> sunset path, light colors and intensities as USD time samples.

    Writes sun.usda (the animation layer) and scene_animated.usda (sun.usda sublayered over scene.usda,
    with timeCodesPerSecond = framesPerSecond = FPS and frames 0..duration*fps-1). Open scene_animated.usda.
    """
    import datetime as dt

    from . import sun as sunmod
    from .fetchbuild import previous_meta

    meta = previous_meta(Path("scenes") / area)
    if lat is None or lon is None:
        if not meta.get("origin"):
            raise click.UsageError(f"no scenes/{area}/osm.usda: run `import` first or give --lat and --lon")
        lat = meta["origin"][0] if lat is None else lat
        lon = meta["origin"][1] if lon is None else lon
    date = dt.date.fromisoformat(date_s) if date_s else dt.date(dt.date.today().year, 6, 21)
    out = Path(output or f"build/{area}/scene/sun.usda")
    scene_file = Path(scene) if scene else out.parent / "scene.usda"
    info = sunmod.build_sun_layer(out, lat, lon, date, duration, fps, scene_file)
    animated = out.parent / "scene_animated.usda"
    sunmod.write_animated_scene(animated, out, scene_file, info["frames"], fps)
    click.echo(f"{out}: {date} lat {lat:.4f} lon {lon:.4f}, sunrise {info['sunrise_local']} (az {info['sunrise_azimuth']}) "
               f"-> sunset {info['sunset_local']} (az {info['sunset_azimuth']}), noon elevation {info['noon_elevation']} deg, "
               f"{info['frames']} frames at {fps:g} fps")
    click.echo(f"{animated}: sublayers sun.usda over scene.usda")


@main.command("sun-strip")
@click.argument("stage", type=click.Path(exists=True))
@click.option("-o", "--output", required=True)
@click.option("--camera", default="/World/cameras/iso", show_default=True)
@click.option("--frames", "count", default=8, show_default=True, help="Frames spread over the day")
@click.option("-w", "--width", default=640, show_default=True, help="Width of each frame")
def sun_strip(stage, output, camera, count, width):
    """Render a few frames of an animated scene (scene_animated.usda) into one labeled contact strip."""
    from . import sun as sunmod

    if sunmod.sun_strip(stage, output, camera, count, width):
        click.echo(output)


@main.command("sun-preview")
@click.argument("stage", required=False, type=click.Path(exists=True))
@click.option("--area", default=None, help="Area name: STAGE defaults to build/<area>/scene/scene_animated.usda, output to build/<area>/renders/sun.gif")
@click.option("-o", "--output", "--out", default=None)
@click.option("--camera", default="/World/cameras/iso", show_default=True)
@click.option("--frames", "count", default=48, show_default=True, help="Frames spread over the day")
@click.option("-w", "--width", default=640, show_default=True)
@click.option("--fps", default=12.0, show_default=True, help="GIF playback speed")
def sun_preview(stage, area, output, camera, count, width, fps):
    """Render N frames of an animated scene (one usdrecord run) into a looping GIF (< 3 MB)."""
    from . import sun as sunmod

    if not stage:
        if not area:
            raise click.UsageError("give STAGE or --area")
        stage = f"build/{area}/scene/scene_animated.usda"
    if not output:
        if not area:
            raise click.UsageError("give -o/--out or --area")
        output = f"build/{area}/renders/sun.gif"
    if sunmod.sun_gif(stage, output, camera, count, width, fps):
        click.echo(f"{output}: {Path(output).stat().st_size / 1e6:.2f} MB")


@main.command()
@click.option("--bbox", default=None, help="south,west,north,east (default: the whole island)")
@click.option("--step", default=10.0, show_default=True, help="Grid step, meters")
@click.option("--force", is_flag=True, help="Download again even if build/dem/island.npy exists")
def dem(bbox, step, force):
    """Download the NRCan MRDEM-30 bare-earth DTM window of the island into build/dem/ (once)."""
    from . import grid, terrain

    if terrain.DEFAULT_PATH.exists() and not force:
        click.echo(f"{terrain.DEFAULT_PATH}: cached (use --force to download again)")
        return
    out = terrain.download(_bbox(bbox) if bbox else grid.ISLAND_BBOX, step)
    t = terrain.Terrain.load(out)
    click.echo(f"{out}: {t.nx}x{t.ny} cells of {t.step:g} m, heights {t.data.min():.0f}..{t.data.max():.0f} m")


if __name__ == "__main__":
    main()


# ---- manual placements (scenes/placements.usda) ----------------------------------------
@main.group("place", invoke_without_command=True)
@click.pass_context
@click.option("--list", "list_", is_flag=True, help="List the hand-placed objects")
def place_group(ctx, list_):
    """Hand-placed objects: `place add TYPE --name N --lat --lon`, `place over`, `place along`, `place --list`."""
    if list_:
        from . import placements

        for p in placements.list_placements():
            click.echo(f"{p['prim']}  {p['asset']}  variant={p['variant']} heading={p['angle']} scale={p['scale']}  lat/lon={p['lat']},{p['lon']}")
    elif ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@place_group.command("add")
@click.argument("asset")
@click.option("--name", required=True, help="Prim name under /World/tiles/<tile>/landmarks/")
@click.option("--lat", required=True, type=float)
@click.option("--lon", required=True, type=float)
@click.option("--heading", default=0.0, type=float, help="Degrees around Z; the front of the asset looks to +Y")
@click.option("--scale", default=1.0, type=float)
@click.option("--variant", default=None, help="Variant name")
@click.option("--z", default=None, type=float, help="Absolute height (default: on the terrain at plan time)")
@click.option("--file", "file_", default="scenes/placements.usda", show_default=True)
def place_add(asset, name, lat, lon, heading, scale, variant, z, file_):
    """Place a registered asset type (or third-party asset type) at a lat/lon, in the tile that holds it."""
    from . import placements

    p = placements.place(asset, name, lat, lon, heading, scale, variant, z, path=file_)
    click.echo(p)


@place_group.command("over")
@click.argument("prim")
@click.option("--area", default=None, help="Area whose OSM layer holds the prim (needed for a short name like way_123)")
@click.option("--asset", default=None, help="Swap city:asset to another type (a hero building)")
@click.option("--deactivate", is_flag=True)
@click.option("--set", "set_", multiple=True, help="param=value (city:<param>)")
@click.option("--file", "file_", default="scenes/placements.usda", show_default=True)
def place_over(prim, area, asset, deactivate, set_, file_):
    """Override an OSM prim in the placement layer: swap its type, deactivate it, change params."""
    from . import placements

    path = placements.find_osm_prim(area, prim) if area else prim
    params = {}
    for kv in set_:
        k, _, v = kv.partition("=")
        try:
            params[k] = float(v) if "." in v else int(v)
        except ValueError:
            params[k] = v
    placements.override(path, asset=asset, active=False if deactivate else None, params=params, path=file_)
    click.echo(path)


@place_group.command("along")
@click.argument("asset")
@click.option("--name", required=True, help="Name prefix: <name>_00, <name>_01...")
@click.option("--street", required=True, help="OSM street name, e.g. 'Rue Sainte-Catherine Est'")
@click.option("--start", required=True, help="lat,lon")
@click.option("--end", required=True, help="lat,lon")
@click.option("--spacing", default=20.0, type=float)
@click.option("--variants", default="", help="Comma-separated variant names, cycled from start to end")
@click.option("--file", "file_", default="scenes/placements.usda", show_default=True)
def place_along_cmd(asset, name, street, start, end, spacing, variants, file_):
    """Repeat an asset along a street, headed along it (the suspended balls of the Gay Village)."""
    from . import placements

    a = tuple(float(v) for v in start.split(","))
    b = tuple(float(v) for v in end.split(","))
    names = placements.place_along(asset, name, None, street, a, b, spacing,
                                   [v for v in variants.split(",") if v] or None, path=file_)
    click.echo(f"{len(names)} placed")
