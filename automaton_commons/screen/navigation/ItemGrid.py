from automaton_commons.screen.capture.LibScreen import AspectRatio, IsUltrawide
from automaton_commons.screen.input.GameInput import MouseClick, MouseMove
from automaton_commons.screen.navigation.ScrollShift import ScrollShift
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.hotkeys.QoLKey import QoLKey
from yorha import MouseGetPos, Sleep
from yorha import Win32Api as api


def _Round(value: float) -> int:
    """AHK Round: halves go away from zero."""
    return int(value + 0.5) if (value >= 0) else -int(-value + 0.5)


class ItemGrid:
    MAX_SCROLL_BURSTS = 4
    LEARN_WHEEL_NOTCHES = 0
    WHEEL_DELTA = 120
    WHEEL_EVENT_GAP_MS = 10
    MOUSEEVENTF_WHEEL = 0x0800

    # columns: a count, or {AspectRatio.U: n, AspectRatio.W: m} for a grid that shows fewer columns on 16:9.
    # wheelNotches: notches that scroll about one row, or LEARN_WHEEL_NOTCHES to measure it on the first scroll.
    # selectedTile(layout) finds the tile the game shows as selected, (x, y) or None: the first press steps from it.
    def __init__(self, name: str, marker, firstTile, lastTile, columns: int | dict, rows: int, hint: dict,
                 wheelNotches: int, selectedTile=None) -> None:
        self.name = name
        self.marker = marker
        self.firstTile = firstTile
        self.lastTile = lastTile
        self.columns = columns
        self.rows = rows
        self._hints = [hint]
        self.wheelNotches = wheelNotches
        self.selectedTile = selectedTile
        # The tile this grid last clicked on this visit: other keys leave the cursor on their button, off the grid.
        self._lastSelected: tuple[float, float] | None = None

    def Hints(self) -> list:
        return self._hints

    # A big grid nearly always has the cursor somewhere over it on arrival, between tiles; leaving the screen
    # makes the next visit start on the first tile instead.
    def IsOnScreen(self):
        onScreen = self.marker.IsOnScreen()
        if not onScreen:
            self._lastSelected = None
        return onScreen

    def Keys(self) -> dict:
        return {
            QoLKey.Up: lambda: self.Step(0, -1),
            QoLKey.Left: lambda: self.Step(-1, 0),
            QoLKey.Down: lambda: self.Step(0, 1),
            QoLKey.Right: lambda: self.Step(1, 0),
        }

    # The tiles currently on screen; a grid whose size changes at runtime overrides this.
    def Layout(self) -> dict:
        return {"first": self.firstTile.GetCoords(), "last": self.lastTile.GetCoords(), "columns": self._Columns(),
                "rows": self.rows}

    def _Columns(self) -> int:
        if isinstance(self.columns, dict):
            return self.columns[AspectRatio.U if IsUltrawide() else AspectRatio.W]
        return self.columns

    def Step(self, dx: int, dy: int) -> None:
        layout = self.Layout()
        first = layout["first"]
        last = layout["last"]
        columns = layout["columns"]
        pitchX = (last[0] - first[0]) / (columns - 1)
        pitchY = (last[1] - first[1]) / (layout["rows"] - 1)

        origin = self._Origin(layout, pitchX, pitchY)
        if origin is None:
            Logger.Log(f"{self.name}: first press on this screen, selecting the first tile", LogLevel.VERYVERBOSE)
            self._Select(first[0], first[1])
            return
        mouseX, mouseY = origin

        column = _Round((mouseX - first[0]) / pitchX) + dx
        if column >= columns:
            column = 0
            dy = 1
        elif column < 0:
            column = columns - 1
            dy = -1
        x = first[0] + (column * pitchX)
        y = mouseY + (dy * pitchY)
        if not self._IsClickable(y, first, last, pitchY):
            y = self._ScrollIntoView(x, y, mouseY, first, last, pitchY)
            if y == "":
                return
        self._Select(x, y)

    # The tile to step from; None on a first press with nothing shown as selected.
    def _Origin(self, layout: dict, pitchX: float, pitchY: float) -> tuple[float, float] | None:
        if self._lastSelected is None:
            if self.selectedTile is None:
                return None
            found = self.selectedTile(layout)
            if found is not None:
                Logger.Log(f"{self.name}: first press on this screen, stepping from the selected tile {found}",
                           LogLevel.VERYVERBOSE)
            return found
        mouseX, mouseY = MouseGetPos()
        if not self._IsInside(mouseX, mouseY, layout["first"], layout["last"], pitchX, pitchY):
            return self._lastSelected
        return (mouseX, mouseY)

    @staticmethod
    def _IsClickable(y, first, last, pitchY) -> bool:
        return (y >= (first[1] - (pitchY / 4))) and (y <= (last[1] + (pitchY / 4)))

    def _ScrollIntoView(self, x, targetY, mouseY, first, last, pitchY):
        direction = 1 if (targetY > last[1]) else -1
        top = _Round(first[1] - (pitchY / 2))
        bottom = _Round(last[1] + (pitchY / 2))
        for _ in range(ItemGrid.MAX_SCROLL_BURSTS):
            learning = (self.wheelNotches == ItemGrid.LEARN_WHEEL_NOTCHES)
            notches = 1 if learning else self.wheelNotches
            before = ScrollShift.Capture(_Round(x), top, bottom)
            self._Wheel(_Round(x), mouseY, direction, notches)
            after = ScrollShift.WaitSettled(_Round(x), top, bottom, before)
            shift = ScrollShift.Measure(before, after, direction, 0 if learning else pitchY)
            Logger.Log(f"{self.name}: wheel {direction * notches} moved the list {shift} px", LogLevel.VERYVERBOSE)
            if shift == 0:
                return ""
            if learning:
                self.wheelNotches = max(1, _Round(pitchY / abs(shift)))
                Logger.Log(f"{self.name}: one wheel notch scrolls {abs(shift)} px, using {self.wheelNotches} notches per row",
                           LogLevel.VERBOSE)
            targetY -= shift
            if self._IsClickable(targetY, first, last, pitchY):
                return targetY
        return ""

    # One event per notch: Genshin scrolls one notch per wheel event whatever its delta.
    # The gap keeps the events in separate frames so the game does not merge them.
    @staticmethod
    def _Wheel(x: int, y: int, direction: int, notches: int) -> None:
        MouseMove(x, y, 0)
        for index in range(notches):
            if index > 0:
                Sleep(ItemGrid.WHEEL_EVENT_GAP_MS)
            api.mouseEvent(ItemGrid.MOUSEEVENTF_WHEEL, 0, 0, (-direction * ItemGrid.WHEEL_DELTA) & 0xFFFFFFFF, 0)

    # Not the commons Click(): its 100 ms sleep makes walking the grid sluggish.
    def _Select(self, x, y) -> None:
        MouseClick("left", _Round(x), _Round(y), 1, 0)
        self._lastSelected = (x, y)

    @staticmethod
    def _IsInside(x, y, first, last, pitchX, pitchY) -> bool:
        insideX = (x >= (first[0] - (pitchX / 2))) and (x <= (last[0] + (pitchX / 2)))
        insideY = (y >= (first[1] - (pitchY / 2))) and (y <= (last[1] + (pitchY / 2)))
        return insideX and insideY
