import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from automaton_commons.gui.keyhints.KeyCapPainter import KeyCapPainter
from automaton_commons.gui.keyhints.KeyCapStyle import KeyCapStyle
from automaton_commons.gui.keyhints.KeyHints import KeyHints, _HintWindow
from automaton_commons.gui.overlay.OverlayWindow import OverlayWindow
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel


class At:
    def __init__(self, x: int, y: int) -> None:
        self.coords = [x, y]

    def GetCoords(self) -> list[int]:
        return self.coords


def WasdHint(**extra) -> dict:
    rows = [[{"key": "w", "label": "W", "arrow": "up"}],
            [{"key": "a", "label": "A"}, {"key": "s", "label": "S"}, {"key": "d", "label": "D"}]]
    return {"rows": rows, "at": At(500, 400), "style": KeyCapStyle(), **extra}


def VisibleHintWindows() -> list:
    return [widget for widget in QApplication.topLevelWidgets()
            if (type(widget).__name__ == "_HintWindow") and widget.isVisible()]


@pytest.mark.parametrize(("scale", "cap", "gap"), [(1.0, 36, 4), (1440 / 1080, 48, 5)], ids=["native", "scaled-to-the-game-height"])
def test_MeasureLaysRowsOutWithGapsAndScalesWithTheGameHeight(scale, cap, gap):
    assert KeyCapPainter.Measure(WasdHint(), scale) == [(3 * cap) + (2 * gap), (2 * cap) + gap]


def test_EndArrowsAddABandAboveAndBelow():
    assert KeyCapPainter.Measure(WasdHint(endArrows=True), 1.0)[1] == (2 * 36) + 4 + (2 * (10 + 4))


def test_PaintDrawsTranslucentCapsOnATransparentImage(qapp):
    image = KeyCapPainter.paint(WasdHint(), 1.0)
    assert (image.width(), image.height()) == (116, 76)
    assert image.pixelColor(0, 0).alpha() == 0
    # the W cap sits centered above the A S D row, so its left neighbour stays empty
    assert image.pixelColor(10, 18).alpha() == 0
    body = image.pixelColor(40 + 3, 40 + 3)
    assert body.alpha() == KeyCapStyle().fill >> 24


def test_PressedKeyIsDrawnInThePressedFill(qapp):
    style = KeyCapStyle()
    normal = KeyCapPainter.paint(WasdHint(), 1.0)
    pressed = KeyCapPainter.paint(WasdHint(), 1.0, "s")
    caps = (40 + 3, 40 + 3)
    capA = (3, 40 + 3)
    assert pressed.pixelColor(*caps) == QColor.fromRgba(style.pressedFill)
    assert pressed.pixelColor(*capA) == normal.pixelColor(*capA)


def test_StyleRejectsAnUnknownProperty():
    with pytest.raises(ValueError):
        KeyCapStyle({"colour": 0})


def test_AsPressedKeepsColorsSetToZero():
    style = KeyCapStyle({"pressedText": 0, "text": 0xFF112233})
    pressed = style.AsPressed()
    assert pressed.text == 0xFF112233
    assert pressed.fill == style.pressedFill
    assert style.fill != style.pressedFill


def test_ShowBuildsOneWindowPerHintAndHideRemovesThem(host, qapp):
    hints = [WasdHint(), WasdHint()]
    KeyHints.Show(hints)
    qapp.processEvents()
    windows = VisibleHintWindows()
    assert len(windows) == 2
    KeyHints.Show(hints)
    qapp.processEvents()
    assert VisibleHintWindows() == windows
    KeyHints.Hide()
    qapp.processEvents()
    assert VisibleHintWindows() == []


def test_AnExpectedRefusalIsNoWarningAndLeavesARealOneAudible(host, qapp, monkeypatch):
    logged = []
    monkeypatch.setattr(Logger, "Log", staticmethod(lambda message, level=LogLevel.DEBUG: logged.append(level)))
    monkeypatch.setattr(OverlayWindow, "_refusalsLogged", set())
    OverlayWindow._LogRefusal(_HintWindow(False), 8)
    OverlayWindow._LogRefusal(_HintWindow(True), 8)
    OverlayWindow._LogRefusal(_HintWindow(True), 8)
    assert logged == [LogLevel.DEBUG, LogLevel.WARN]


@pytest.mark.parametrize("refused", [False, True], ids=["exclusion-accepted", "exclusion-refused"])
def test_HintsTurnSolidOnlyWhenWindowsRefusesToHideThem(host, qapp, monkeypatch, refused):
    def FakeAffinity(window, affinity):
        window.excludeFailed = refused and (affinity == OverlayWindow.WDA_EXCLUDEFROMCAPTURE)

    monkeypatch.setattr(OverlayWindow, "SetDisplayAffinity", staticmethod(FakeAffinity))
    monkeypatch.setattr(KeyHints, "_solid", False)
    KeyHints.Show([WasdHint()])
    qapp.processEvents()
    [window] = VisibleHintWindows()
    assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) == (not refused)
    assert window.mask().isEmpty() == (not refused)
    KeyHints.Hide()
    qapp.processEvents()
