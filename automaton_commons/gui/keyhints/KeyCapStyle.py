import copy

from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay


# Sizes are pixels at 1080p; colors are ARGB, 0 = not drawn (pressed*: 0 = unchanged).
class KeyCapStyle:
    def __init__(self, overrides: dict | None = None) -> None:
        self.shape = "rounded"
        self.size = 36
        self.gap = 4
        self.cornerRadius = StatusOverlay.CORNER_RADIUS
        self.fill = (StatusOverlay.OPACITY << 24) | int(StatusOverlay.COLOR_BG, 16)
        self.fillInset = 0
        self.ring = 0
        self.ringWidth = 0
        self.accent = 0xFF000000 | int(StatusOverlay.COLOR_RUNNING, 16)
        self.accentHeight = 3
        self.text = 0xFF000000 | int(StatusOverlay.COLOR_TEXT, 16)
        self.font = "Segoe UI"
        self.fontFile = ""
        self.fontStyle = 1
        self.fontSize = 19
        self.arrowColor = 0xFF000000 | int(StatusOverlay.COLOR_DIM, 16)
        self.arrowSize = 10
        # Fractions of the cap size the label moves by, to center a font whose glyphs sit off the line box center.
        self.textShiftX = 0
        self.textShiftY = 0
        self.pressedFill = 0xFF000000 | int(StatusOverlay.COLOR_RUNNING, 16)
        self.pressedText = 0xFF000000 | int(StatusOverlay.COLOR_BG, 16)
        self.pressedArrowColor = 0xFF000000 | int(StatusOverlay.COLOR_BG, 16)
        for name, value in (overrides or {}).items():
            if not hasattr(self, name):
                raise ValueError(f"KeyCapStyle has no property {name}")
            setattr(self, name, value)

    def AsPressed(self) -> KeyCapStyle:
        pressed = copy.copy(self)
        if self.pressedFill:
            pressed.fill = self.pressedFill
        if self.pressedText:
            pressed.text = self.pressedText
        if self.pressedArrowColor:
            pressed.arrowColor = self.pressedArrowColor
        return pressed
