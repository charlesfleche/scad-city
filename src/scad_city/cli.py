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


# ---- OSM -> SVG ----------------------------------------------------------------------
@main.command()
@click.option("--bbox", required=True, help="south,west,north,east")
@click.option("--area", default="area", show_default=True, help="Area name (cache file name)")
@click.option("-o", "--output", default=None, help="Default: build/osm/<area>.json")
@click.option("--force", is_flag=True, help="Ignore the cache")
def fetch(bbox, area, output, force):
    """Download OSM data (Overpass) for all registered asset types."""
    from . import osm, registry

    box = tuple(float(v) for v in bbox.split(","))
    statements = []
    for t in registry.all_types().values():
        statements += [s for s in t.overpass() if s not in statements]
    out = output or f"build/osm/{area}.json"
    data = osm.fetch(box, statements, out, force)
    click.echo(f"{len(data['elements'])} OSM elements -> {out}")


@main.command()
@click.option("--osm", "osm_file", default=None, help="Default: build/osm/<area>.json")
@click.option("--area", default="area", show_default=True)
@click.option("-o", "--output", default=None, help="Default: scenes/<area>/scene.svg")
@click.option("--cull", default=None, help='Cull polygon "lat,lon lat,lon ..." (else keep existing)')
@click.option("--seed", default=0, show_default=True, type=int)
def svg(osm_file, area, output, cull, seed):
    """Build the editable scene SVG from fetched OSM data."""
    from .svgbuild import build_svg

    data = json.loads(Path(osm_file or f"build/osm/{area}.json").read_text())
    out = Path(output or f"scenes/{area}/scene.svg")
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = build_svg(data, out, cull, seed, area)
    click.echo(f"{out}: " + ", ".join(f"{n}={c}" for n, c in counts.items() if c))


# ---- SVG -> ninja --------------------------------------------------------------------
@main.command()
@click.argument("svg_file", type=click.Path(exists=True))
@click.option("-o", "--output", default=None, help="Default: build/<area>/scene.ninja (all generated files go next to it)")
@click.option("--depfile", default=None, help="Write a ninja depfile (svg + python sources)")
def plan(svg_file, output, depfile):
    """Cull + randomize the SVG, write param files and the inner ninja build."""
    from .plan import plan as run_plan

    if output is None:
        from . import svgdoc

        area = svgdoc.read_svg(Path(svg_file)).area
        if not area or area == "area":
            area = Path(svg_file).resolve().parent.name
        output = f"build/{area}/scene.ninja"
    counts = run_plan(Path(svg_file), Path(output), Path(depfile) if depfile else None)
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
def layer(manifest, output):
    """Write a scene layer from its manifest JSON."""
    from . import usdio
    from .assetgen import argv

    m = json.loads(Path(manifest).read_text())
    usdio.write_layer(output, m["layer"], m["items"],
                      {"command": argv(), "layer": m["layer"], "seed": m["seed"], "count": len(m["items"])})


@main.command()
@click.argument("scene_json", type=click.Path(exists=True))
@click.argument("layers", nargs=-1, type=click.Path())
@click.option("-o", "--output", required=True)
def scene(scene_json, layers, output):
    """Assemble the scene root (sublayers, cameras, lights)."""
    from . import usdio
    from .assetgen import argv

    m = json.loads(Path(scene_json).read_text())
    usdio.write_scene(output, list(layers), m["center"], m["radius"] * 0.5,
                      {"command": argv(), "area": m["area"], "seed": m["seed"]}, focus=m.get("focus"), rect=m.get("rect"))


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
def render(stage, output, camera, width):
    """Render a stage to PNG with usdrecord (Storm)."""
    from .render import render as do_render

    if do_render(stage, output, camera, width):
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
    """Triangle count per scene layer."""
    from . import usdio

    counts = usdio.triangle_counts(stage)
    for k, v in counts.items():
        click.echo(f"{k:20} {v:9,d}")
    click.echo(f"{'TOTAL':20} {sum(counts.values()):9,d}")


if __name__ == "__main__":
    main()
