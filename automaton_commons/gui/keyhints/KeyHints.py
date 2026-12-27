import sys
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtGui import QBitmap, QColor, QImage, QPainter, QRegion, QTransform
from PySide6.QtWidgets import QWidget

from automaton_commons.gui.keyhints.KeyCapPainter import KeyCapPainter
from automaton_commons.gui.overlay.OverlayWindow import GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TRANSPARENT, OverlayWindow
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.screen.capture.LibScreen import GetGameClientOrigin, GetGameClientSize
from yorha import GetKeyState


class _HintWindow(QWidget):
    """The layered Gui of one hint: per-pixel alpha, click-through, never activated.
    A solid hint paints on the overlay background and is cut to the caps' shape by a window mask."""

    def __init__(self, solid: bool) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.solid = solid
        self.refusalExpected = not solid
        if not solid:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.image: QImage | None = None
        if sys.platform == "win32":
            import ctypes
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT))

    def SetImage(self, image: QImage) -> None:
        self.image = image
        if self.solid:
            ratio = self.devicePixelRatioF()
            region = QRegion(QBitmap.fromImage(image.createAlphaMask()))
            self.setMask(QTransform.fromScale(1 / ratio, 1 / ratio).map(region))
        self.update()

    def paintEvent(self, _event) -> None:
        if self.image is None:
            return
        ratio = self.devicePixelRatioF()
        painter = QPainter(self)
        painter.scale(1 / ratio, 1 / ratio)
        if self.solid:
            painter.fillRect(0, 0, self.image.width(), self.image.height(), QColor("#" + StatusOverlay.COLOR_BG))
        else:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.drawImage(0, 0, self.image)
        painter.end()


# Excluded from capture, like StatusOverlay, so pixel and OCR reads never see it,
# unless CaptureOverlay is on (screenshots for documentation).
# A hint with `revealKey` (e.g. "Alt") only shows while that key is held, like Windows' menu access keys.
# show/hide/press may come from any thread; the windows and timers live on the Qt thread.
class KeyHints:
    BASE_HEIGHT = 1080
    RELEASE_POLL_MS = 60
    REVEAL_POLL_MS = 50

    _shown: list[dict] = []
    _signature = ""
    _pressedKey = ""
    _releaseTimer: QTimer | None = None
    _revealTimer: QTimer | None = None
    _solid = False

    @staticmethod
    def _OnQt(fn: Callable[[], None]) -> None:
        app = QCoreApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app, fn)

    # Redraws only when the hint objects, window position or size change.
    @classmethod
    def Show(cls, hints: list) -> None:
        cls._OnQt(lambda: cls._Show(hints))

    @classmethod
    def Hide(cls) -> None:
        cls._OnQt(cls._Hide)

    @classmethod
    def Press(cls, key: str) -> None:
        cls._OnQt(lambda: cls._Press(key))

    @classmethod
    def _Show(cls, hints: list) -> None:
        origin = GetGameClientOrigin()
        size = GetGameClientSize()
        signature = cls._BuildSignature(hints, origin, size)
        if signature == cls._signature:
            return
        cls._Hide()
        scale = size[1] / cls.BASE_HEIGHT
        hasRevealed = False
        for hint in hints:
            shown = cls._Build(hint, origin, scale)
            cls._shown.append(shown)
            if shown["revealKey"] != "":
                hasRevealed = True
        cls._signature = signature
        if hasRevealed:
            cls._SyncReveal()
            cls._Timer("_revealTimer", cls._SyncReveal).start(cls.REVEAL_POLL_MS)

    @classmethod
    def _Hide(cls) -> None:
        for timer in (cls._releaseTimer, cls._revealTimer):
            if timer is not None:
                timer.stop()
        cls._pressedKey = ""
        for shown in cls._shown:
            shown["gui"].close()
            shown["gui"].deleteLater()
        cls._shown = []
        cls._signature = ""

    @classmethod
    def _Press(cls, key: str) -> None:
        if cls._pressedKey != key:
            cls._Repaint(cls._pressedKey, "")
            cls._pressedKey = key
            cls._Repaint(key, key)
        cls._Timer("_releaseTimer", cls._Release).start(cls.RELEASE_POLL_MS)

    @classmethod
    def _Timer(cls, name: str, fn: Callable[[], None]) -> QTimer:
        timer = getattr(cls, name)
        if timer is None:
            timer = QTimer()
            timer.timeout.connect(fn)
            setattr(cls, name, timer)
        return timer

    @classmethod
    def _Release(cls) -> None:
        if GetKeyState(cls._pressedKey, "P"):
            return
        cls._releaseTimer.stop()
        key = cls._pressedKey
        cls._pressedKey = ""
        cls._Repaint(key, "")

    @classmethod
    def _SyncReveal(cls) -> None:
        for shown in cls._shown:
            if shown["revealKey"] == "":
                continue
            held = GetKeyState(shown["revealKey"], "P")
            if held == shown["visible"]:
                continue
            if held:
                OverlayWindow.Show(shown["gui"], shown["x"], shown["y"], shown["w"], shown["h"])
                OverlayWindow.PlaceBelow(shown["gui"], StatusOverlay.ShownWindow())
            else:
                shown["gui"].hide()
            shown["visible"] = held

    @classmethod
    def _Repaint(cls, key: str, pressedKey: str) -> None:
        if key == "":
            return
        for shown in cls._shown:
            if cls._HasKey(shown["hint"], key):
                shown["gui"].SetImage(KeyCapPainter.paint(shown["hint"], shown["scale"], pressedKey))

    @staticmethod
    def _HasKey(hint: dict, key: str) -> bool:
        for row in hint["rows"]:
            for keyCap in row:
                if keyCap["key"] == key:
                    return True
        return False

    @staticmethod
    def _BuildSignature(hints: list, origin: list, size: list) -> str:
        signature = f"{origin[0]},{origin[1]},{size[0]},{size[1]},{int(StatusOverlay.CaptureAllowed())}"
        for hint in hints:
            signature += f"|{id(hint)}"
        return signature

    @classmethod
    def _Build(cls, hint: dict, origin: list, scale: float) -> dict:
        size = KeyCapPainter.Measure(hint, scale)
        center = hint["at"].GetCoords()
        x = origin[0] + center[0] - (size[0] // 2)
        y = origin[1] + center[1] - (size[1] // 2)

        revealKey = hint.get("revealKey", "")
        visible = (revealKey == "")
        g = cls._NewWindow()
        g.SetImage(KeyCapPainter.paint(hint, scale))
        if visible:
            OverlayWindow.Show(g, x, y, size[0], size[1])
            OverlayWindow.PlaceBelow(g, StatusOverlay.ShownWindow())
        return {"gui": g, "hint": hint, "scale": scale, "x": x, "y": y, "w": size[0], "h": size[1],
                "revealKey": revealKey, "visible": visible}

    # Windows 10 refuses capture exclusion on per-pixel alpha windows, so the first refusal
    # switches every hint to solid for the rest of the run.
    @classmethod
    def _NewWindow(cls) -> _HintWindow:
        g = _HintWindow(cls._solid)
        OverlayWindow.ApplyCaptureAffinity(g)
        if cls._solid or (not OverlayWindow.ExcludeFailed(g)):
            return g
        cls._solid = True
        g.deleteLater()
        g = _HintWindow(True)
        OverlayWindow.ApplyCaptureAffinity(g)
        return g
