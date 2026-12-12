"""Wraps PixelColor and PixelColorArea with per-height dispatch.

Each map entry is keyed by screen height (1080, 1440; 1200 and 1600 when a 16:10 spot needs its own).
Entry values:
  [x, y, offset]                  -> PixelColor
  [x, y, offset, color]           -> PixelColor  (color overrides the shared color)
  [x1, y1, x2, y2, offset]        -> PixelColorArea
  [x1, y1, x2, y2, offset, color] -> PixelColorArea  (color overrides the shared color)

color, position, ratio, and name are shared across all heights.
offset is per-entry because it can differ per resolution.
color can also be per-entry to override the shared color for a specific resolution.

16:10 screens (1200, 1600) are handled automatically:
  get() maps the height to its 16:9 base, fetches those coords,
  and applies a Y nudge based on the pixel's vertical zone.
3840x2160 uses the 1440 entry: translated to 16:9 at 1440 and scaled x1.5 (ConvertAspectRatio).

Usage:
  MY_BTN = PixelDef("0xFFFFFF", Position.C, AspectRatio.U, "Class.MY_BTN", {
      1080: [960, 540, Offset.NONE],
      1440: [1280, 720, Offset.NONE, "0xABCDEF"],  # optional color override
  })
  MY_BTN.wait(3000)
  click(MY_BTN, 500)
"""

from __future__ import annotations

from automaton_commons.screen.LibScreen import GetGameClientSize, _16_10BaseHeight, _EntryHeight, _YZone
from automaton_commons.screen.PixelReadMemo import PixelReadMemo
from automaton_commons.types.PixelColor import PixelColor
from automaton_commons.types.PixelColorArea import PixelColorArea
from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import Checkpoint


class PixelDef:
    def __init__(self, color, position, ratio, name, heightMap: dict) -> None:
        self._map = {}
        self._color = color
        self._position = position
        self._ratio = ratio
        self._name = name

        for height, entry in heightMap.items():
            match entry:
                case [x, y, offset]:
                    self._map[height] = PixelColor(color, x, y, position, ratio, offset, name)
                case [x, y, offset, ownColor]:
                    self._map[height] = PixelColor(ownColor, x, y, position, ratio, offset, name)
                case [x1, y1, x2, y2, offset]:
                    self._map[height] = PixelColorArea(color, x1, y1, x2, y2, position, ratio, offset, name)
                case [x1, y1, x2, y2, offset, ownColor]:
                    self._map[height] = PixelColorArea(ownColor, x1, y1, x2, y2, position, ratio, offset, name)
                case _:
                    raise RuntimeError(f"PixelDef '{name}': entry for height {height} must have 3 or 4 values [x, y, offset[, color]] for "
                                       f"PixelColor or 5 or 6 values [x1, y1, x2, y2, offset[, color]] for PixelColorArea. Got {len(entry)}.")

    @property
    def name(self):
        return self._name

    def Get(self):
        """The PixelColor or PixelColorArea for the current screen height, with the 16:10 Y nudge applied;
        False when the screen is unavailable."""
        height = GetGameClientSize()[1]

        # Game window minimized/hidden or unsupported resolution: signal screen unavailable.
        # Callers (wait, click) short-circuit; require/get_coords/wait_error throw.
        if height == 0:
            return False

        if height in self._map:
            return self._map[height]

        base = _16_10BaseHeight(height)
        yOffset = base[1]
        # 4K uses the QHD entry; its coordinates scale up in ConvertAspectRatio
        height = _EntryHeight(height)

        if height not in self._map:
            # ResolutionWatch reports it; background timers just go quiet.
            return False

        obj = self._map[height]

        if yOffset == 0:
            return obj

        # 16:10: return a Y-adjusted copy without mutating the stored object.
        # Y zone inference: upper third -> no shift, middle third -> half, lower third -> full.
        clone = obj.Clone()
        if isinstance(obj, PixelColor):
            c = clone.GetCoords()
            zone = _YZone(c[1])
            clone.SetCoords([c[0], c[1] + (zone * yOffset)])
        else:
            c1 = clone.GetTopLeftCoords()
            c2 = clone.GetBottomRightCoords()
            zone = _YZone((c1[1] + c2[1]) / 2)
            clone.SetTopLeftCoords([c1[0], c1[1] + (zone * yOffset)])
            clone.SetBottomRightCoords([c2[0], c2[1] + (zone * yOffset)])
        return clone

    # Like get(), but throws with the reason when the screen is unavailable.
    def Require(self):
        obj = self.Get()
        if not obj:
            raise RuntimeError(f"PixelDef '{self._name}': {self._UnavailableReason()}")
        return obj

    def _UnavailableReason(self) -> str:
        size = GetGameClientSize()
        if size[1] == 0:
            return "game window unavailable"
        return f"unsupported resolution {size[0]}x{size[1]}. Defined heights: {self._DefinedHeights()}"

    def _DefinedHeights(self) -> str:
        return ", ".join(str(h) for h in self._map)

    def GetCoords(self):
        """The resolved [x, y] for the current screen. Shorthand for require().get_coords()."""
        return self.Require().GetCoords()

    def Wait(self, timeout=50, variation=0, log=True):
        """Waits until the pixel is found or timeout (ms) is reached; false on timeout."""
        # a remembered read returns before PixelColor's own stop point, and a loop of them would never stop
        Checkpoint()
        memoKey = (self, variation)
        remembered = PixelReadMemo.Lookup(memoKey)
        if remembered is not None:
            return remembered
        obj = self.Get()
        if not obj:
            if log:
                Logger.Log(f"PixelDef.wait '{self._name}': {self._UnavailableReason()}", LogLevel.VERBOSE)
            return False
        found = obj.Wait(timeout, variation, log)
        PixelReadMemo.Store(memoKey, found)
        return found

    def Click(self, timeout, variation=0, delay=500):
        """Clicks the pixel after waiting for it to appear: [x, y] of the found pixel, or False on timeout."""
        obj = self.Get()
        if not obj:
            return False
        return obj.Click(timeout, variation, delay)

    def WaitError(self, timeout, variation=0, log=True) -> bool:
        """Waits until the pixel is found, raises if timeout is reached."""
        return self.Require().WaitError(timeout, variation, log)
