"""Island terrain: a bare-earth height grid in island meters, and heightfield meshes per tile.

Source: NRCan MRDEM-30 DTM (30 m, Canada-wide Cloud-Optimized GeoTIFF, EPSG:3979), read by HTTP
range requests (only the island window), resampled bilinearly onto the island grid (`grid.projection()`)
at 10 m. Cached as build/dem/island.npy (float32, row 0 = south) + build/dem/island.json.
Heights are meters above DATUM (6 m above sea level, about the St. Lawrence at Montreal), so the
river sits near z = 0 and the Mont-Royal summit near z = 227.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import grid

DEM_URL = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif"
SOURCE = "NRCan MRDEM-30 DTM (Natural Resources Canada), Open Government Licence - Canada"
DATUM = 6.0  # z = 0 is 6 m above sea level (St. Lawrence at Montreal)
DEFAULT_STEP = 10.0
DEFAULT_PATH = Path("build/dem/island.npy")


# ---- download ----------------------------------------------------------------------------
def download(bbox=grid.ISLAND_BBOX, step: float = DEFAULT_STEP, out: str | Path = DEFAULT_PATH,
             url: str = DEM_URL) -> Path:
    """Read the bbox window of the COG and resample it onto the island grid; write .npy + .json."""
    import rasterio
    from rasterio.transform import rowcol
    from rasterio.warp import transform as warp_transform
    from rasterio.windows import Window

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    p = grid.projection()
    s, w, n, e = bbox
    x0, y0 = p.to_local(s, w)
    x1, y1 = p.to_local(n, e)
    x0, y0 = np.floor(x0 / step) * step, np.floor(y0 / step) * step
    nx, ny = int(np.ceil((x1 - x0) / step)) + 1, int(np.ceil((y1 - y0) / step)) + 1
    xs, ys = x0 + step * np.arange(nx), y0 + step * np.arange(ny)
    X, Y = np.meshgrid(xs, ys)
    lat = p.lat0 + Y / p.ky
    lon = p.lon0 + X / p.kx
    with rasterio.open(url) as d:
        ex, ey = warp_transform("EPSG:4326", d.crs, lon.ravel(), lat.ravel())
        ex, ey = np.asarray(ex).reshape(X.shape), np.asarray(ey).reshape(X.shape)
        inv = ~d.transform
        fc, fr = inv * (ex, ey)  # fractional pixel coords (pixel corner origin)
        c0, c1 = int(np.floor(fc.min())) - 2, int(np.ceil(fc.max())) + 3
        r0, r1 = int(np.floor(fr.min())) - 2, int(np.ceil(fr.max())) + 3
        src = d.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype(np.float64)
        nodata = d.nodata
    bad = ~np.isfinite(src) | (src <= -1000) | (src == nodata)
    if bad.any():  # open water can be nodata: sea level there, which is below DATUM
        src[bad] = 0.0
    # bilinear sample, pixel centers at +0.5
    u, v = fc - 0.5 - c0, fr - 0.5 - r0
    iu, iv = np.clip(np.floor(u).astype(int), 0, src.shape[1] - 2), np.clip(np.floor(v).astype(int), 0, src.shape[0] - 2)
    fu, fv = np.clip(u - iu, 0, 1), np.clip(v - iv, 0, 1)
    z = (src[iv, iu] * (1 - fu) * (1 - fv) + src[iv, iu + 1] * fu * (1 - fv)
         + src[iv + 1, iu] * (1 - fu) * fv + src[iv + 1, iu + 1] * fu * fv)
    np.save(out, (z - DATUM).astype(np.float32))
    meta = {"x0": float(x0), "y0": float(y0), "step": step, "nx": nx, "ny": ny, "datum": DATUM,
            "bbox": list(bbox), "origin": [grid.ORIGIN_LAT, grid.ORIGIN_LON], "source": SOURCE, "url": url,
            "nodata_cells": int(bad.sum()),
            "note": "heights in meters above datum (sea level + 6 m); row 0 = south; z[iy, ix] at (x0+ix*step, y0+iy*step)"}
    out.with_suffix(".json").write_text(json.dumps(meta, indent=2))
    return out


# ---- terrain -----------------------------------------------------------------------------
class Terrain:
    """A regular height grid in island meters. `data[iy, ix]` is the height at (x0 + ix*step, y0 + iy*step)."""

    def __init__(self, data: np.ndarray, x0: float, y0: float, step: float):
        self.data = np.asarray(data, dtype=np.float32) if not isinstance(data, np.memmap) else data
        self.x0, self.y0, self.step = float(x0), float(y0), float(step)
        self.ny, self.nx = self.data.shape

    @classmethod
    def load(cls, path: str | Path = DEFAULT_PATH) -> "Terrain":
        path = Path(path)
        meta = json.loads(path.with_suffix(".json").read_text())
        return cls(np.load(path, mmap_mode="r"), meta["x0"], meta["y0"], meta["step"])

    def height(self, x, y):
        """Bilinear height (m above datum) at island meters; numpy in, numpy out. Clamped outside the grid."""
        x, y = np.broadcast_arrays(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))
        u = np.clip((x - self.x0) / self.step, 0, self.nx - 1)
        v = np.clip((y - self.y0) / self.step, 0, self.ny - 1)
        iu, iv = np.minimum(u.astype(int), self.nx - 2), np.minimum(v.astype(int), self.ny - 2)
        fu, fv = u - iu, v - iv
        d = self.data
        return (d[iv, iu] * (1 - fu) * (1 - fv) + d[iv, iu + 1] * fu * (1 - fv)
                + d[iv + 1, iu] * (1 - fu) * fv + d[iv + 1, iu + 1] * fu * fv)

    def tile_heightfield(self, i: int, j: int, step: float = 10.0, skirt: float = 0.0):
        """Tile-local quad mesh (points (N,3) float32, faceVertexCounts, faceVertexIndices).

        Vertices sit on a regular grid of ~`step` meters (SIZE/round(SIZE/step) exactly, so both edges of a
        tile fall on vertices): neighbouring tiles sample the same world positions along a shared edge and
        have identical edge vertices, whatever the step. Winding is counter-clockwise seen from +Z.
        With skirt > 0, a ring of faces drops `skirt` meters below each edge vertex to hide cracks between
        tiles of different step.
        """
        n = max(1, round(grid.SIZE / step))
        t = np.linspace(0.0, grid.SIZE, n + 1)
        lx, ly = np.meshgrid(t, t)  # (n+1, n+1), row = y
        ox, oy = grid.tile_origin(i, j)
        z = self.height(lx + ox, ly + oy)
        pts = np.stack([lx, ly, z], axis=-1).reshape(-1, 3)
        idx = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
        a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]
        quads = np.stack([a, b, c, d], axis=-1).reshape(-1, 4)
        if skirt > 0:
            ring = np.concatenate([idx[0, :-1], idx[:-1, -1], idx[-1, :0:-1], idx[:0:-1, 0]])  # CCW boundary
            m = len(ring)
            pts = np.concatenate([pts, pts[ring] - [0, 0, skirt]])
            low = (n + 1) ** 2 + np.arange(m)
            nxt = np.roll(np.arange(m), -1)
            # outward-facing wall: edge i -> i+1 (CCW seen from above), dropped copies below
            wall = np.stack([ring, low, low[nxt], ring[nxt]], axis=-1)
            quads = np.concatenate([quads, wall])
        return (pts.astype(np.float32), np.full(len(quads), 4, dtype=np.int32),
                quads.reshape(-1).astype(np.int32))

    def save(self, path: str | Path):
        """Write `path` (.npy) + .json in the same layout as the DEM cache (only when the content changes)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = json.dumps({"x0": self.x0, "y0": self.y0, "step": self.step, "nx": self.nx, "ny": self.ny, "datum": DATUM})
        if path.exists() and path.with_suffix(".json").exists() and path.with_suffix(".json").read_text() == meta:
            if np.array_equal(np.load(path), self.data):
                return path
        np.save(path, self.data)
        path.with_suffix(".json").write_text(meta)
        return path

    def crop(self, minx, miny, maxx, maxy, margin: float = 0.0) -> "Terrain":
        """The part of the grid covering a bounding box (island meters), so area files stay small."""
        i0 = max(0, int(np.floor((minx - margin - self.x0) / self.step)))
        j0 = max(0, int(np.floor((miny - margin - self.y0) / self.step)))
        i1 = min(self.nx, int(np.ceil((maxx + margin - self.x0) / self.step)) + 2)
        j1 = min(self.ny, int(np.ceil((maxy + margin - self.y0) / self.step)) + 2)
        return Terrain(self.data[j0:j1, i0:i1].copy(), self.x0 + i0 * self.step, self.y0 + j0 * self.step, self.step)

    def flatten_bodies(self, bodies) -> "Terrain":
        """`bodies`: [(polygon, level)] in island meters. Every cell touched by a polygon is set to `level`
        (a water body is a constant-height basin, so its surface is flat; small ponds still get a cell)."""
        from rasterio.features import rasterize
        from rasterio.transform import Affine

        out = Terrain(self.data.copy(), self.x0, self.y0, self.step)
        bodies = [(p, lv) for p, lv in bodies if not p.is_empty]
        if not bodies:
            return out
        tr = Affine(self.step, 0, self.x0 - self.step / 2, 0, self.step, self.y0 - self.step / 2)
        mask = rasterize([(p, i + 1) for i, (p, _) in enumerate(bodies)], out_shape=self.data.shape, transform=tr,
                         fill=0, dtype="int32", all_touched=True)
        levels = np.array([lv for _, lv in bodies], dtype=np.float32)
        sel = mask > 0
        out.data[sel] = levels[mask[sel] - 1]
        return out

    def shore_level(self, polygon, q: float = 15.0) -> float:
        """Height of the shore of a polygon: a low percentile of the terrain along its outline."""
        pts = []
        for ring in [polygon.exterior, *polygon.interiors]:
            line = np.asarray(ring.coords)
            seg = np.hypot(*np.diff(line, axis=0).T)
            for k in range(len(line) - 1):
                m = max(1, int(np.ceil(seg[k] / self.step)))
                f = np.arange(m) / m
                pts.append(line[k] + (line[k + 1] - line[k]) * f[:, None])
        p = np.concatenate(pts)
        return float(np.percentile(self.height(p[:, 0], p[:, 1]), q))

    def flattened(self, polygons, level: float, all_touched: bool = False) -> "Terrain":
        """A copy where every grid cell whose vertex lies inside a polygon (island meters) is set to `level`.
        Use it for water (rivers, the canal): constant height, so the water surface is flat."""
        from rasterio.features import rasterize
        from rasterio.transform import Affine

        polys = [p for p in polygons if not p.is_empty]
        out = Terrain(self.data.copy(), self.x0, self.y0, self.step)
        if not polys:
            return out
        # affine with row 0 = south: pixel (col,row) center at (x0 + col*step, y0 + row*step)
        tr = Affine(self.step, 0, self.x0 - self.step / 2, 0, self.step, self.y0 - self.step / 2)
        mask = rasterize([(p, 1) for p in polys], out_shape=self.data.shape, transform=tr, fill=0, dtype="uint8",
                         all_touched=all_touched)
        out.data[mask == 1] = level
        return out

    def footprint_range(self, polygon) -> tuple[float, float]:
        """(min, max) terrain height along the outline of a polygon (island meters): for a building plinth."""
        pts = []
        for ring in [polygon.exterior, *polygon.interiors]:
            line = np.asarray(ring.coords)
            seg = np.hypot(*np.diff(line, axis=0).T)
            for k in range(len(line) - 1):
                m = max(1, int(np.ceil(seg[k] / (self.step / 2))))
                f = np.arange(m) / m
                pts.append(line[k] + (line[k + 1] - line[k]) * f[:, None])
        p = np.concatenate(pts)
        h = self.height(p[:, 0], p[:, 1])
        return float(h.min()), float(h.max())
