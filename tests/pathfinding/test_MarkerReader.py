import numpy as np
import pytest

from automaton_commons.pathfinding.vision import MarkerReader as Module
from automaton_commons.pathfinding.vision.MarkerReader import MarkerReader

cv2 = pytest.importorskip("cv2")

ICON, BUTTON = (650, 580), (2370, 1100)


@pytest.fixture
def reader(tmp_path):
    glyphs = {}
    for name in "0123456789m":
        glyph = np.zeros((26, 18), np.uint8)
        cv2.putText(glyph, name, (0, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.75, 255, 2)
        glyphs[name] = glyph
    path = tmp_path / "glyphs.npz"
    np.savez(path, **glyphs)
    return MarkerReader(path, (100, 140, 2450, 1300))


def _Disc(picture, place, radius, brightness):
    cv2.circle(picture, place, radius + 8, (0, 0, 0), -1)
    cv2.circle(picture, place, radius, (brightness,) * 3, -1)


def _LabelAt(monkeypatch, place, distance):
    def Read(self, picture, x, y):
        return distance if (max(abs(x - place[0]), abs(y - place[1])) <= 4) else 0

    monkeypatch.setattr(MarkerReader, "_ReadLabel", Read)


@pytest.fixture
def picture():
    return np.full((1440, 2560, 3), 90, np.uint8)


def test_AButtonThatLooksLikeTheIconDoesNotHideIt(monkeypatch, reader, picture):
    _Disc(picture, ICON, 14, 180)
    _Disc(picture, BUTTON, 14, Module.DISC)
    _LabelAt(monkeypatch, ICON, 28.6)
    marker = reader.Read(picture)
    assert marker.distance == 28.6
    assert max(abs(marker.x - ICON[0]), abs(marker.y - ICON[1])) <= 4


def test_AButtonAloneIsNotATarget(monkeypatch, reader, picture):
    _Disc(picture, BUTTON, 14, Module.DISC)
    _LabelAt(monkeypatch, ICON, 28.6)
    assert reader.Read(picture) is None


def test_OneIconIsOnePlace(reader, picture):
    _Disc(picture, ICON, 12, Module.DISC)
    assert len(reader._FindIcons(picture, None)) == 1
