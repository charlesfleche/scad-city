"""Projection between lat/lon and local meters (x = east, y = north)."""

from __future__ import annotations

import math

EARTH_RADIUS = 6371008.8


class Projection:
    """Equirectangular projection around an origin; accurate enough for a city block."""

    def __init__(self, lat0: float, lon0: float):
        self.lat0, self.lon0 = lat0, lon0
        self.ky = math.radians(1) * EARTH_RADIUS
        self.kx = self.ky * math.cos(math.radians(lat0))

    def to_local(self, lat: float, lon: float) -> tuple[float, float]:
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)

    def to_latlon(self, x: float, y: float) -> tuple[float, float]:
        return (self.lat0 + y / self.ky, self.lon0 + x / self.kx)
