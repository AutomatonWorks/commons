"""The paused queue owns no macro. Only its hold button accepts mouse input."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetrics

from automaton_commons.gui.overlay.OverlayLegend import OverlayLegend
from automaton_commons.gui.overlay.OverlayWindow import OverlayCanvas, OverlayWindow
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import TickCount, WinActive


@dataclass(frozen=True, eq=False)
class _Prompt:
    current: str
    resume: Callable[[], None] | None
    message: str


class _HoldButton(OverlayCanvas):
    HOLD_MS = 1500

    def __init__(self, prompt: _Prompt, key: str, scale: float, limit: int, cardColor: str):
        super().__init__(cardColor)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prompt = prompt
        self.frames = QTimer(self, interval=16, timeout=self._Advance)
        self.started = 0
        self.h = round(56 * scale)
        pad = round(12 * scale)
        self.SetFont(max(8, round(11 * scale)), True, "FFFFFF")
        label = Locale.Get("overlay.queue.hold")
        title = self.AddText(pad, round(5 * scale), 0, round(25 * scale), "Center", True)
        self.SetFont(max(8, round(10 * scale)), False, "D0DFEB")
        binding = self.AddText(pad, round(30 * scale), 0, round(20 * scale), "Center", True)
        textWidth = max(OverlayWindow.TextWidth(title, label), OverlayWindow.TextWidth(binding, key))
        self.w = min(limit, textWidth + (2 * pad))
        for line, text in ((title, label), (binding, key)):
            line.w = self.w - (2 * pad)
            line.value = QFontMetrics(line.font).elidedText(text, Qt.TextElideMode.ElideRight, line.w)
        if not key:
            title.Move(None, 0, None, self.h)
        # Paint both curves together. The native window mask rounds to logical pixels and clips a thin border.
        edge = max(1, round(1.5 * scale))
        radius = round(4 * scale)
        border = self.AddText(0, 0, self.w, self.h, background="5ee6c0", radius=radius + edge)
        face = self.AddText(edge, edge, self.w - (2 * edge), self.h - (2 * edge), background="30364A", radius=radius)
        self.fill = self.AddText(edge, edge, 0, face.h, background="137663", radius=radius)
        self.texts = [border, face, self.fill, title, binding]
        OverlayWindow.ApplyCaptureAffinity(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.started = TickCount()
            self.frames.start()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.frames.isActive() and self.rect().contains(event.position().toPoint()):
                self._Advance()
            self._Cancel()

    def mouseMoveEvent(self, event) -> None:
        if not self.rect().contains(event.position().toPoint()):
            self._Cancel()

    def hideEvent(self, event) -> None:
        self._Cancel()

    def _Cancel(self) -> None:
        self.frames.stop()
        self.fill.w = 0
        self.update()

    def _Advance(self) -> None:
        elapsed = TickCount() - self.started
        if elapsed >= self.HOLD_MS:
            self._Cancel()
            QueuePause.Resume(self.prompt)
            return
        self.fill.w = round((self.w - (2 * self.fill.x)) * elapsed / self.HOLD_MS)
        self.update()


class QueuePause:
    _lock = threading.Lock()
    _prompt: _Prompt | None = None
    _key = ""
    _shown: tuple | None = None
    _card: OverlayCanvas | None = None
    _button: _HoldButton | None = None

    @classmethod
    def RegisterHotkey(cls) -> None:
        name = "ResumeQueueHK"
        IniValidator.registeredKeys.pop(name, None)
        IniValidator.MakeHotkey([
            {"name": name, "default": "^+Enter", "opt": "P10 T1", "func": lambda *_: cls.Resume()},
        ])
        cls._key = OverlayLegend.FormatKey(IniValidator.registeredKeys.get(name, ""))

    @classmethod
    def Show(cls, current: str, resume: Callable[[], None] | None, message: str = "") -> None:
        with cls._lock:
            cls._prompt = _Prompt(current, resume, message)

    @classmethod
    def Dismiss(cls) -> None:
        with cls._lock:
            cls._prompt = None

    @classmethod
    def Resume(cls, source: _Prompt | None = None) -> None:
        with cls._lock:
            prompt = cls._prompt
            if (prompt is None) or (prompt.resume is None) or ((source is not None) and (source is not prompt)):
                return
            if MacroStack.Active() or (not WinActive(f"ahk_pid {FileHelper.GetGamePID()}")):
                return
            cls._prompt = replace(prompt, resume=None, message=Locale.Get("overlay.queue.checking"))
        prompt.resume()

    @classmethod
    def Hide(cls) -> None:
        if cls._card is not None:
            cls._card.hide()
            cls._card.deleteLater()
            cls._card = None
        if cls._button is not None:
            cls._button.hide()
            cls._button.deleteLater()
            cls._button = None
        cls._shown = None

    @classmethod
    def Update(cls, x: int, y: int, width: int, height: int, scale: float) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        with cls._lock:
            prompt = cls._prompt
        if (prompt is None) or (not WinActive(f"ahk_pid {FileHelper.GetGamePID()}")):
            cls.Hide()
            return
        busy = (prompt.resume is not None) and MacroStack.Active()
        key = (prompt, cls._key, busy, x, y, width, height, StatusOverlay.CaptureAllowed())
        if cls._shown == key:
            return
        cls.Hide()
        cls._shown = key
        pad = round(14 * scale)
        card = cls._card = OverlayWindow.New()
        card.setWindowOpacity(0.96)
        cardH = round(80 * scale)
        card.SetFont(max(8, round(13 * scale)), True, StatusOverlay.COLOR_TEXT)
        title = card.AddText(pad + round(21 * scale), round(11 * scale), 0, round(30 * scale), vcenter=True)
        title.value = Locale.Get("overlay.queue.paused").format(account=prompt.current)
        for offset in (0, 8):
            card.AddText(pad + round(offset * scale), round(19 * scale), round(4 * scale), round(14 * scale),
                         background=StatusOverlay.COLOR_WARNING)
        card.SetFont(max(8, round(11 * scale)), False, "C1C5D6")
        detail = card.AddText(pad, round(42 * scale), 0, round(25 * scale), vcenter=True)
        detail.value = (Locale.Get("overlay.queue.busy") if busy
                        else (prompt.message or Locale.Get("overlay.queue.return")))
        buttonSpace = 0
        if (prompt.resume is not None) and (not busy):
            cls._button = _HoldButton(prompt, cls._key, scale, width // 2, card.backColor)
            buttonSpace = cls._button.w + pad
        textEnd = max(line.x + OverlayWindow.TextWidth(line, line.value) for line in (title, detail))
        textEnd = min(textEnd + 2, width - (3 * pad) - buttonSpace)
        for line in (title, detail):
            line.w = textEnd - line.x
            line.value = QFontMetrics(line.font).elidedText(line.value, Qt.TextElideMode.ElideRight, line.w)
        cardW = textEnd + buttonSpace + pad
        left = x + ((width - cardW) // 2)
        top = y + height - cardH - round(24 * scale)
        OverlayWindow.Show(card, left, top, cardW, cardH)
        OverlayWindow.Round(card, cardW, cardH, scale)
        if cls._button is not None:
            button = cls._button
            OverlayWindow.Show(button, left + textEnd + pad, top + ((cardH - button.h) // 2), button.w, button.h)
