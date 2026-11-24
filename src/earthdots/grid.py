import hashlib
import json
import math
from pathlib import Path

STEPS = (1, 2, 5, 10)


class Grid:
    def __init__(self, path: Path):
        raw = path.read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        self.data = json.loads(raw)

    def get(self, step: int) -> dict:
        if step not in STEPS:
            raise ValueError("Unsupported grid step")
        return {
            "step": step, "width": 360 // step, "height": 180 // step,
            "truth": self.data["grids"][str(step)],
            "sha256": self.sha256, "source": self.data["source"],
        }


def location(index: int, step: int) -> tuple[float, float]:
    row, col = divmod(index, 360 // step)
    return 90 - step / 2 - row * step, -180 + step / 2 + col * step


def weight(lat: float) -> float:
    return math.cos(math.radians(lat))
