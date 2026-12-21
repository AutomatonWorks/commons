from automaton_commons.screen.input.GameInput import MouseClick


class TabKeys:
    """Two keys that step through a row of tabs, wrapping around. The open tab is the first one whose
    `openPixel` shows; nothing happens while none does (a tab still opening).
    tabs: [(openPixel, click_target)], left to right. hints: {key: PixelDef where its cap is drawn}."""

    def __init__(self, name: str, marker, tabs: list, previousKey: str, nextKey: str, hints: dict, style,
                 variation: int = 0, arrows: tuple[str, str] = ("", "")) -> None:
        self.name = name
        self.marker = marker
        self.tabs = tabs
        self.previousKey = previousKey
        self.nextKey = nextKey
        self.variation = variation
        self._hints = []
        for key, arrow in ((previousKey, arrows[0]), (nextKey, arrows[1])):
            cap = {"key": key, "label": key.upper()}
            if arrow != "":
                cap["arrow"] = arrow
            self._hints.append({"rows": [[cap]], "at": hints[key], "style": style})

    def IsOnScreen(self):
        return self.marker.IsOnScreen()

    def Hints(self) -> list:
        return self._hints

    def Keys(self) -> dict:
        return {self.previousKey: lambda: self.Step(-1), self.nextKey: lambda: self.Step(1)}

    def Step(self, direction: int) -> None:
        current = self.OpenTab()
        if current < 0:
            return
        _, target = self.tabs[(current + direction) % len(self.tabs)]
        coords = target.GetCoords()
        MouseClick("left", coords[0], coords[1], 1, 0)

    def OpenTab(self) -> int:
        for index, (openPixel, _) in enumerate(self.tabs):
            if openPixel.Wait(1, self.variation, False):
                return index
        return -1
