"""Run the user's `usdrecord` (Storm) in a clean environment built from the USD root."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from .util import project_root


def find_usd_root() -> Path | None:
    """`$SCAD_CITY_USD_ROOT`, then `usd_root` in .scad-city.local.toml, else None (PATH lookup)."""
    env = os.environ.get("SCAD_CITY_USD_ROOT")
    if env:
        return Path(env)
    cfg = project_root() / ".scad-city.local.toml"
    if cfg.exists():
        root = tomllib.loads(cfg.read_text()).get("usd_root")
        if root:
            return Path(root)
    return None


def _clean_env(root: Path | None) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONPATH", "PYTHONHOME", "LD_LIBRARY_PATH", "VIRTUAL_ENV", "PYTHONSAFEPATH")}
    venv_bin = str(Path(sys.prefix) / "bin")
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p != venv_bin)
    if root:
        sp = sorted((root / "lib").glob("python3*/site-packages"))
        env["PATH"] = f"{root / 'bin'}{os.pathsep}{env['PATH']}"
        env["PYTHONPATH"] = os.pathsep.join(str(p) for p in sp)
        env["LD_LIBRARY_PATH"] = str(root / "lib")
        # file-format plugin of the USD build that reads the third-party .obj garden gnome (no conversion): `usdObj` example
        plugin = root / "share" / "usd" / "examples" / "plugin" / "usdObj" / "resources"
        if plugin.exists():
            env["PXR_PLUGINPATH_NAME"] = os.pathsep.join(p for p in (str(plugin), env.get("PXR_PLUGINPATH_NAME", "")) if p)
    return env


def render(stage: str, out: str, camera: str = "/World/cameras/iso", width: int = 1280,
           guides: bool = False, proxy: bool = False) -> bool:
    """Render `stage` to a PNG (`guides`: also show the flat OSM guides, purpose `guide`; `proxy`: the tile proxies instead of the geometry). Returns False (with a warning) if usdrecord is unavailable."""
    root = find_usd_root()
    env = _clean_env(root)
    exe = str(root / "bin" / "usdrecord") if root else shutil.which("usdrecord", path=env["PATH"])
    if not exe or not Path(exe).exists():
        print("warning: usdrecord not found; skipping render", file=sys.stderr)
        return False
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    # run through the script shebang: the python picked by PATH may be a uv tool env
    # purposes: `default` is always rendered; the scene geometry is `render`; the tile proxies (`proxy`) are not
    # drawn (they would double the render geometry); the OSM shapes are `guide`, hidden unless asked for
    cmd = [exe, "--disableCameraLight", "--purposes", "proxy" if proxy else "render,guide" if guides else "render",
           "--camera", camera, "-w", str(width), stage, out]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0 or not Path(out).exists():
        print(r.stdout[-2000:], r.stderr[-2000:], file=sys.stderr)
        raise RuntimeError(f"usdrecord failed ({r.returncode})")
    return True
