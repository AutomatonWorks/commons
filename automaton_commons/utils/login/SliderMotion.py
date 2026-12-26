from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np

# still time after the press and before the release, inside the drag's total
DRAG_HOLD_SECONDS = 0.1
DRAG_FRAME_MS = 8
# how far the arc leaves the straight line and how much the hand shakes, as a part of the distance
BOW_RATIO = (0.03, 0.07)
TREMOR_RATIO = 0.01
# (share of the shake, lowest hz, highest hz): unequal shares, so the waves never cancel each other out
TREMOR_WAVES = ((0.7, 6.0, 8.0), (0.3, 10.0, 14.0))


def EaseInOut(progress: float) -> float:
    p = min(1.0, max(0.0, progress))
    return (p ** 3) * ((p * ((6 * p) - 15)) + 10)


@dataclass(frozen=True)
class _Tremor:
    size: float
    waves: tuple[tuple[float, float, float], ...]   # (share, hz, phase)

    @classmethod
    def Random(cls, size: float, rng: np.random.Generator) -> _Tremor:
        waves = tuple((share, float(rng.uniform(lowest, highest)), float(rng.uniform(0, 2 * math.pi)))
                      for share, lowest, highest in TREMOR_WAVES)
        return cls(size, waves)

    def At(self, elapsed: float) -> float:
        return self.size * sum(share * math.sin((2 * math.pi * hz * elapsed) + phase)
                               for share, hz, phase in self.waves)


@dataclass(frozen=True)
class HandPath:
    """Half an ellipse between two points, with a tremor that fades out at both ends."""
    start: tuple[int, int]
    end: tuple[int, int]
    seconds: float
    bow: float
    tremorX: _Tremor
    tremorY: _Tremor

    @classmethod
    def Random(cls, start: tuple[int, int], end: tuple[int, int], seconds: float,
               rng: np.random.Generator) -> HandPath:
        distance = math.dist(start, end)
        bow = distance * float(rng.uniform(*BOW_RATIO)) * float(rng.choice((-1, 1)))
        tremor = distance * TREMOR_RATIO
        return cls(start, end, seconds, bow, _Tremor.Random(tremor, rng), _Tremor.Random(tremor, rng))

    def At(self, elapsed: float) -> tuple[int, int]:
        progress = min(1.0, max(0.0, elapsed / self.seconds))
        eased = EaseInOut(progress)
        arc = 2 * self.bow * math.sqrt(max(0.0, eased * (1 - eased)))
        fade = math.sin(math.pi * progress)
        x = self.start[0] + ((self.end[0] - self.start[0]) * eased) + (fade * self.tremorX.At(elapsed))
        y = self.start[1] + ((self.end[1] - self.start[1]) * eased) + arc + (fade * self.tremorY.At(elapsed))
        return round(x), round(y)


def DragMouse(x0: int, y0: int, x1: int, y1: int, seconds: float, rng: np.random.Generator) -> None:
    from yorha import MouseClick, MouseMove, Sleep

    MouseMove(x0, y0, 0)
    MouseClick("left", downOrUp="D")
    try:
        pressed = time.perf_counter()
        Sleep(round(DRAG_HOLD_SECONDS * 1000))
        glideStart = time.perf_counter()
        glideSeconds = (pressed + seconds - DRAG_HOLD_SECONDS) - glideStart
        path = HandPath.Random((x0, y0), (x1, y1), glideSeconds, rng)
        # Placed by the clock, so a late Sleep does not stretch the drag
        while (elapsed := time.perf_counter() - glideStart) < glideSeconds:
            MouseMove(*path.At(elapsed), 0)
            Sleep(DRAG_FRAME_MS)
        MouseMove(x1, y1, 0)
        Sleep(max(0, round((pressed + seconds - time.perf_counter()) * 1000)))
    finally:
        MouseClick("left", downOrUp="U")
