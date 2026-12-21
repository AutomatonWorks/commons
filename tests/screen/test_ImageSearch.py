import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

import numpy as np  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402

from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot  # noqa: E402
from yorha.vision import Capture as ScreenSnapshotModule  # noqa: E402
from yorha.vision.Capture import Frame  # noqa: E402

WIDTH = 64
HEIGHT = 48
RED = 0xFF0000
GREEN = 0x00FF00
BLACK = 0x000000


def AreaOf(pixels, x1, y1, x2, y2) -> Frame:
    """What ScreenSnapshot._capture returns for this area of a fake screen."""
    full = Frame(1, pixels)
    clipped = full.Clip(x1, y1, x2, y2)
    if clipped is None:
        return Frame(1, np.zeros((0, 0, 4), dtype=np.uint8), max(int(x1), 0), max(int(y1), 0))
    return Frame(1, full.Area(*clipped).copy(), clipped[0], clipped[1])


class FakeScreen:
    """Stands in for the capture thread: each capture publishes a new frame of `pixels`."""

    def __init__(self) -> None:
        self.pixels = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)

    def paint(self, x: int, y: int, color: int) -> None:
        self.pixels[y, x, :3] = [color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF]

    def Capture(self, x1, y1, x2, y2) -> Frame:
        return AreaOf(self.pixels, x1, y1, x2, y2)


@pytest.fixture
def screen(host, monkeypatch):
    fake = FakeScreen()
    monkeypatch.setattr(ScreenSnapshot, "_Capture", classmethod(lambda cls, *area: fake.Capture(*area)))
    monkeypatch.setattr(ScreenSnapshotModule, "_needleCache", {})
    yield fake


def Needle(tmp_path, rows: list[list[int]], name: str = "needle.png") -> str:
    image = QImage(len(rows[0]), len(rows), QImage.Format.Format_RGB32)
    for y, row in enumerate(rows):
        for x, color in enumerate(row):
            image.setPixel(x, y, 0xFF000000 | color)
    path = str(tmp_path / name)
    assert image.save(path, "PNG")
    return path


def PaintBlock(screen: FakeScreen, x: int, y: int, rows: list[list[int]]) -> None:
    for dy, row in enumerate(rows):
        for dx, color in enumerate(row):
            screen.paint(x + dx, y + dy, color)


PATTERN = [[RED, GREEN], [GREEN, RED]]


def test_FirstMatchRowByRow(screen, tmp_path):
    PaintBlock(screen, 40, 5, PATTERN)
    PaintBlock(screen, 3, 30, PATTERN)
    PaintBlock(screen, 10, 5, PATTERN)
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, Needle(tmp_path, PATTERN)) == (10, 5)


def test_MissingImageReturnsNone(screen, tmp_path):
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, Needle(tmp_path, PATTERN)) is None


def test_TheWholeImageHasToFitInTheArea(screen, tmp_path):
    PaintBlock(screen, 20, 10, PATTERN)
    path = Needle(tmp_path, PATTERN)
    assert ScreenSnapshot.ImageSearch(0, 0, 20, 11, path) is None
    assert ScreenSnapshot.ImageSearch(20, 10, 21, 11, path) == (20, 10)


def test_VariationIsPerChannel(screen, tmp_path):
    screen.pixels[:, :, :3] = 0x80
    PaintBlock(screen, 5, 5, [[0x1E1E1E]])
    path = Needle(tmp_path, [[0x000000]])
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, path, 29) is None
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, path, 30) == (5, 5)


def test_TransColorMatchesAnything(screen, tmp_path):
    PaintBlock(screen, 12, 8, [[RED, 0x123456, RED]])
    path = Needle(tmp_path, [[RED, BLACK, RED]])
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, path) is None
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, path, 0, BLACK) == (12, 8)


def test_ALongImageOverAUniformScreen(screen, tmp_path):
    screen.pixels[:, :, :3] = 7
    PaintBlock(screen, 30, 40, [[RED] * 20])
    path = Needle(tmp_path, [[RED] * 20])
    assert ScreenSnapshot.ImageSearch(0, 0, WIDTH - 1, HEIGHT - 1, path) == (30, 40)
