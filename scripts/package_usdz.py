"""Package the built scene of an area, as it is, into one .usdz: nothing is flattened, converted or rewritten.

    uv run python scripts/package_usdz.py                  # build/montreal -> build/montreal/usdz/montreal.usdz
    uv run python scripts/package_usdz.py --area psc

The package keeps the directory layout of the repository, so every relative asset path of the layers (tile layers ->
asset interfaces -> variant payloads, the placements layer, the third-party .obj of the gnome) resolves inside it
unchanged. Its first entry, `build/<area>/scene/scene.usda`, is the root layer: the stage opens exactly as the local one
(payloads unloaded with `Usd.Stage.LoadNone`, variants switchable, the gnome read by the usdObj plugin when present).

USD's own writer (UsdUtils.CreateNewUsdzPackage / Sdf.ZipFileWriter) refuses packages over 4 GB ("maximum size allowed by
Zip32"); its reader does not, as it walks the local file headers. This writes the archive with Python's zipfile: entries
stored (no compression) and their data aligned to 64 bytes with a padding extra field, as the usdz format requires, and
Zip64 records when the archive grows past 4 GB or 65,535 entries. Checked with a 5 GB and a 70,001-entry package read
back with USD 26.11.
"""

from __future__ import annotations

import argparse
import os
import time
import zipfile
from pathlib import Path

ALIGN = 64
PAD_ID = 0x1986  # extra field id of the padding (any unused id works; readers skip unknown extra fields)


def add(z: zipfile.ZipFile, src: Path, arcname: str):
    size = src.stat().st_size
    zi = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_STORED
    big = size >= 0xFFFFFFFF
    header = 30 + len(arcname.encode()) + (20 if big else 0)  # local header (+ the Zip64 extra field zipfile adds)
    pad = (-(z.fp.tell() + header + 4)) % ALIGN
    zi.extra = PAD_ID.to_bytes(2, "little") + pad.to_bytes(2, "little") + b"\0" * pad
    with open(src, "rb") as f, z.open(zi, "w", force_zip64=big) as dst:
        while chunk := f.read(1 << 24):
            dst.write(chunk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--area", default="montreal")
    ap.add_argument("-o", "--output")
    a = ap.parse_args()

    root = Path.cwd()
    build = Path("build") / a.area
    out = Path(a.output) if a.output else build / "usdz" / f"{a.area}.usdz"
    out.parent.mkdir(parents=True, exist_ok=True)

    scene = build / "scene" / "scene.usda"
    files = [scene]
    for d in (build / "scene", build / "assets"):
        files += sorted(p for p in d.rglob("*") if p.is_file() and p.suffix in (".usda", ".usdc") and p != scene)
    files += [Path("scenes/placements.usda"), Path("third-party/garden_gnome_4k.obj"), Path("third-party/README.md")]

    t0 = time.time()
    total = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for i, f in enumerate(files):
            add(z, root / f, f.as_posix())
            total += f.stat().st_size
            if i % 20000 == 0:
                print(f"{i:,}/{len(files):,} files, {total / 1e9:.1f} GB, {time.time() - t0:.0f} s", flush=True)
    print(f"{out}: {len(files):,} files, {os.path.getsize(out) / 1e9:.2f} GB in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
