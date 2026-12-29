"""The part of the game's picture the walk looks at, at the size everything in it was measured: LINES lines high."""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from automaton_commons.pathfinding.VisionPack import LazyLibrary
from yorha.vision.Geometry import _16_10BaseHeight

cv2 = LazyLibrary("cv2")

LINES = 1440


class Framing(NamedTuple):
    # client rows left out above and below: the interface of a 16:10 screen is the 16:9 one with this much more around it
    skipped: int
    scale: float

    @classmethod
    def Of(cls, height: int) -> Framing:
        base, skipped = _16_10BaseHeight(height)
        return cls(skipped, LINES / base)

    def Cut(self, picture: np.ndarray) -> np.ndarray:
        kept = picture[self.skipped: picture.shape[0] - self.skipped]
        if self.scale == 1:
            return kept
        return cv2.resize(kept, (round(kept.shape[1] * self.scale), LINES), interpolation=cv2.INTER_LINEAR)

    def Aspect(self, width: int, height: int) -> float:
        return width / (height - (2 * self.skipped))

    def Point(self, x: float, y: float) -> tuple[int, int]:
        """A client point in the cut picture."""
        return int(x * self.scale), int((y - self.skipped) * self.scale)
