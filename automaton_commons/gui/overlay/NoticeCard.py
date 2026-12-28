"""NoticeCard: the card OverlayNotice shows before a preset run, with the stage's picture, its x2/x3 tag, the team, a row
of run settings and one row per live event. Sizes are in pixels of a 1080 pixels high game.

  NoticeCard(...)              the content; every text comes ready to paint, so it can be made on the macro thread
  NoticeCardLayout.Build(...)  its window, on the Qt thread
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from automaton_commons.gui.overlay.OverlayWindow import OverlayText, OverlayWindow
from automaton_commons.i18n.Locale import Locale


@dataclass(frozen=True)
class NoticeInfo:
    label: str
    value: str
    alarming: bool = False


@dataclass(frozen=True)
class NoticeEvent:
    text: str
    badge: str = ""
    ends: str = ""
    warning: bool = False


@dataclass(frozen=True)
class NoticeCard:
    title: str
    name: str
    typeName: str
    badge: str
    image: str
    portraits: tuple[str, ...]
    infos: tuple[NoticeInfo, ...]
    events: tuple[NoticeEvent, ...]


class NoticeCardLayout:
    MIN_WIDTH = 750
    MAX_WIDTH = 1400
    PAD_X = 28
    PAD_Y = 24
    GAP = 12
    IMAGE = (246, 104)
    TITLE_HEIGHT = 20
    NAME_HEIGHT = 44
    TYPE_HEIGHT = 26
    PORTRAIT = (58, 56)
    INFO_HEIGHT = 66
    EVENT_PAD = 10
    EVENT_HEIGHT = 34
    BADGE = (40, 24)
    BADGE_RADIUS = 3
    TIME_HEIGHT = 4
    MAX_EVENTS = 4
    COLOR_LINE = "33334D"

    def __init__(self, card: NoticeCard, scale: float) -> None:
        self.card = card
        self.scale = scale
        self.window = OverlayWindow.New()
        self.timeBar: OverlayText | None = None
        self.fullLines: list[OverlayText] = []
        self.width = 0
        self.height = 0

    @classmethod
    def Build(cls, card: NoticeCard, scale: float) -> NoticeCardLayout:
        layout = cls(card, scale)
        layout._Build()
        return layout

    def _Px(self, value: float) -> int:
        return round(value * self.scale)

    def _Text(self, text: str, size: float, color: str, x: int, y: int, height: int, bold: bool = False) -> OverlayText:
        self.window.SetFont(max(8, self._Px(size)), bold, color, "Segoe UI")
        control = self.window.AddText(x, y, 1, height, "Left", True)
        control.value = text
        control.w = OverlayWindow.TextWidth(control, text) + 1
        return control

    def _Line(self, x: int, y: int, width: int, height: int) -> OverlayText:
        return self.window.AddText(x, y, width, height, background=self.COLOR_LINE)

    def _Build(self) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay

        bottom, mainWidth = self._Stage(StatusOverlay)
        infos, infoWidth = self._Infos(StatusOverlay, bottom)
        if infos:
            bottom += self._Px(self.INFO_HEIGHT)
        rows, eventsWidth = self._Events(StatusOverlay, bottom)
        if rows:
            bottom += self._Px((len(rows) * self.EVENT_HEIGHT) + (2 * self.EVENT_PAD))

        self.width = min(self._Px(self.MAX_WIDTH), max(self._Px(self.MIN_WIDTH), mainWidth, infoWidth, eventsWidth))
        self._SpreadInfos(infos, infoWidth)
        for ends in rows:
            ends.Move(self.width - self._Px(self.PAD_X) - ends.w)
        for line in self.fullLines:
            line.Move(width=self.width)
        timeHeight = max(2, self._Px(self.TIME_HEIGHT))
        self.timeBar = self.window.AddText(0, bottom, self.width, timeHeight, background=StatusOverlay.COLOR_RUNNING)
        self.height = bottom + timeHeight

    # Picture on the left; title, name, type and team on the right, both centered on the block's height.
    def _Stage(self, colors) -> tuple[int, int]:
        px = self._Px
        card = self.card
        textHeight = self.TITLE_HEIGHT + self.NAME_HEIGHT + self.TYPE_HEIGHT
        if card.portraits:
            textHeight += self.GAP + self.PORTRAIT[1]
        blockHeight = max(textHeight, self.IMAGE[1])
        self._Picture(card.image, self.PAD_X, self.PAD_Y + ((blockHeight - self.IMAGE[1]) / 2), self.IMAGE)

        left = self.PAD_X + self.IMAGE[0] + (2 * self.GAP)
        top = self.PAD_Y + ((blockHeight - textHeight) / 2)
        self._Text(card.title, 10.5, colors.COLOR_RUNNING, px(left), px(top), px(self.TITLE_HEIGHT), True)
        top += self.TITLE_HEIGHT
        name = self._Text(card.name, 23, colors.COLOR_TEXT, px(left), px(top), px(self.NAME_HEIGHT), True)
        top += self.NAME_HEIGHT
        typeLeft = left
        if card.badge != "":
            self._Badge(colors, card.badge, px(left), px(top), px(self.TYPE_HEIGHT))
            typeLeft += self.BADGE[0] + self.GAP
        typeName = self._Text(card.typeName, 13, colors.COLOR_DIM, px(typeLeft), px(top), px(self.TYPE_HEIGHT))
        top += self.TYPE_HEIGHT + self.GAP
        for index, portrait in enumerate(card.portraits):
            self._Picture(portrait, left + (index * (self.PORTRAIT[0] + 8)), top, self.PORTRAIT)
        right = max(name.x + name.w, typeName.x + typeName.w)
        return px((2 * self.PAD_Y) + blockHeight), right + px(self.PAD_X)

    def _Picture(self, path: str, x: float, y: float, box: tuple[int, int]) -> None:
        pixmap = QPixmap(path)
        if pixmap.isNull():
            return
        width = self._Px(box[0])
        height = self._Px(box[1])
        fitted = pixmap.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        self.window.AddImage(self._Px(x) + ((width - fitted.width()) // 2),
                             self._Px(y) + ((height - fitted.height()) // 2), fitted)

    def _Badge(self, colors, text: str, x: int, y: int, rowHeight: int) -> None:
        height = self._Px(self.BADGE[1])
        self.window.SetFont(max(8, self._Px(12)), True, colors.COLOR_BG, "Segoe UI")
        badge = self.window.AddText(x, y + ((rowHeight - height) // 2), self._Px(self.BADGE[0]), height, "Center", True,
                                    colors.COLOR_WARNING, self._Px(self.BADGE_RADIUS))
        badge.value = text

    # The cells side by side, each as wide as its text; _SpreadInfos shares out the rest of the width.
    def _Infos(self, colors, top: int) -> tuple[list[list[OverlayText]], int]:
        px = self._Px
        cells = []
        x = 0
        for info in self.card.infos:
            label = self._Text(info.label, 10.5, colors.COLOR_DIM, x + px(self.PAD_X), top + px(9), px(20))
            color = colors.COLOR_ERROR if info.alarming else colors.COLOR_TEXT
            value = self._Text(info.value, 14, color, x + px(self.PAD_X), top + px(30), px(28))
            cell = [label, value]
            if cells:
                cell.append(self._Line(x, top, 1, px(self.INFO_HEIGHT)))
            cells.append(cell)
            x += max(label.w, value.w) + (2 * px(self.PAD_X))
        if cells:
            self.fullLines.append(self._Line(0, top, 1, 1))
        return cells, x

    def _SpreadInfos(self, cells: list[list[OverlayText]], usedWidth: int) -> None:
        for index, cell in enumerate(cells):
            shift = ((self.width - usedWidth) * index) // len(cells)
            for control in cell:
                control.Move(control.x + shift)

    # Returns the right-hand text of each row, still to be moved to the card's right edge.
    def _Events(self, colors, top: int) -> tuple[list[OverlayText], int]:
        px = self._Px
        events = list(self.card.events)
        if len(events) > self.MAX_EVENTS:
            more = len(events) - self.MAX_EVENTS + 1
            events = [*events[:(self.MAX_EVENTS - 1)],
                      NoticeEvent(Locale.Get("notice_card.more_events").replace("{n}", str(more)))]
        if events:
            self.fullLines.append(self._Line(0, top, 1, 1))
        rows = []
        needed = 0
        for index, event in enumerate(events):
            y = top + px(self.EVENT_PAD + (index * self.EVENT_HEIGHT))
            x = px(self.PAD_X)
            if event.badge != "":
                self._Badge(colors, event.badge, x, y, px(self.EVENT_HEIGHT))
                x += px(self.BADGE[0] + self.GAP)
            color = colors.COLOR_WARNING if event.warning else colors.COLOR_TEXT
            text = self._Text(event.text, 13, color, x, y, px(self.EVENT_HEIGHT))
            ends = self._Text(event.ends, 11, colors.COLOR_DIM, 0, y, px(self.EVENT_HEIGHT))
            rows.append(ends)
            needed = max(needed, text.x + text.w + px(2 * self.GAP) + ends.w + px(self.PAD_X))
        return rows, needed
