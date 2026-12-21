from automaton_commons.screen.capture.LibScreen import GetGameClientSize
from yorha.vision.OffsetDef import OffsetDef as WindowOffsetDef


class OffsetDef(WindowOffsetDef):
    @staticmethod
    def ClientSize():
        return GetGameClientSize()
