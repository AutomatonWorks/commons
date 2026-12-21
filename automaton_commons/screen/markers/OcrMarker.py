from automaton_commons.i18n.Locale import Locale
from automaton_commons.screen.capture.LibOCR import LibOCR
from automaton_commons.utils.diagnostics.Logger import LogLevel


# textId is resolved on every check so a language change applies without a reload.
class OcrMarker:
    def __init__(self, area, textId: str) -> None:
        self.area = area
        self.textId = textId

    # An unsupported resolution reads as off screen, like PixelMarker: ResolutionWatch reports it.
    # So does a screen that can't be captured (focus moving between windows), as PixelColor.wait does.
    def IsOnScreen(self) -> bool:
        if not self.area.Get():
            return False
        try:
            # Markers are checked on a timer: the light engine leaves the cores to the game.
            result = LibOCR.FromArea(self.area, background=True)
        except OSError:
            return False
        return bool(result and LibOCR.NameMatches(result.text, Locale.Get(self.textId), 0.30, LogLevel.VERYVERBOSE))
