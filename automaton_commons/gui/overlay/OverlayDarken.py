"""OverlayDarken: opaque black window over the whole monitor the game is on (DarkenScreenHK). It shows only
the strip texts it is handed (state, macro, step, message, mute, the key that turns it off), each where
and how the status strip draws it.
Click-through and always capture-excluded, so input, pixel reads and OCR still reach the game.

  RegisterHotkey()                                    binds DarkenScreenHK (key from OverlayLegend's table) to toggle plus a strip refresh
  toggle()                                             darkens / undarkens
  active()                                             true while darkened
  update(clientX, clientY, clientW, clientH, stripX, stripY, mirrors)
                                                       covers the game's monitor; each mirror {control, text, color, align, vcenter}
                                                       copies the font and position of a strip control at stripX, stripY
  hide()                                               fades the window out, the toggle stays as it is

Showing and hiding fade over FADE_MS on their own timer, so a running macro never waits on them.
toggle() and active() may run on any thread; the rest runs on the Qt thread, called from StatusOverlay's refresh.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QTimer

from automaton_commons.gui.overlay.OverlayLegend import OverlayLegend
from automaton_commons.gui.overlay.OverlayWindow import OverlayCanvas, OverlayText, OverlayWindow
from automaton_commons.utils.config.IniValidator import IniValidator
from yorha import MonitorGet, MonitorGetCount, MonitorGetPrimary


class OverlayDarken:
    COLOR_BG = "000000"
    OPAQUE = 255
    FADE_MS = 180
    FADE_STEP_MS = 15

    window: OverlayCanvas | None = None
    _alpha = 0
    _fadeTarget = 0
    _fadeTick: QTimer | None = None
    _active = False
    _bounds = ""
    _shown = False
    _labels: list[OverlayText] = []
    _colors: list[str] = []

    @classmethod
    def RegisterHotkey(cls) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        hint = OverlayLegend.Hotkey("darken")

        def ToggleAndRefresh(*_args) -> None:
            OverlayDarken.Toggle()
            StatusOverlay.Refresh()

        IniValidator.MakeHotkey([
            {"name": hint["name"], "default": hint["default"], "opt": "P10 T1", "func": ToggleAndRefresh}
        ])

    @classmethod
    def Toggle(cls) -> None:
        cls._active = not cls._active

    @classmethod
    def Active(cls) -> bool:
        return cls._active

    @classmethod
    def Update(cls, clientX: int, clientY: int, clientW: int, clientH: int, stripX: int, stripY: int,
               mirrors: list[dict]) -> None:
        left, top, width, height = cls._MonitorAt(clientX + (clientW // 2), clientY + (clientH // 2))
        bounds = f"{left},{top},{width},{height}"
        if bounds != cls._bounds:
            cls._Build()
            cls._bounds = bounds
        dirty = False
        for index, mirror in enumerate(mirrors):
            if cls._Mirror(index, mirror, stripX - left, stripY - top):
                dirty = True
        if not cls._shown:
            cls._SetAlpha(0)
            OverlayWindow.Show(cls.window, left, top, width, height)
            cls._shown = True
        elif dirty:
            cls.window.update()
        if cls._fadeTarget != cls.OPAQUE:
            cls._FadeTo(cls.OPAQUE)

    @classmethod
    def Hide(cls) -> None:
        if cls._shown and (cls._fadeTarget != 0):
            cls._FadeTo(0)

    @classmethod
    def _FadeTo(cls, target: int) -> None:
        cls._fadeTarget = target
        if not cls._fadeTick:
            cls._fadeTick = QTimer()
            cls._fadeTick.timeout.connect(cls._FadeStep)
        cls._fadeTick.start(cls.FADE_STEP_MS)

    @classmethod
    def _FadeStep(cls) -> None:
        step = math.ceil((cls.OPAQUE * cls.FADE_STEP_MS) / cls.FADE_MS)
        if cls._fadeTarget > cls._alpha:
            alpha = min(cls._fadeTarget, cls._alpha + step)
        else:
            alpha = max(cls._fadeTarget, cls._alpha - step)
        cls._SetAlpha(alpha)
        if alpha != cls._fadeTarget:
            return
        cls._fadeTick.stop()
        if alpha == 0:
            cls.window.hide()
            cls._shown = False

    @classmethod
    def _SetAlpha(cls, alpha: int) -> None:
        cls._alpha = alpha
        cls.window.setWindowOpacity(alpha / 255)

    @classmethod
    def _Build(cls) -> None:
        if cls._fadeTick:
            cls._fadeTick.stop()
        if cls.window:
            cls.window.hide()
            cls.window.deleteLater()
        cls._shown = False
        cls._fadeTarget = 0
        g = OverlayWindow.New()
        g.backColor = cls.COLOR_BG
        # Always excluded, whatever CaptureOverlay says: captured, the bot would read black.
        OverlayWindow.SetDisplayAffinity(g, OverlayWindow.WDA_EXCLUDEFROMCAPTURE)
        cls.window = g
        cls._labels = []
        cls._colors = []

    @classmethod
    def _Mirror(cls, index: int, mirror: dict, offsetX: int, offsetY: int) -> bool:
        if index >= len(cls._labels):
            cls._labels.append(cls.window.AddText(0, 0, 0, 0, mirror["align"], mirror["vcenter"]))
            cls._colors.append("")
        label = cls._labels[index]
        changed = False
        if cls._colors[index] != mirror["color"]:
            cls._colors[index] = mirror["color"]
            label.SetColor(mirror["color"])
            changed = True
        control = mirror["control"]
        if label.font != control.font:
            label.font = control.font
        x, y, w, h = control.GetPos()
        w = max(w, OverlayWindow.TextWidth(label, mirror["text"]) + 1)
        currentX, currentY, currentW, currentH = label.GetPos()
        if (currentX != (offsetX + x)) or (currentY != (offsetY + y)) or (currentW != w) or (currentH != h):
            label.Move(offsetX + x, offsetY + y, w, h)
            changed = True
        if label.value != mirror["text"]:
            label.value = mirror["text"]
            changed = True
        return changed

    @staticmethod
    def _MonitorAt(x: int, y: int) -> tuple[int, int, int, int]:
        monitor = MonitorGetPrimary()
        for index in range(1, MonitorGetCount() + 1):
            monLeft, monTop, monRight, monBottom = MonitorGet(index)
            if (x >= monLeft) and (x < monRight) and (y >= monTop) and (y < monBottom):
                monitor = index
                break
        left, top, right, bottom = MonitorGet(monitor)
        return left, top, (right - left), (bottom - top)
