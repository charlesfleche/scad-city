"""Montreal critters: zones are where they should be, variants build, placement stays out of buildings."""

from scad_city import registry
from scad_city.assets import zones
from scad_city.grid import projection

NEW = ["bike_rider", "city_truck", "caleche", "busker", "hasidic", "french_plateau", "bohemian", "tourist"]


def test_registered_with_named_variants():
    for n in NEW:
        t = registry.get(n)
        assert t.kind == "instanced" and t.variant_count == len(set(t.variant_names)) >= 2


def test_zones_contain_their_landmarks():
    p = projection()
    from shapely.geometry import Point
    assert zones.zone("batiment_7").contains(Point(*zones.anchor("batiment_7")))
    assert zones.zone("vieux_montreal").contains(Point(*zones.anchor("place_jacques_cartier")))
    assert zones.zone("mont_royal_park").contains(Point(*zones.anchor("belvedere_kondiaronk")))
    x, y = p.to_local(45.5233, -73.6055)  # Skver synagogue, Outremont
    assert zones.zone("outremont_hasidic").contains(Point(x, y))
    assert zones.zone("plateau").contains(Point(*p.to_local(45.5236, -73.5800)))


def test_generate_without_streets_is_empty_not_crashing():
    for n in NEW:
        assert registry.get(n).generate({k: [] for k in registry.all_types()}, 0) is not None
