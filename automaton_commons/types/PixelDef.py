from automaton_commons.screen.capture.LibScreen import GetGameClientSize
from automaton_commons.types.GamePixel import GamePixel
from automaton_commons.types.PixelColor import PixelColor
from automaton_commons.types.PixelColorArea import PixelColorArea
from yorha.vision.PixelDef import PixelDef as WindowPixelDef


class PixelDef(WindowPixelDef):
    Point = PixelColor
    Area = PixelColorArea
    Trace = staticmethod(GamePixel.Trace)

    @staticmethod
    def ClientSize():
        return GetGameClientSize()

    def Click(self, timeout, variation=0, delay=500):
        return super().Click(timeout, variation, delay)
