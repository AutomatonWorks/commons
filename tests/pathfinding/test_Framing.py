"""The walk's picture on every screen height: the same size as on the 1440 lines screen it was measured on."""

import numpy as np
import pytest

from automaton_commons.pathfinding.vision import Framing as Module
from automaton_commons.pathfinding.vision.Framing import LINES, Framing


@pytest.mark.parametrize("width", [2560, 3440])
def test_AScreenOfTheMeasuredHeightIsLeftAsItIs(width):
    picture = np.arange(LINES * width, dtype=np.int32).reshape(LINES, width)
    assert np.array_equal(Framing.Of(LINES).Cut(picture), picture)


def test_A1600LinesScreenKeepsItsSizeAndLosesTheBands():
    picture = np.arange(1600 * 2560, dtype=np.int32).reshape(1600, 2560)
    assert np.array_equal(Framing.Of(1600).Cut(picture), picture[80:1520])


@pytest.mark.parametrize(("width", "height"), [(1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600), (3840, 2160)])
def test_EveryScreenOfTheSameWidthRatioGivesTheSamePicture(monkeypatch, width, height):
    class Resizer:
        INTER_LINEAR = 1

        @staticmethod
        def resize(kept, size, interpolation):
            return np.zeros((size[1], size[0]))

    monkeypatch.setattr(Module, "cv2", Resizer)
    framing = Framing.Of(height)
    assert framing.Cut(np.zeros((height, width))).shape == (LINES, 2560)
    assert framing.Aspect(width, height) == pytest.approx(16 / 9)


@pytest.mark.parametrize(("height", "middle"), [(1080, (960, 540)), (1200, (960, 600)), (1440, (1280, 720)),
                                                (1600, (1280, 800)), (2160, (1920, 1080))])
def test_TheMiddleOfTheScreenIsTheMiddleOfThePicture(height, middle):
    assert Framing.Of(height).Point(*middle) == (1280, 720)
