"""Shared state of a color looked for on screen: color, conversion context (position, ratio, offset) and name.
PixelColor (one point) and PixelColorArea (a rectangle) add the coordinates and the search."""

from __future__ import annotations

import copy


class PixelColorTarget:

    def __init__(self, color, position, ratio, offset, name) -> None:
        self.color = color
        self._position = position
        self._ratio = ratio
        self._offset = offset
        self.name = name

    # AHK's obj.Clone(): a shallow copy, so a moved copy never touches the stored definition.
    def Clone(self):
        return copy.copy(self)

    # -------- getters --------
    def GetColor(self):
        return self.color

    def GetPosition(self):
        return self._position

    def GetRatio(self):
        return self._ratio

    def GetOffset(self):
        return self._offset

    def GetName(self):
        return self.name

    # -------- setters --------
    def SetColor(self, color) -> None:
        self.color = color

    def SetName(self, name) -> None:
        self.name = name

    def Wait(self, timeout=50, variation=0, log=True):
        raise NotImplementedError

    def WaitError(self, timeout, variation=0, log=True) -> bool:
        """Like wait(), but raises when the color is not found within the timeout."""
        color = self.color
        name = getattr(self, "name", "")
        ret = self.Wait(timeout, variation, log)
        if ret:
            return True
        raise RuntimeError(f"{type(self).__name__}.waitError -  Couldn't find color: {color} %{variation}. TO: {timeout} ms. Timeout reached. ({name})")
