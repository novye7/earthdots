"""Rebuild frozen point labels: uv run --group data python scripts/prepare_data.py."""

import hashlib
import json
from pathlib import Path

import httpx
import numpy as np
import shapely

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "f1890d9f152c896d250a77557a5751a93d494776"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{COMMIT}/geojson"


def main():
    cache = ROOT / ".cache" / "natural-earth"
    cache.mkdir(parents=True, exist_ok=True)
    sources = []
    geometries = []
    for name in ("ne_10m_land", "ne_10m_lakes"):
        path = cache / f"{name}.geojson"
        url = f"{BASE}/{name}.geojson"
        if not path.exists():
            response = httpx.get(url, timeout=120, follow_redirects=True)
            response.raise_for_status()
            path.write_bytes(response.content)
        raw = path.read_bytes()
        sources.append({"url": url, "sha256": hashlib.sha256(raw).hexdigest()})
        features = json.loads(raw)["features"]
        parts = [shapely.from_geojson(json.dumps(f["geometry"])) for f in features]
        geometry = shapely.union_all(shapely.make_valid(parts))
        shapely.prepare(geometry)
        geometries.append(geometry)
        print(f"Loaded {name}: {len(features):,} features", flush=True)
    land, lakes = geometries
    result = {
        "source": {"name": "Natural Earth 1:10m · v5.1.2", "commit": COMMIT,
                   "license": "Public domain", "lakes": "water", "sampling": "cell centers",
                   "files": sources},
        "grids": {},
    }
    for step in (1, 2, 5, 10):
        lons, lats = np.meshgrid(np.arange(-180 + step / 2, 180, step),
                                 np.arange(90 - step / 2, -90, -step))
        truth = shapely.intersects_xy(land, lons, lats) & ~shapely.intersects_xy(lakes, lons, lats)
        result["grids"][str(step)] = truth.astype(int).ravel().tolist()
        weights = np.cos(np.radians(lats))
        print(f"{step}°: {truth.size:,} points, land {np.sum(truth * weights) / weights.sum():.2%}")
    output = ROOT / "src" / "earthdots" / "data" / "truth.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, separators=(",", ":")) + "\n")
    print(output)


if __name__ == "__main__":
    main()
