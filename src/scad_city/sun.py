"""Animated sun: real solar path (NOAA formulas) of the area on a date, sunrise -> sunset mapped to the
frames of a USD layer. The layer overrides the scene's sun (DistantLight) and sky (DomeLight): rotation,
color (blackbody-like, deep orange at the horizon, white at noon) and intensity, per frame.

    sun.usda            animation layer (time samples only; `over` prims)
    scene_animated.usda root layer: sublayers sun.usda (strongest) + scene.usda, with the time metadata

Sun angles: azimuth in degrees clockwise from north, elevation above the horizon.
A DistantLight shines along its -Z; rotateXYZ = (90 - elevation, 0, 180 - azimuth) turns +Z towards the sun
(x = east, y = north, z = up)."""

from __future__ import annotations

import datetime as dt
import math
import shutil
import subprocess
import sys
from pathlib import Path

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux

DEFAULT_SUN = "/World/lights/sun"
DEFAULT_SKY = "/World/lights/sky"
STRIP_FRAMES = 8
LIT_ELEVATION = 6.0  # deg: windows are lit while the sun is lower than this (dawn / dusk)


# ---- solar position ------------------------------------------------------------------------------
def solar_position(lat: float, lon: float, when: dt.datetime) -> tuple[float, float]:
    """(azimuth, elevation) in degrees of the sun at `when` (timezone-aware or UTC-naive), NOAA algorithm.
    Azimuth is clockwise from north; elevation is geometric (no refraction)."""
    if when.tzinfo is not None:
        when = when.astimezone(dt.timezone.utc).replace(tzinfo=None)
    jd = _julian_day(when)
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t)) + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
         + math.sin(3 * mr) * 0.000289)
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app_long))))
    y = math.tan(math.radians(eps / 2)) ** 2
    l0r = math.radians(l0)
    eq_time = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                               - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))  # minutes
    minutes = when.hour * 60 + when.minute + when.second / 60 + when.microsecond / 6e7
    true_solar = (minutes + eq_time + 4 * lon) % 1440  # lon east-positive, UTC
    ha = true_solar / 4 - 180
    if ha < -180:
        ha += 360
    latr, decr, har = math.radians(lat), math.radians(decl), math.radians(ha)
    cos_zen = math.sin(latr) * math.sin(decr) + math.cos(latr) * math.cos(decr) * math.cos(har)
    zen = math.acos(max(-1.0, min(1.0, cos_zen)))
    elev = 90 - math.degrees(zen)
    sin_zen = math.sin(zen) or 1e-9
    cos_az = (math.sin(latr) * cos_zen - math.sin(decr)) / (math.cos(latr) * sin_zen)
    az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
    az = (az + 180) % 360 if ha > 0 else (540 - az) % 360
    return az, elev


def _julian_day(when: dt.datetime) -> float:
    y, mo = when.year, when.month
    d = when.day + (when.hour + (when.minute + when.second / 60) / 60) / 24
    if mo <= 2:
        y, mo = y - 1, mo + 12
    a = y // 100
    return int(365.25 * (y + 4716)) + int(30.6001 * (mo + 1)) + d + 2 - a + a // 4 - 1524.5


def sun_times(lat: float, lon: float, date: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """(sunrise, sunset) in UTC (naive) of the solar day around local noon of `date` (elevation -0.833 deg)."""
    noon = dt.datetime(date.year, date.month, date.day, 12) - dt.timedelta(hours=lon / 15)  # ~ solar noon, UTC
    horizon = -0.833

    def bisect(a, b):
        fa = solar_position(lat, lon, a)[1] - horizon
        for _ in range(40):
            mid = a + (b - a) / 2
            fm = solar_position(lat, lon, mid)[1] - horizon
            if (fm > 0) == (fa > 0):
                a, fa = mid, fm
            else:
                b = mid
        return a + (b - a) / 2
    if solar_position(lat, lon, noon)[1] < horizon:
        raise ValueError(f"the sun does not rise at lat {lat} on {date}")
    return bisect(noon - dt.timedelta(hours=14), noon), bisect(noon, noon + dt.timedelta(hours=14))


def local_name(lon: float):
    """(tzinfo, label) of the area: America/Toronto-like zone if known, else a fixed offset from the longitude."""
    try:
        from zoneinfo import ZoneInfo

        if -90 < lon < -60:
            return ZoneInfo("America/Montreal"), "America/Montreal"
    except Exception:  # noqa: BLE001
        pass
    off = round(lon / 15)
    return dt.timezone(dt.timedelta(hours=off)), f"UTC{off:+d}"


# ---- colors --------------------------------------------------------------------------------------
def kelvin_rgb(k: float) -> tuple[float, float, float]:
    """Blackbody-ish color of a temperature (Tanner Helland's approximation), brightest channel = 1."""
    t = max(1000.0, min(12000.0, k)) / 100.0
    r = 255 if t <= 66 else 329.698727446 * (t - 60) ** -0.1332047592
    g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * (t - 60) ** -0.0755148492
    b = 255 if t >= 66 else (0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307)
    rgb = [max(0.0, min(255.0, v)) / 255.0 for v in (r, g, b)]
    top = max(rgb)
    return tuple(v / top for v in rgb)


def _interp(table, x):
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            t = (x - x0) / (x1 - x0)
            t = t * t * (3 - 2 * t)
            if isinstance(y0, tuple):
                return tuple(a + (b - a) * t for a, b in zip(y0, y1))
            return y0 + (y1 - y0) * t
    return table[-1][1]


SUN_KELVIN = [(-1, 1800), (0, 1900), (4, 2400), (8, 3000), (15, 3900), (25, 4800), (40, 5500), (90, 5600)]
SUN_TINT = [(0, (1.0, 0.86, 0.80)), (6, (1.0, 0.94, 0.9)), (15, (1.0, 1.0, 1.0)), (90, (1.0, 1.0, 1.0))]
SUN_POWER = [(0, 0.3), (4, 0.5), (10, 0.7), (25, 0.95), (90, 1.0)]
SKY_RISING = [(0, (0.86, 0.62, 0.80)), (5, (0.80, 0.70, 0.90)), (14, (0.72, 0.80, 0.98)), (35, (0.70, 0.82, 1.0)), (90, (0.70, 0.82, 1.0))]
SKY_SETTING = [(0, (0.96, 0.55, 0.52)), (5, (0.90, 0.60, 0.72)), (14, (0.74, 0.76, 0.96)), (35, (0.70, 0.82, 1.0)), (90, (0.70, 0.82, 1.0))]
SKY_POWER = [(0, 0.55), (6, 0.7), (20, 0.9), (40, 1.0), (90, 1.0)]


def sun_look(elev: float, rising: bool) -> dict:
    """Color / intensity factors of sun and sky for a sun elevation (deg)."""
    e = max(elev, 0.0)
    sun = tuple(c * t for c, t in zip(kelvin_rgb(_interp(SUN_KELVIN, elev)), _interp(SUN_TINT, e)))
    return {"sun_color": sun, "sun_k": _interp(SUN_KELVIN, elev), "sun_power": _interp(SUN_POWER, e),
            "sky_color": _interp(SKY_RISING if rising else SKY_SETTING, e), "sky_power": _interp(SKY_POWER, e)}


# ---- the layer -----------------------------------------------------------------------------------
def find_lights(stage: Usd.Stage) -> tuple[str | None, str | None]:
    """(sun path, sky path) of the scene: the first DistantLight (preferring `sun`) and DomeLight."""
    sun = sky = None
    for p in stage.Traverse():
        if p.IsA(UsdLux.DistantLight) and (sun is None or p.GetName() == "sun"):
            sun = str(p.GetPath())
        elif p.IsA(UsdLux.DomeLight) and (sky is None or p.GetName() == "sky"):
            sky = str(p.GetPath())
    return sun, sky


def _lit_track(prim: Usd.Prim, lit_states: list[tuple[int, bool]]):
    vis = UsdGeom.Imageable(prim).CreateVisibilityAttr()
    for f, lit in lit_states:
        vis.Set(UsdGeom.Tokens.inherited if lit else UsdGeom.Tokens.invisible, Usd.TimeCode(f))


def build_sun_layer(out: str | Path, lat: float, lon: float, date: dt.date, duration: float = 30.0,
                    fps: float = 60.0, scene: str | Path | None = None) -> dict:
    """Write the animation layer. Returns a summary dict (sunrise/sunset, noon elevation, frame count)."""
    rise, sset = sun_times(lat, lon, date)
    n = max(2, int(round(duration * fps)))
    sun_path, sky_path, base_sun, base_sky = DEFAULT_SUN, DEFAULT_SKY, 2.4, 1.1
    if scene and Path(scene).exists():
        st = Usd.Stage.Open(str(scene))
        sp, kp = find_lights(st)
        if sp:
            sun_path = sp
            v = UsdLux.DistantLight(st.GetPrimAtPath(sp)).GetIntensityAttr().Get()
            base_sun = float(v) if v else base_sun
        if kp:
            sky_path = kp
            v = UsdLux.DomeLight(st.GetPrimAtPath(kp)).GetIntensityAttr().Get()
            base_sky = float(v) if v else base_sky
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(out))
    stage.SetTimeCodesPerSecond(fps)
    stage.SetFramesPerSecond(fps)
    stage.SetStartTimeCode(0)
    stage.SetEndTimeCode(n - 1)
    sun = stage.OverridePrim(sun_path)
    sky = stage.OverridePrim(sky_path)
    rot = sun.CreateAttribute("xformOp:rotateXYZ", Sdf.ValueTypeNames.Float3)
    sun.CreateAttribute("xformOpOrder", Sdf.ValueTypeNames.TokenArray, custom=False).Set(["xformOp:rotateXYZ"])
    s_col = sun.CreateAttribute("inputs:color", Sdf.ValueTypeNames.Color3f)
    s_int = sun.CreateAttribute("inputs:intensity", Sdf.ValueTypeNames.Float)
    k_col = sky.CreateAttribute("inputs:color", Sdf.ValueTypeNames.Color3f)
    k_int = sky.CreateAttribute("inputs:intensity", Sdf.ValueTypeNames.Float)
    span = (sset - rise).total_seconds()
    noon_el, noon_t = -90.0, rise
    lit_states: list[tuple[int, bool]] = []  # (frame, windows lit) at each change
    for f in range(n):
        when = rise + dt.timedelta(seconds=span * f / (n - 1))
        az, el = solar_position(lat, lon, when)
        if el > noon_el:
            noon_el, noon_t = el, when
        lit = el < LIT_ELEVATION
        if not lit_states or lit_states[-1][1] != lit:
            lit_states.append((f, lit))
        el_l = max(el, 0.4)  # never below the ground plane
        look = sun_look(el, az < 180)
        tc = Usd.TimeCode(f)
        rot.Set(Gf.Vec3f(90 - el_l, 0, 180 - az), tc)
        s_col.Set(Gf.Vec3f(*look["sun_color"]), tc)
        s_int.Set(float(base_sun * look["sun_power"]), tc)
        k_col.Set(Gf.Vec3f(*look["sky_color"]), tc)
        k_int.Set(float(base_sky * look["sky_power"]), tc)
    n_lit = 0
    if scene and Path(scene).exists():
        lit_layer = out.with_name(out.stem + "_lit.usda")
        for p in st.Traverse():
            if p.GetName() == "lit_windows":  # buildings: lit windows live in the asset payloads, one track per building
                _lit_track(stage.OverridePrim(p.GetPath()), lit_states)
                n_lit += 1
            elif p.IsInstance() and p.GetPrototype().GetPrimAtPath(p.GetPrototype().GetPath().AppendPath("geo/lit_windows")):
                # instanced assets (street lamps, ...): overs inside an instance are ignored, so every instance
                # root gets one extra reference to a small shared layer holding the track for geo/lit_windows;
                # the prototype is still shared by all instances of a variant
                stage.OverridePrim(p.GetPath()).GetReferences().AddReference(f"./{lit_layer.name}")
                n_lit += 1
        if n_lit:
            # the references above may already have opened an older sun_lit.usda: reuse and clear it
            lay = Sdf.Layer.FindOrOpen(str(lit_layer))
            if lay:
                lay.Clear()
            else:
                lay = Sdf.Layer.CreateNew(str(lit_layer))
            ls = Usd.Stage.Open(lay)
            root = UsdGeom.Xform.Define(ls, "/lit")
            ls.SetDefaultPrim(root.GetPrim())
            _lit_track(ls.OverridePrim("/lit/geo/lit_windows"), lit_states)
            ls.GetRootLayer().Save()
    tz, tzname = local_name(lon)
    info = {"date": str(date), "lat": lat, "lon": lon, "frames": n, "fps": fps,
            "sunrise_utc": rise.isoformat(), "sunset_utc": sset.isoformat(), "timezone": tzname,
            "sunrise_local": rise.replace(tzinfo=dt.timezone.utc).astimezone(tz).strftime("%H:%M"),
            "sunset_local": sset.replace(tzinfo=dt.timezone.utc).astimezone(tz).strftime("%H:%M"),
            "noon_elevation": round(noon_el, 2), "sun": sun_path, "sky": sky_path,
            "sunrise_azimuth": round(solar_position(lat, lon, rise)[0], 1),
            "sunset_azimuth": round(solar_position(lat, lon, sset)[0], 1), "lit_window_meshes": n_lit}
    stage.GetRootLayer().customLayerData = {"scad_city_sun": {k: v for k, v in info.items()}}
    stage.GetRootLayer().Save()
    return info


def write_animated_scene(path: str | Path, sun_layer: str | Path, scene: str | Path, frames: int, fps: float):
    """Root layer sublayering sun.usda (strongest) + scene.usda, carrying the time metadata (only the
    root layer's metadata counts for a stage)."""
    from .usdio import rel

    stage = Usd.Stage.CreateNew(str(path))
    root = stage.GetRootLayer()
    root.subLayerPaths.append(rel(path, sun_layer))
    root.subLayerPaths.append(rel(path, scene))
    stage.SetTimeCodesPerSecond(fps)
    stage.SetFramesPerSecond(fps)
    stage.SetStartTimeCode(0)
    stage.SetEndTimeCode(frames - 1)
    stage.SetMetadata("upAxis", "Z")
    stage.SetMetadata("metersPerUnit", 1.0)
    stage.SetMetadata("defaultPrim", "World")
    root.Save()


def sun_direction(stage: Usd.Stage, sun_path: str, time) -> tuple[float, float, float]:
    """World direction FROM the scene TOWARDS the sun (for tests)."""
    m = UsdGeom.Xformable(stage.GetPrimAtPath(sun_path)).ComputeLocalToWorldTransform(time)
    d = m.TransformDir(Gf.Vec3d(0, 0, -1))  # light travels along -Z
    return (-d[0], -d[1], -d[2])


# ---- frames and contact strip ------------------------------------------------------------------
def render_frames(stage: str, out_dir: str | Path, frames: list[int], camera: str = "/World/cameras/iso",
                  width: int = 800) -> list[Path]:
    """usdrecord the given frames to out_dir/frame.<n>.png (cached: existing files are kept only if newer
    than the stage, so ninja decides when to re-render)."""
    from .render import _clean_env, find_usd_root

    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    root = find_usd_root()
    env = _clean_env(root)
    exe = str(root / "bin" / "usdrecord") if root else shutil.which("usdrecord", path=env["PATH"])
    if not exe or not Path(exe).exists():
        print("warning: usdrecord not found; skipping render", file=sys.stderr)
        return []
    spec = ",".join(str(f) for f in frames)
    cmd = [exe, "--disableCameraLight", "--purposes", "render", "--camera", camera, "-w", str(width), "--frames", spec, stage,
           str(out_dir / "frame.####.png")]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    files = sorted(out_dir.glob("frame.*.png"))
    if r.returncode != 0 or len(files) != len(frames):
        print(r.stdout[-2000:], r.stderr[-2000:], file=sys.stderr)
        raise RuntimeError(f"usdrecord failed ({r.returncode}, {len(files)}/{len(frames)} frames)")
    return files


def sun_strip(stage: str, out_png: str | Path, camera: str = "/World/cameras/iso", count: int = STRIP_FRAMES,
              width: int = 640, cols: int = 4) -> bool:
    """Render `count` frames evenly spread over the animation and assemble them in a labeled grid."""
    from PIL import Image, ImageDraw

    st = Usd.Stage.Open(stage)
    last = int(st.GetEndTimeCode())
    frames = [round(i * last / max(1, count - 1)) for i in range(count)]
    out_png = Path(out_png)
    tmp = out_png.parent / "sun_frames"
    files = render_frames(stage, tmp, frames, camera, width)
    if not files:
        return False
    info = {}
    for lp in st.GetLayerStack():
        d = lp.customLayerData.get("scad_city_sun")
        if d:
            info = dict(d)
    lat, lon = info.get("lat"), info.get("lon")
    tz, _ = local_name(lon if lon is not None else -73.5)
    rise = dt.datetime.fromisoformat(info["sunrise_utc"]) if info else None
    sset = dt.datetime.fromisoformat(info["sunset_utc"]) if info else None
    imgs = [Image.open(f).convert("RGB") for f in files]
    w, h = imgs[0].size
    rows = math.ceil(len(imgs) / cols)
    sheet = Image.new("RGB", (cols * w, rows * h), (20, 20, 26))
    draw = ImageDraw.Draw(sheet)
    for i, (img, f) in enumerate(zip(imgs, frames)):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.paste(img, (x, y))
        label = f"frame {f}"
        if rise is not None:
            when = rise + (sset - rise) * (f / last)
            az, el = solar_position(lat, lon, when)
            local = when.replace(tzinfo=dt.timezone.utc).astimezone(tz).strftime("%H:%M")
            label = f"{local}  el {el:.0f}  az {az:.0f}  (frame {f})"
        draw.rectangle([x + 6, y + 6, x + 8 + 7 * len(label), y + 22], fill=(0, 0, 0))
        draw.text((x + 10, y + 8), label, fill=(255, 255, 255))
    sheet.save(out_png)
    return True


def sun_gif(stage: str, out_gif: str | Path, camera: str = "/World/cameras/iso", count: int = 48,
            width: int = 640, fps: float = 12.0, max_mb: float = 3.0) -> bool:
    """Render `count` evenly spaced frames of an animated scene (one usdrecord run) into a looping GIF
    (one shared palette, no dithering); the width shrinks until the file is under `max_mb`."""
    from PIL import Image

    st = Usd.Stage.Open(stage)
    last = int(st.GetEndTimeCode())
    frames = [round(i * last / max(1, count - 1)) for i in range(count)]
    out_gif = Path(out_gif)
    out_gif.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_gif.parent / "sun_gif_frames"
    files = render_frames(stage, tmp, frames, camera, width)
    if not files:
        return False
    imgs = [Image.open(f).convert("RGB") for f in files]
    try:
        while True:
            pal_src = Image.new("RGB", (imgs[0].width, imgs[0].height * 8))
            for k, im in enumerate(imgs[:: max(1, len(imgs) // 8)][:8]):
                pal_src.paste(im, (0, k * imgs[0].height))
            pal = pal_src.quantize(256, dither=Image.Dither.NONE)
            q = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in imgs]
            q[0].save(out_gif, save_all=True, append_images=q[1:], duration=round(1000 / fps), loop=0, optimize=True)
            if out_gif.stat().st_size <= max_mb * 1e6 or imgs[0].width < 320:
                break
            imgs = [im.resize((im.width * 4 // 5, im.height * 4 // 5), Image.LANCZOS) for im in imgs]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return True
