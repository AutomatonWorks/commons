from __future__ import annotations

from automaton_commons.screen.LibScreen import ConvertAspectRatio
from automaton_commons.screen.ScreenSnapshot import ScreenSnapshot
from automaton_commons.types.PixelColorTarget import PixelColorTarget
from automaton_commons.utils.DevMode import DevMode
from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import Checkpoint, TickCount


class PixelColorArea(PixelColorTarget):

    def __init__(self, color, x1, y1, x2, y2, position, ratio, offset, name) -> None:
        """Coordinates are converted lazily at call time.

        color          target pixel color (hex or decimal), e.g. 0xFF0000, "0xFF0000"
        x1, y1, x2, y2 top-left and bottom-right in source resolution
        position       Position context used by ConvertAspectRatio (Position.L, Position.C, Position.R)
        ratio          source aspect ratio used by ConvertAspectRatio (AspectRatio.W, AspectRatio.U)
        offset         int|OffsetDef coordinate offset used by ConvertAspectRatio, resolved at call time
        """
        super().__init__(color, position, ratio, offset, name)
        self._x1 = x1
        self._y1 = y1
        self._x2 = x2
        self._y2 = y2

    def GetTopLeftCoords(self):
        if hasattr(self, "_coords1Override"):
            return self._coords1Override
        return ConvertAspectRatio(self._x1, self._y1, self._position, self._ratio, self._offset)

    def GetBottomRightCoords(self):
        if hasattr(self, "_coords2Override"):
            return self._coords2Override
        return ConvertAspectRatio(self._x2, self._y2, self._position, self._ratio, self._offset)

    def GetCoords(self):
        topLeft = self.GetTopLeftCoords()
        bottomRight = self.GetBottomRightCoords()
        return [(topLeft[0] + bottomRight[0]) / 2, (topLeft[1] + bottomRight[1]) / 2]

    def SetTopLeftCoords(self, coords) -> None:
        self._coords1Override = coords

    def SetBottomRightCoords(self, coords) -> None:
        self._coords2Override = coords

    def Wait(self, timeout=50, variation=0, log=True):
        """Waits until the color is found in the area or timeout is reached: [x, y] of the first match, or False.
        variation: 0-255, the allowed number of shades of variation.
        On the macro thread every read is a stop point: a stop or pause applies here, not at the timeout."""
        Checkpoint()
        startTime = TickCount()
        variation = max(variation, DevMode.ExtraVariation())
        color = self.GetColor()
        coords1 = self.GetTopLeftCoords()
        coords2 = self.GetBottomRightCoords()
        name = getattr(self, "name", "")

        if ScreenSnapshot.Covers(coords1[0], coords1[1], coords2[0], coords2[1]):
            found = ScreenSnapshot.Search(coords1[0], coords1[1], coords2[0], coords2[1], color, variation)
            if log:
                Logger.Log(f"PixelColorArea.wait[{coords1[0]},{coords1[1]}] to [{coords2[0]},{coords2[1]}] - {color} %{variation}. "
                           f"Snapshot: {'found' if found else 'not found'}. ({name})", LogLevel.VERBOSE)
            return found if found else False
        while True:
            Checkpoint()
            try:
                ret = ScreenSnapshot.PixelSearch(coords1[0], coords1[1], coords2[0], coords2[1], color, variation)
            except OSError as e:
                if log:
                    Logger.Log(f"PixelColorArea.wait: PixelSearch failed ({e}). Screen unavailable. ({name})", LogLevel.VERBOSE)
                return False
            if ret:
                foundX, foundY = ret
                if log:
                    Logger.Log(
                        f"PixelColorArea.wait[{foundX},{foundY}] - {color}. TO: {timeout} ms. Found in: {TickCount() - startTime} ms. ({name})",
                        LogLevel.VERBOSE,
                    )
                return [foundX, foundY]
            elif (timeout > 0) and ((TickCount() - startTime) >= timeout):
                if log:
                    Logger.Log(
                        f"PixelColorArea.wait[{coords1[0]},{coords1[1]}] to [{coords2[0]},{coords2[1]}] - {color} %{variation}. TO: {timeout} ms. Timeout reached. ({name})",
                        LogLevel.VERBOSE,
                    )
                return False

    def Click(self, timeout, variation=0, delay=500):
        from automaton_commons.LibCommon import Click
        ret = self.Wait(timeout, variation)
        if ret:
            Click(ret, delay)
            return ret
        else:
            return False

    # -------- string --------
    def ToString(self) -> str:
        c1 = self.GetTopLeftCoords()
        c2 = self.GetBottomRightCoords()
        return (f'PixelColorArea{{name="{self.name}", color="{self.color}", coords1=("{c1[0]},{c1[1]}"), '
                f'coords2=("{c2[0]},{c2[1]}")}}"')

    def __str__(self) -> str:
        return self.ToString()
