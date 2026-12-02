"""Per-height offset lookup. Returns the correct integer for the game client height.
16:10 heights share values with their 16:9 base."""

from __future__ import annotations

from automaton_commons.screen.LibScreen import GetGameClientSize, _16_10BaseHeight, _YZone


class NegOffsetDef:
    def __init__(self, inner: OffsetDef) -> None:
        self._inner = inner

    def Get(self):
        return -self._inner.Get()


class OffsetDef:
    def __init__(self, heightMap: dict) -> None:
        self._map = heightMap

    def Neg(self) -> NegOffsetDef:
        return NegOffsetDef(self)

    def Get(self):
        actualHeight = GetGameClientSize()[1]
        if actualHeight in self._map:
            return self._map[actualHeight]
        height = _16_10BaseHeight(actualHeight)[0]
        if height in self._map:
            return self._map[height]
        raise RuntimeError(f"OffsetDef: no value for height {actualHeight}. Defined heights: {self._DefinedHeights()}")

    # Like get() but applies the 16:10 Y nudge. Use for standalone Y anchor values (not deltas).
    def GetY(self):
        actualHeight = GetGameClientSize()[1]
        if actualHeight in self._map:
            return self._map[actualHeight]
        base = _16_10BaseHeight(actualHeight)
        height = base[0]
        nudge = base[1]
        if height not in self._map:
            raise RuntimeError(f"OffsetDef: no value for height {actualHeight}. Defined heights: {self._DefinedHeights()}")
        val = self._map[height]
        return val + (_YZone(val) * nudge)

    def _DefinedHeights(self) -> str:
        return ", ".join(str(h) for h in self._map)
