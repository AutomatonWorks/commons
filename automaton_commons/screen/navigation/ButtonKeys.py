from automaton_commons.screen.input.GameInput import MouseClick


class ButtonKeys:
    # hint_positions maps a key to where its cap is drawn when that is not the button itself.
    # revealKey hides the caps unless that key is held (see KeyHints).
    def __init__(self, name: str, marker, buttons: dict, style, hintPositions: dict | None = None,
                 revealKey: str = "") -> None:
        if hintPositions is None:
            hintPositions = {}
        self.name = name
        self.marker = marker
        self.buttons = buttons
        self._hints = []
        for key, button in buttons.items():
            self._hints.append({"rows": [[{"key": key, "label": key.upper()}]], "at": hintPositions.get(key, button),
                                "style": style, "revealKey": revealKey})

    def Hints(self) -> list:
        return self._hints

    def IsOnScreen(self):
        return self.marker.IsOnScreen()

    def Keys(self) -> dict:
        keys = {}
        for key, button in self.buttons.items():
            keys[key] = self._ClickAction(button)
        return keys

    # A method so each closure captures its own button.
    def _ClickAction(self, button):
        return lambda: self._Click(button)

    # Not the commons Click(): its 100 ms sleep makes repeated presses sluggish.
    # The cursor stays on the button: jumping back is jarring.
    def _Click(self, button) -> None:
        coords = button.GetCoords()
        MouseClick("left", coords[0], coords[1], 1, 0)
