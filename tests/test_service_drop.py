from scad_city.assets.base import Shape
from scad_city.assets.utilities import ServiceDrop


def _sq(x0, y0, x1, y1):
    return Shape("polygon", [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]], {"height": 9.0}, "b", "building_residential")


def test_service_drops_reach_facade_and_skip_blocked():
    pole = Shape("point", [[(0.0, 0.0)]], {"run": "r", "idx": 0, "angle": 0.0}, "gen/pole/r/0", "utility_pole")
    near, behind = _sq(10, -5, 20, 5), _sq(30, -5, 40, 5)  # `behind` is hidden by `near`
    drops = ServiceDrop().generate({"utility_pole": [pole], "building_residential": [near, behind]}, 0)
    assert len(drops) == 1
    (a, b), p = drops[0].rings[0], drops[0].params
    assert abs(b[0] - 10) < 0.1 and p["wall_z"] == 8.0
    parts = ServiceDrop().build_aggregate([{"rings": drops[0].rings, "params": p}], {}, "default", None, None, None)
    assert sum(len(x.shape.t) for x in parts) < 100
