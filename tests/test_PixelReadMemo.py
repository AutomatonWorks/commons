import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.screen.PixelReadMemo import PixelReadMemo  # noqa: E402
from automaton_commons.types.PixelDef import PixelDef  # noqa: E402


class CountingPixel:
    def __init__(self) -> None:
        self.reads = 0

    def Wait(self, timeout, variation, log) -> bool:
        self.reads += 1
        return True


@pytest.fixture
def pixel(monkeypatch):
    target = CountingPixel()
    pixelDef = PixelDef("0xFFFFFF", 0, 0, "Test.PIXEL", {1080: [1, 1, 0]})
    monkeypatch.setattr(pixelDef, "Get", lambda: target)
    return pixelDef, target


def test_InsideAScopeAPixelIsReadOnce(pixel):
    pixelDef, target = pixel
    with PixelReadMemo.Scope():
        assert pixelDef.Wait(1, 25, False)
        assert pixelDef.Wait(1, 25, False)
    assert target.reads == 1


def test_ADifferentVariationReadsAgain(pixel):
    pixelDef, target = pixel
    with PixelReadMemo.Scope():
        pixelDef.Wait(1, 25, False)
        pixelDef.Wait(1, 60, False)
    assert target.reads == 2


def test_OutsideAScopeEveryWaitReadsLive(pixel):
    pixelDef, target = pixel
    with PixelReadMemo.Scope():
        pixelDef.Wait(1, 25, False)
    pixelDef.Wait(1, 25, False)
    pixelDef.Wait(1, 25, False)
    assert target.reads == 3
