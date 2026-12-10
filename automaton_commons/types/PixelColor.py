from __future__ import annotations

from automaton_commons.screen.LibScreen import ConvertAspectRatio
from automaton_commons.screen.ScreenSnapshot import ScreenSnapshot
from automaton_commons.types.PixelColorTarget import PixelColorTarget
from automaton_commons.utils.DevMode import DevMode
from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import Checkpoint, TickCount


class PixelColor(PixelColorTarget):

    def __init__(self, color, x, y, position, ratio, offset, name) -> None:
        """Coordinates are converted lazily at call time.

        color    target pixel color (hex or decimal), e.g. 0xFF0000, "0xFF0000"
        x, y     position in source resolution
        position Position context used by ConvertAspectRatio (Position.L, Position.C, Position.R)
        ratio    source aspect ratio used by ConvertAspectRatio (AspectRatio.W, AspectRatio.U)
        offset   int|OffsetDef coordinate offset used by ConvertAspectRatio, resolved at call time
        """
        super().__init__(color, position, ratio, offset, name)
        self._x = x
        self._y = y

    def GetCoords(self):
        if hasattr(self, "_coordsOverride"):
            return self._coordsOverride
        return ConvertAspectRatio(self._x, self._y, self._position, self._ratio, self._offset)

    def SetCoords(self, coords) -> None:
        self._coordsOverride = coords

    def Wait(self, timeout=50, variation=0, log=True) -> bool:
        """Waits until the pixel color is found or timeout is reached; true if found within it.
        variation: 0-255, the allowed number of shades of variation.
        On the macro thread every read is a stop point: a stop or pause applies here, not at the timeout."""
        Checkpoint()
        startTime = TickCount()
        variation = max(variation, DevMode.ExtraVariation())
        color = self.color
        coords = self.GetCoords()
        name = getattr(self, "name", "")
        offset = 1

        if ScreenSnapshot.Covers(coords[0] - offset, coords[1] - offset, coords[0] + offset, coords[1] + offset):
            found = ScreenSnapshot.Search(coords[0] - offset, coords[1] - offset, coords[0] + offset, coords[1] + offset, color, variation) != ""
            if log:
                Logger.Log(f"PixelColor.wait[{coords[0]},{coords[1]}] - {color} %{variation}. Snapshot: {'found' if found else 'not found'}. ({name})", LogLevel.VERBOSE)
            return found
        while True:
            Checkpoint()
            try:
                ret = ScreenSnapshot.PixelSearch(coords[0] - offset, coords[1] - offset, coords[0] + offset, coords[1] + offset, color, variation)
            except OSError as e:
                if log:
                    Logger.Log(f"PixelColor.wait: PixelSearch failed ({e}). Screen unavailable. ({name})", LogLevel.VERBOSE)
                return False
            if ret:
                if log:
                    Logger.Log(
                        f"PixelColor.wait[{coords[0]},{coords[1]}] - {color} %{variation}. TO: {timeout} ms. Found in: {TickCount() - startTime} ms. ({name})",
                        LogLevel.VERBOSE,
                    )
                return True
            elif (timeout > 0) and ((TickCount() - startTime) >= timeout):
                if log:
                    Logger.Log(
                        f"PixelColor.wait[{coords[0]},{coords[1]}] - {color} %{variation}. TO: {timeout} ms. Timeout reached. ({name})",
                        LogLevel.VERBOSE,
                    )
                return False

    def Click(self, timeout, variation=0, delay=500):
        from automaton_commons.LibCommon import Click
        ret = self.Wait(timeout, variation)
        if ret:
            coords = self.GetCoords()
            Click(coords, delay)
            return coords
        else:
            return False

    # -------- string --------
    def ToString(self) -> str:
        coords = self.GetCoords()
        return f'PixelColor{{name="{self.name}", color="{self.color}", coords=("{coords[0]},{coords[1]}")}}"'

    def __str__(self) -> str:
        return self.ToString()
