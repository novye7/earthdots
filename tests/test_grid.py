import math

from earthdots.config import TRUTH_PATH, Settings
from earthdots.grid import Grid, location, weight


def test_grid_geometry_and_lakes():
    grid = Grid(TRUTH_PATH)
    data = grid.get(2)
    assert len(data["truth"]) == 16200
    assert location(0, 2) == (89, -179)
    assert location(16199, 2) == (-89, 179)
    assert data["source"]["lakes"] == "water"
    def label(lat, lon):
        idx = int((89 - lat) / 2) * 180 + int((lon + 179) / 2)
        return data["truth"][idx]
    assert label(-1, 33) == 0  # Lake Victoria
    assert label(43, -87) == 0  # Lake Michigan
    assert label(39, -101) == 1  # continental US
    assert label(-89, 1) == 1  # Antarctica
    assert label(1, -139) == 0  # Pacific
    weights = [weight(location(i, 2)[0]) for i in range(16200)]
    land_fraction = sum(w * y for w, y in zip(weights, data["truth"])) / sum(weights)
    assert .28 < land_fraction < .30
    assert math.isclose(weight(60) / weight(0), .5)


def test_truth_file_ships_inside_the_package():
    assert Settings().truth_path == TRUTH_PATH and TRUTH_PATH.is_file()
    assert TRUTH_PATH.parent.parent.name == "earthdots"
