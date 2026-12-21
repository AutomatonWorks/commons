"""Screens past 1440: 3840x2160 has no entries of its own and is translated from the QHD ones scaled x1.5;
2560x1600 is QHD with the 16:10 nudge."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.screen.capture import LibScreen
from automaton_commons.screen.capture.LibScreen import AspectRatio, Position, Resolution, SupportedResolutions
from automaton_commons.screen.resolution import OffsetDef, ResolutionProfiles
from automaton_commons.screen.resolution.OffsetDef import OffsetDef as Offset
from automaton_commons.types import PixelDef as PixelDefModule
from automaton_commons.types.PixelDef import PixelDef

# a centred button recorded on 3440x1440: 440 px further left on 2560x1440, then x1.5 on 3840x2160
CENTRED_QHD = [2600, 1200]
CENTRED_4K = [round((2600 - 440) * 1.5), 1800]
# right-anchored: 880 px further left on 2560x1440
RIGHT_QHD = [3100, 34]
RIGHT_4K = [round((3100 - 880) * 1.5), 51]


@pytest.fixture
def client(host, monkeypatch):
    def SetClient(width, height):
        for module in (LibScreen, ResolutionProfiles, OffsetDef, PixelDefModule):
            monkeypatch.setattr(module, "GetGameClientSize", lambda: [width, height])
    return SetClient


def Def(position, qhd, offset=0) -> PixelDef:
    return PixelDef("0xFFFFFF", position, AspectRatio.U, "Test.DEF", {
        Resolution.FHD: [1, 1, offset],
        Resolution.QHD: [*qhd, offset],
    })


@pytest.mark.parametrize(("position", "qhd", "expected"), [
    (Position.C, CENTRED_QHD, CENTRED_4K),
    (Position.R, RIGHT_QHD, RIGHT_4K),
    (Position.L, [100, 700], [150, 1050]),
    (Position.F, [100, 700], [150, 1050]),
])
def test_4k_takes_the_qhd_entry_scaled_up(client, position, qhd, expected):
    client(3840, 2160)

    assert Def(position, qhd).GetCoords() == expected


def test_4k_scales_an_entry_offset_with_the_rest(client):
    client(3840, 2160)
    offset = Offset({Resolution.FHD: 0, Resolution.QHD: 20})

    assert Def(Position.C, CENTRED_QHD, offset).GetCoords() == [round((2600 - 440 - 20) * 1.5), 1800]


def test_4k_area_scales_both_corners(client):
    client(3840, 2160)
    area = PixelDef("", Position.C, AspectRatio.U, "Test.AREA", {
        Resolution.FHD: [1, 1, 2, 2, 0],
        Resolution.QHD: [1500, 600, 1700, 700, 0],
    }).Get()

    assert area.GetTopLeftCoords() == [round(1060 * 1.5), 900]
    assert area.GetBottomRightCoords() == [round(1260 * 1.5), 1050]


def test_offset_values_are_screen_pixels_on_4k(client):
    client(3840, 2160)
    step = Offset({Resolution.FHD: 66, Resolution.QHD: 88})
    pair = Offset({Resolution.FHD: [3, 4], Resolution.QHD: [10, -8]})

    assert step.Get() == 132
    assert step.Neg().Get() == -132
    assert pair.Get() == [15, -12]


def test_offset_anchor_y_on_4k(client):
    client(3840, 2160)

    assert Offset({Resolution.FHD: 300, Resolution.QHD: 400}).GetY() == 600


def test_qhd_and_ultrawide_are_unchanged(client):
    client(3440, 1440)
    assert Def(Position.C, CENTRED_QHD).GetCoords() == CENTRED_QHD
    client(2560, 1440)
    assert Def(Position.C, CENTRED_QHD).GetCoords() == [2160, 1200]


def test_1600_is_qhd_with_the_16_10_nudge(client):
    client(2560, 1600)

    assert Def(Position.C, CENTRED_QHD).GetCoords() == [2160, 1280]
    assert Def(Position.R, RIGHT_QHD).GetCoords() == [2220, 34]


@pytest.mark.parametrize(("size", "base", "y", "expected"), [
    ((1920, 1200), Resolution.FHD, 149, 149),
    ((1920, 1200), Resolution.FHD, 150, 210),
    ((2560, 1600), Resolution.QHD, 199, 199),
    ((2560, 1600), Resolution.QHD, 200, 280),
])
def test_hud_threshold_uses_recorded_height(client, size, base, y, expected):
    client(*size)
    point = PixelDef("", Position.L, AspectRatio.W, "Test.POINT", {base: [10, y, 0]})
    area = PixelDef("", Position.L, AspectRatio.W, "Test.AREA", {base: [10, y - 5, 20, y + 5, 0]}).Get()

    assert point.GetCoords() == [10, expected]
    assert area.GetTopLeftCoords() == [10, expected - 5]
    assert area.GetBottomRightCoords() == [20, expected + 5]
    assert Offset({base: y}).GetY() == expected


@pytest.mark.parametrize("size", [[2560, 1600], [3840, 2160]])
def test_bigger_screens_are_supported(size):
    assert SupportedResolutions.Contains(*size)
