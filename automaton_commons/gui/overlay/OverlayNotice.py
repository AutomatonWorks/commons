"""OverlayNotice: multi-line card at the center of the game window, click-through and capture-excluded
like the status strip, and shown under the same rules (StatusOverlay drives update and hide).

  show(text)    shows the card for up to 15 s counted from its first visible frame; "" is a no-op
  dismiss()     drops the card early; also done by an ERROR/FATAL log, Attention and the end of the outermost macro

Lines starting with ARROW are right aligned, the rest centered.

show() and dismiss() may come from any thread (the macro thread calls both); the text changes under a lock.
update() and hide() run on the Qt thread with StatusOverlay's tick; a hide asked from another thread is posted
there through a queued signal, so the macro thread never touches the window.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, Signal

from automaton_commons.gui.overlay.OverlayWindow import OverlayCanvas, OverlayWindow
from yorha import TickCount


class _Invoker(QObject):
    """Runs callables on the thread it lives on (the Qt thread)."""

    call = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(self._Run, Qt.ConnectionType.QueuedConnection)

    @staticmethod
    def _Run(fn: Callable[[], None]) -> None:
        fn()


class OverlayNotice:
    ARROW = chr(0x2192)
    TTL_MS = 15000
    FONT = 16
    LINE_HEIGHT = 34
    PAD_X = 50
    PAD_Y = 30
    MIN_WIDTH = 560
    MAX_WIDTH = 1400

    window: OverlayCanvas | None = None
    _text = ""
    _key = ""
    _visible = False
    _firstShown = 0
    _width = 0
    _height = 0
    _x = 0
    _y = 0
    _lock = threading.RLock()
    _invoker: _Invoker | None = None

    @classmethod
    def Show(cls, text: str) -> None:
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip(" \t\n")
        if text == "":
            return
        with cls._lock:
            cls._text = text
            cls._firstShown = 0

    @classmethod
    def Dismiss(cls) -> None:
        with cls._lock:
            cls._text = ""
        cls.Hide()

    @classmethod
    def Hide(cls) -> None:
        if not cls._OnQtThread():
            cls._Post(cls.Hide)
            return
        if cls._visible:
            cls.window.hide()
            cls._visible = False

    @classmethod
    def Update(cls, clientX: int, clientY: int, clientW: int, clientH: int, scale: float) -> None:
        with cls._lock:
            text = cls._text
            firstShown = cls._firstShown
        if text == "":
            cls.Hide()
            return
        if firstShown and ((TickCount() - firstShown) >= cls.TTL_MS):
            cls.Dismiss()
            return
        key = f"{text}|{scale}"
        if key != cls._key:
            cls._Build(text, scale)
            cls._key = key
        x = clientX + ((clientW - cls._width) // 2)
        y = clientY + ((clientH - cls._height) // 2)
        if (not cls._visible) or (x != cls._x) or (y != cls._y):
            OverlayWindow.Show(cls.window, x, y, cls._width, cls._height)
            OverlayWindow.Round(cls.window, cls._width, cls._height, scale)
            cls._visible = True
            cls._x = x
            cls._y = y
            with cls._lock:
                if not cls._firstShown:
                    cls._firstShown = TickCount()

    @classmethod
    def _Build(cls, text: str, scale: float) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        cls.Hide()
        if cls.window is not None:
            cls.window.close()
            cls.window.deleteLater()

        def Px(value: float) -> int:
            return round(value * scale)

        padX = Px(cls.PAD_X)
        padY = Px(cls.PAD_Y)
        lineHeight = Px(cls.LINE_HEIGHT)

        g = OverlayWindow.New()
        g.SetFont(max(8, Px(cls.FONT)), False, StatusOverlay.COLOR_TEXT, "Segoe UI")
        controls = []
        textWidth = 0
        lineY = padY
        for line in text.split("\n"):
            if line == "":
                lineY += lineHeight // 2
                continue
            align = "Right" if line.startswith(cls.ARROW) else "Center"
            control = g.AddText(padX, lineY, 1, lineHeight, align, True)
            control.value = line
            controls.append(control)
            textWidth = max(textWidth, OverlayWindow.TextWidth(control, line))
            lineY += lineHeight

        width = min(Px(cls.MAX_WIDTH), max(Px(cls.MIN_WIDTH), textWidth + (2 * padX)))
        for control in controls:
            control.Move(padX, None, width - (2 * padX))
        cls._width = width
        cls._height = lineY + padY
        g.AddText(0, 0, max(2, Px(4)), cls._height, background=StatusOverlay.COLOR_RUNNING)
        cls.window = g

    @staticmethod
    def _OnQtThread() -> bool:
        app = QCoreApplication.instance()
        return (app is not None) and (QThread.currentThread() is app.thread())

    @classmethod
    def _Post(cls, fn: Callable[[], None]) -> None:
        app = QCoreApplication.instance()
        if app is None:
            return
        with cls._lock:
            if cls._invoker is None:
                invoker = _Invoker()
                invoker.moveToThread(app.thread())
                cls._invoker = invoker
        cls._invoker.call.emit(fn)
