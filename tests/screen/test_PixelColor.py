import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

import numpy as np  # noqa: E402

from automaton_commons.screen.capture.LibScreen import AspectRatio, Position  # noqa: E402
from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot  # noqa: E402
from automaton_commons.types.PixelColor import PixelColor  # noqa: E402
from automaton_commons.types.PixelColorArea import PixelColorArea  # noqa: E402
from yorha import ClearStop, MacroStopped, MarkMacroThread, RequestStop, TickCount  # noqa: E402
from yorha.vision.Capture import Frame  # noqa: E402

RED = 0xFF0000
WIDTH = 64
HEIGHT = 48
# a stop must end a 20 s wait well before its timeout
STOP_REACHED_S = 1.0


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
        self.lock = threading.Lock()
        self.live = True

    def paint(self, x: int, y: int, color: int) -> None:
        with self.lock:
            self.pixels[y, x, :3] = [color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF]

    def Capture(self, x1, y1, x2, y2) -> Frame | None:
        with self.lock:
            if not self.live:
                return None
            return AreaOf(self.pixels, x1, y1, x2, y2)


@pytest.fixture
def screen(host, monkeypatch):
    fake = FakeScreen()
    monkeypatch.setattr(ScreenSnapshot, "_Capture", classmethod(lambda cls, *area: fake.Capture(*area)))
    ScreenSnapshot.Drop()
    yield fake
    fake.live = False
    ScreenSnapshot.Drop()


def Pixel(x: int, y: int) -> PixelColor:
    return PixelColor(RED, x, y, Position.F, AspectRatio.W, 0, "test.PIXEL")


def test_WaitFindsAColorOnScreen(screen):
    screen.paint(10, 10, RED)
    assert Pixel(10, 10).Wait(200) is True


def test_WaitTimesOutWhenTheColorNeverShows(screen):
    start = TickCount()
    assert Pixel(10, 10).Wait(100) is False
    assert (TickCount() - start) >= 100


def test_WaitSeesTheScreenChange(screen):
    timer = threading.Timer(0.1, screen.paint, args=(20, 20, RED))
    timer.start()
    assert Pixel(20, 20).Wait(2000) is True
    timer.join()


def test_VariationAllowsCloseShades(screen):
    screen.paint(5, 5, 0xF00505)
    assert Pixel(5, 5).Wait(50, 0) is False
    assert Pixel(5, 5).Wait(50, 15) is True


def test_PinnedSnapshotAnswersWithoutWaiting(screen):
    screen.paint(30, 30, RED)
    assert ScreenSnapshot.Take()
    try:
        assert Pixel(30, 30).Wait(0) is True
        assert Pixel(40, 40).Wait(5000) is False
    finally:
        ScreenSnapshot.Drop()


def test_PinnedSnapshotCapturesOnlyWhenRead(screen, monkeypatch):
    captures = []
    capture = screen.Capture
    monkeypatch.setattr(ScreenSnapshot, "_Capture", classmethod(lambda cls, *area: captures.append(area) or capture(*area)))
    ScreenSnapshot.Take()
    ScreenSnapshot.Drop()
    assert captures == []

    ScreenSnapshot.Take()
    try:
        screen.paint(30, 30, RED)
        assert Pixel(30, 30).Wait(0) is True
        screen.paint(30, 30, 0)
        assert Pixel(30, 30).Wait(0) is True
    finally:
        ScreenSnapshot.Drop()
    assert len(captures) == 1


def test_AreaWaitReturnsTheFirstMatch(screen):
    screen.paint(33, 22, RED)
    area = PixelColorArea(RED, 30, 20, 40, 30, Position.F, AspectRatio.W, 0, "test.AREA")
    assert area.Wait(200) == [33, 22]
    assert PixelColorArea(RED, 0, 0, 5, 5, Position.F, AspectRatio.W, 0, "test.EMPTY").Wait(50) is False


@pytest.mark.parametrize("wait", [
    lambda: Pixel(10, 10).Wait(20000),
    lambda: PixelColorArea(RED, 0, 0, 5, 5, Position.F, AspectRatio.W, 0, "test.EMPTY").Wait(20000),
])
def test_StopEndsALongWaitOnTheMacroThread(screen, wait):
    outcome = []

    def Macro():
        MarkMacroThread()
        try:
            wait()
            outcome.append("timed out")
        except MacroStopped:
            outcome.append("stopped")

    macro = threading.Thread(target=Macro)
    macro.start()
    try:
        threading.Event().wait(0.1)
        RequestStop()
        macro.join(STOP_REACHED_S)
        assert outcome == ["stopped"]
    finally:
        ClearStop()