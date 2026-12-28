"""OverlayWindow: the window primitives StatusOverlay and OverlayNotice share. Click-through tool windows in
the overlay colors, rounded window shapes and text measuring.

  new()                                    borderless click-through window, capture-excluded per StatusOverlay
  ApplyCaptureAffinity(window)           hides window from screenshots, pixel reads and OCR unless StatusOverlay.capture_allowed()
  round(g, width, height, scale)           rounds every corner of g
  RoundWithPanel(g, width, barHeight, panelLeft, panelWidth, panelHeight, scale)
                                           rounds a bar with a panel hanging under it, filleted where they meet
  text_width(control, text)                width of text in the control's font, in pixels
  show(g, x, y, width, height)             Show("NoActivate x y w h"), in physical pixels

OverlayCanvas stands in for the AHK Gui and OverlayText for its Text controls: the canvas paints its texts
itself, laid out in physical pixels like the AHK Gui, scaled to Qt's logical pixels when painting.
Everything here runs on the Qt thread.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPixmap, QRegion, QTransform
from PySide6.QtWidgets import QWidget

SWP_NOACTIVATE = 0x0010
SWP_NOZORDER = 0x0004
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020


class OverlayText:
    """One Text control: a rect in physical pixels, a font, a color and its text."""

    def __init__(self, x: int, y: int, width: int, height: int, font: QFont, color: str,
                 align: str = "Left", vcenter: bool = False, background: str = "", radius: int = 0) -> None:
        self.x = x
        self.y = y
        self.w = width
        self.h = height
        self.font = QFont(font)
        self.color = color
        self.align = align
        self.vcenter = vcenter
        self.background = background
        self.radius = radius
        self.value = ""

    def GetPos(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.w, self.h

    def Move(self, x: int | None = None, y: int | None = None, width: int | None = None, height: int | None = None) -> None:
        if x is not None:
            self.x = x
        if y is not None:
            self.y = y
        if width is not None:
            self.w = width
        if height is not None:
            self.h = height

    def SetColor(self, color: str) -> None:
        self.color = color

    def flags(self) -> Qt.AlignmentFlag:
        horizontal = {"Left": Qt.AlignmentFlag.AlignLeft, "Center": Qt.AlignmentFlag.AlignHCenter,
                      "Right": Qt.AlignmentFlag.AlignRight}[self.align]
        # +0x200 (SS_CENTERIMAGE) is one line centered vertically; without it a static wraps from the top.
        if self.vcenter:
            return horizontal | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        return horizontal | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap


class OverlayCanvas(QWidget):
    """The AHK Gui: SetFont() picks the font of the next AddText(), as Gui.SetFont does."""

    def __init__(self, backColor: str) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        # No WA_TranslucentBackground: Windows 10 refuses capture exclusion on per-pixel alpha windows (error 8).
        # The see-through look is whole-window opacity and the rounded shape is a window mask.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.backColor = backColor
        self.shape: QPainterPath | None = None
        self.texts: list[OverlayText] = []
        self.images: list[tuple[int, int, QPixmap]] = []
        self._font = QFont("Segoe UI")
        self._color = "000000"

    def SetFont(self, size: int, bold: bool = False, color: str | None = None, name: str | None = None) -> None:
        if name is not None:
            self._font = QFont(name)
        # AHK sizes are points; at 96 DPI a point is 4/3 of a pixel.
        self._font.setPixelSize(round((size * 4) / 3))
        self._font.setBold(bold)
        if color is not None:
            self._color = color

    def SetShape(self, shape: QPainterPath) -> None:
        self.shape = shape
        ratio = self.devicePixelRatioF()
        logical = QTransform.fromScale(1 / ratio, 1 / ratio).map(shape)
        self.setMask(QRegion(logical.toFillPolygon().toPolygon()))
        self.update()

    def AddText(self, x: int, y: int, width: int, height: int, align: str = "Left", vcenter: bool = False,
                 background: str = "", radius: int = 0) -> OverlayText:
        control = OverlayText(x, y, width, height, self._font, self._color, align, vcenter, background, radius)
        self.texts.append(control)
        return control

    # pixmap: already at its size in physical pixels
    def AddImage(self, x: int, y: int, pixmap: QPixmap) -> None:
        self.images.append((x, y, pixmap))

    def paintEvent(self, _event) -> None:
        ratio = self.devicePixelRatioF()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(1 / ratio, 1 / ratio)
        if self.shape is not None:
            painter.setClipPath(self.shape)
        painter.fillRect(QRectF(0, 0, self.width() * ratio, self.height() * ratio), QColor("#" + self.backColor))
        for x, y, pixmap in self.images:
            painter.drawPixmap(x, y, pixmap)
        for control in self.texts:
            rect = QRectF(control.x, control.y, control.w, control.h)
            if control.background != "":
                background = QPainterPath()
                background.addRoundedRect(rect, control.radius, control.radius)
                painter.fillPath(background, QColor("#" + control.background))
            if control.value == "":
                continue
            painter.setFont(control.font)
            painter.setPen(QColor("#" + control.color))
            painter.drawText(rect, control.flags(), control.value)
        painter.end()


class OverlayWindow:
    WDA_NONE = 0
    WDA_EXCLUDEFROMCAPTURE = 0x11

    # window class names already warned about
    _refusalsLogged: set[str] = set()

    @classmethod
    def ApplyCaptureAffinity(cls, window: QWidget) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        affinity = cls.WDA_NONE if StatusOverlay.CaptureAllowed() else cls.WDA_EXCLUDEFROMCAPTURE
        cls.SetDisplayAffinity(window, affinity)

    # Call it before the window's first show: Windows 10 refuses it (error 8) on a per-pixel alpha window
    # that has already been painted, but keeps an affinity set before that.
    @classmethod
    def SetDisplayAffinity(cls, window: QWidget, affinity: int) -> None:
        if sys.platform != "win32":
            return
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        applied = bool(user32.SetWindowDisplayAffinity(int(window.winId()), affinity))
        window.excludeFailed = (affinity == cls.WDA_EXCLUDEFROMCAPTURE) and (not applied)
        if window.excludeFailed:
            cls._LogRefusal(window, ctypes.get_last_error())

    # A window with a fallback sets refusalExpected: its refusal leaves nothing visible to captures.
    @classmethod
    def _LogRefusal(cls, window: QWidget, error: int) -> None:
        from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
        name = type(window).__name__
        if getattr(window, "refusalExpected", False):
            Logger.Log(f"{name}: capture exclusion refused (error {error}), using its fallback", LogLevel.DEBUG)
            return
        if name in cls._refusalsLogged:
            return
        cls._refusalsLogged.add(name)
        Logger.Log(f"{name}: capture exclusion refused (error {error}), screenshots, pixel reads and OCR will see it",
                   LogLevel.WARN)

    # The capture eye reads this instead of trusting the request.
    @staticmethod
    def ExcludeFailed(window: QWidget | None) -> bool:
        return (window is not None) and getattr(window, "excludeFailed", False)

    @classmethod
    def New(cls) -> OverlayCanvas:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        g = OverlayCanvas(StatusOverlay.COLOR_BG)
        g.setWindowOpacity(StatusOverlay.OPACITY / 255)
        if sys.platform == "win32":
            import ctypes
            hwnd = int(g.winId())
            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT))
        cls.ApplyCaptureAffinity(g)
        return g

    @staticmethod
    def Show(g: QWidget, x: int, y: int, width: int, height: int) -> None:
        ratio = g.devicePixelRatioF()
        g.resize(round(width / ratio), round(height / ratio))
        g.show()
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.SetWindowPos(int(g.winId()), None, x, y, width, height, (SWP_NOACTIVATE | SWP_NOZORDER))
        else:
            g.move(round(x / ratio), round(y / ratio))

    # Puts g right below `above` in the topmost band, so `above` is drawn over it where they overlap.
    @staticmethod
    def PlaceBelow(g: QWidget, above: QWidget | None) -> None:
        if (above is None) or (sys.platform != "win32"):
            return
        import ctypes
        ctypes.windll.user32.SetWindowPos(int(g.winId()), int(above.winId()), 0, 0, 0, 0,
                                          (SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE))

    @staticmethod
    def Round(g: OverlayCanvas, width: int, height: int, scale: float) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        diameter = min(2 * round(StatusOverlay.CORNER_RADIUS * scale), width, height)
        region = QPainterPath()
        region.addRoundedRect(QRectF(0, 0, width, height), diameter / 2, diameter / 2)
        g.SetShape(region)

    @classmethod
    def RoundWithPanel(cls, g: OverlayCanvas, width: int, barHeight: int, panelLeft: int, panelWidth: int,
                         panelHeight: int, scale: float) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        radius = round(StatusOverlay.CORNER_RADIUS * scale)
        diameter = 2 * radius
        region = QPainterPath()
        region.addRoundedRect(QRectF(0, 0, width, barHeight), radius, radius)
        if panelHeight > 0:
            right = panelLeft + panelWidth
            panel = QPainterPath()
            panel.addRoundedRect(QRectF(panelLeft, barHeight - diameter, panelWidth, panelHeight + diameter), radius, radius)
            region = region.united(panel)
            region = region.united(cls._Fillet(panelLeft - radius, barHeight, radius, panelLeft - diameter))
            region = region.united(cls._Fillet(right, barHeight, radius, right))
        g.SetShape(region)

    @staticmethod
    def TextWidth(control: OverlayText, text: str) -> int:
        return QFontMetrics(control.font).horizontalAdvance(text)

    @staticmethod
    def _Fillet(x: int, y: int, radius: int, circleLeft: int) -> QPainterPath:
        corner = QPainterPath()
        corner.addRect(QRectF(x, y, radius, radius))
        disk = QPainterPath()
        disk.addEllipse(QRectF(circleLeft, y, 2 * radius, 2 * radius))
        return corner.subtracted(disk)
