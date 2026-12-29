"""Finds a target's round icon (a bright disc in a dark ring) and reads the distance label next to it ("16.0m") in a few
ms, by comparing with pictures of the icon and the digits. Pixels are those of a 1440 lines high screen."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import numpy as np

from automaton_commons.pathfinding.VisionPack import LazyLibrary

cv2 = LazyLibrary("cv2")

# The icon breathes between these disc radii
RADII = (10, 12, 14, 16)
DISC = 220
SHRINK = 0.5
ICON_SCORE, UNIT_SCORE, DIGIT_SCORE = 0.86, 0.75, 0.70
# Places tried for a label: a lit button of the game's interface can look more like the icon than the icon does
PLACES = 4
# Hits this close are one place, in pixels of the shrunk picture
PLACE_SIZE = 12
# Searched around the last icon before the whole area
NEAR_X, NEAR_Y = 260, 160
# The label is this near the icon
LABEL_X, LABEL_ABOVE, LABEL_BELOW = 160, 110, 100
DIGIT_PITCH = 12


class Marker(NamedTuple):
    distance: float
    x: int
    y: int


def _IconTemplate(radius: int) -> tuple[np.ndarray, np.ndarray]:
    size = 2 * (radius + 11) + 1
    middle = (size * 4) // 2
    icon, mask = np.zeros((size * 4, size * 4), np.uint8), np.zeros((size * 4, size * 4), np.uint8)
    cv2.circle(mask, (middle, middle), (radius + 6) * 4, 255, -1)
    cv2.circle(icon, (middle, middle), radius * 4, DISC, -1)
    shape = (round(size * SHRINK), round(size * SHRINK))
    mask = cv2.resize(mask, shape, interpolation=cv2.INTER_AREA) > 127
    return cv2.resize(icon, shape, interpolation=cv2.INTER_AREA), mask.astype(np.uint8)


class MarkerReader:
    def __init__(self, glyphFile: Path, area: tuple[int, int, int, int]) -> None:
        """glyphFile: npz of grey pictures named 0 to 9 and m. area: where the icon can be, x1, y1, x2, y2."""
        with np.load(glyphFile) as data:
            glyphs = {name: data[name] for name in data.files}
        self._unit = glyphs.pop("m")
        self._digits = glyphs
        self._area = area
        self._templates = [_IconTemplate(radius) for radius in RADII]
        self._last: tuple[int, int] | None = None

    def Read(self, picture: np.ndarray) -> Marker | None:
        """None unless both the icon and its distance are read."""
        found = self._ReadNear(picture, self._last) if self._last else None
        found = found or self._ReadNear(picture, None)
        self._last = (found.x, found.y) if found else None
        return found

    def _ReadNear(self, picture: np.ndarray, near: tuple[int, int] | None) -> Marker | None:
        for x, y in self._FindIcons(picture, near):
            distance = self._ReadLabel(picture, x, y)
            if distance:
                return Marker(distance, x, y)
        return None

    def _FindIcons(self, picture: np.ndarray, near: tuple[int, int] | None) -> list[tuple[int, int]]:
        """The places that look like the icon, the likeliest first."""
        x1, y1, x2, y2 = self._area
        if near:
            x1, y1 = max(x1, near[0] - NEAR_X), max(y1, near[1] - NEAR_Y)
            x2, y2 = min(x2, near[0] + NEAR_X), min(y2, near[1] + NEAR_Y)
        gray = cv2.cvtColor(picture[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, None, fx=SHRINK, fy=SHRINK, interpolation=cv2.INTER_AREA)
        found: list[tuple[float, int, int]] = []
        for template, mask in self._templates:
            if (small.shape[0] < template.shape[0]) or (small.shape[1] < template.shape[1]):
                continue
            score = cv2.matchTemplate(small, template, cv2.TM_CCOEFF_NORMED, mask=mask)
            score[~np.isfinite(score)] = 0
            half = template.shape[0] / 2
            for _ in range(PLACES):
                _, value, _, (column, row) = cv2.minMaxLoc(score)
                if value < ICON_SCORE:
                    break
                found.append((value, int((column + half) / SHRINK) + x1, int((row + half) / SHRINK) + y1))
                score[max(0, row - PLACE_SIZE): row + PLACE_SIZE + 1, max(0, column - PLACE_SIZE): column + PLACE_SIZE + 1] = 0
        places: list[tuple[int, int]] = []
        for _, x, y in sorted(found, reverse=True):
            if all((max(abs(x - other[0]), abs(y - other[1])) * SHRINK) > PLACE_SIZE for other in places):
                places.append((x, y))
        return places[:PLACES]

    def _ReadLabel(self, picture: np.ndarray, x: int, y: int) -> float:
        """0 when it is not read."""
        rows = np.clip(np.arange(y - LABEL_ABOVE, y + LABEL_BELOW), 0, picture.shape[0] - 1)
        columns = np.clip(np.arange(x - LABEL_X, x + LABEL_X), 0, picture.shape[1] - 1)
        gray = cv2.cvtColor(picture[rows[:, None], columns], cv2.COLOR_BGR2GRAY)
        _, sure, _, (left, top) = cv2.minMaxLoc(cv2.matchTemplate(gray, self._unit, cv2.TM_CCOEFF_NORMED))
        if sure < UNIT_SCORE:
            return 0
        chosen: list[tuple[float, float, str]] = []
        for score, center, name in sorted(self._DigitsBefore(gray, left, top + self._unit.shape[0]), reverse=True):
            if all(abs(center - other[1]) > DIGIT_PITCH for other in chosen):
                chosen.append((score, center, name))
        if not (2 <= len(chosen) <= 3):
            return 0
        # The point is not looked for: the last digit is always the decimal one
        return int("".join(name for _, _, name in sorted(chosen, key=lambda one: one[1]))) / 10

    def _DigitsBefore(self, gray: np.ndarray, left: int, bottom: int) -> list[tuple[float, float, str]]:
        """(score, centre, digit) of everything that looks like a digit left of the unit, on its line."""
        found = []
        start = max(0, left - 100)
        for name, glyph in self._digits.items():
            if not name.isdigit():
                continue
            strip = gray[max(0, bottom - glyph.shape[0] - 3): min(gray.shape[0], bottom + 3),
                         start: min(gray.shape[1], left + 9)]
            if (strip.shape[0] < glyph.shape[0]) or (strip.shape[1] < glyph.shape[1]):
                continue
            scores = cv2.matchTemplate(strip, glyph, cv2.TM_CCOEFF_NORMED).max(0)
            found += [(float(scores[column]), start + int(column) + (glyph.shape[1] / 2), name)
                      for column in np.flatnonzero(scores > DIGIT_SCORE)]
        return found
