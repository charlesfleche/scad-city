"""Small shared helpers."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
from pathlib import Path


def make_rng(*parts) -> random.Random:
    """Deterministic RNG derived from any printable parts (seed, type, id, ...)."""
    return random.Random(":".join(str(p) for p in parts))


def slug(text: str) -> str:
    """Make a string safe for file names and USD prim names."""
    s = re.sub(r"\W+", "_", text).strip("_")
    return s if s and not s[0].isdigit() else "n" + s


def short_hash(text: str, n: int = 8) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:n]


def write_if_changed(path: str | Path, text: str) -> bool:
    """Write `text` only if it differs from the file (keeps ninja incremental)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() == text:
        return False
    path.write_text(text)
    return True


def write_json_if_changed(path: str | Path, data) -> bool:
    return write_if_changed(path, json.dumps(data, indent=1, sort_keys=True) + "\n")


def project_root() -> Path:
    """Directory holding `.scad-city.local.toml` / build.ninja (cwd by default)."""
    return Path(os.environ.get("SCAD_CITY_ROOT", Path.cwd()))
