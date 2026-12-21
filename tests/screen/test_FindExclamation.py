import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons import LibCommon
from automaton_commons.screen.capture import LibScreen
from automaton_commons.screen.capture.LibScreen import AspectRatio, Position
from automaton_commons.screen.resolution import ResolutionProfiles
from automaton_commons.types.PixelColorArea import PixelColorArea

APOTHEM = 24
# A tab recorded on ultrawide 1440p, centred: 440 px to the left on a 16:9 screen of the same height
TAB = (2140, 185, 2370, 285)
QHD_CENTER_SHIFT = 440


@pytest.fixture
def scanned(host, monkeypatch):
    """The corners FindExclamation scans, for a game client of the size the test sets."""
    corners = []

    def Wait(area, *_args, **_kwargs):
        corners.append((area.GetTopLeftCoords(), area.GetBottomRightCoords()))
        return False

    monkeypatch.setattr(PixelColorArea, "Wait", Wait)

    def SetClient(width, height):
        monkeypatch.setattr(LibScreen, "GetGameClientSize", lambda: [width, height])
        monkeypatch.setattr(ResolutionProfiles, "GetGameClientSize", lambda: [width, height])
    return corners, SetClient


def Tab() -> PixelColorArea:
    return PixelColorArea("0xDFB917", *TAB, Position.C, AspectRatio.U, 0, "Test.TAB")


@pytest.mark.parametrize(("width", "shift"), [(3440, 0), (2560, QHD_CENTER_SHIFT)])
def test_scans_around_the_tab_where_it_is_on_screen(scanned, width, shift):
    corners, SetClient = scanned
    SetClient(width, 1440)

    LibCommon.FindExclamation(Tab(), 0, APOTHEM)

    x1, y1, x2, y2 = TAB
    assert corners == [([x1 - shift - APOTHEM, y1 - APOTHEM], [x2 - shift + APOTHEM, y2 + APOTHEM])]
