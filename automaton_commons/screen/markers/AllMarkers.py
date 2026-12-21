from automaton_commons.screen.markers.OcrMarker import OcrMarker
from yorha import TickCount


# Every marker must be on screen. An OCR confirmation is read once: while the other markers keep matching, the
# screen is taken as the same one and the OCR is skipped, read again only every CONFIRM_MS in case a look-alike
# screen replaced it without the pixels ever dropping (two dialogs with different labels).
class AllMarkers:
    CONFIRM_MS = 2000

    def __init__(self, *markers) -> None:
        self.markers = markers
        self._confirmedAt = 0
        self._hasCheapMarker = False
        for marker in markers:
            if not isinstance(marker, OcrMarker):
                self._hasCheapMarker = True

    def IsOnScreen(self) -> bool:
        skipOcr = (self._hasCheapMarker and (self._confirmedAt != 0)
                    and ((TickCount() - self._confirmedAt) < AllMarkers.CONFIRM_MS))
        for marker in self.markers:
            if skipOcr and isinstance(marker, OcrMarker):
                continue
            if not marker.IsOnScreen():
                self._confirmedAt = 0
                return False
        if not skipOcr:
            self._confirmedAt = TickCount()
        return True
