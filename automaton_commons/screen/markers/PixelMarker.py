from automaton_commons.screen.navigation.ScreenNav import IsInScreen


class PixelMarker:
    def __init__(self, pixels, variation: int = 0) -> None:
        self.pixels = pixels
        self.variation = variation

    def IsOnScreen(self):
        return IsInScreen(self.pixels, 1, self.variation, False)
