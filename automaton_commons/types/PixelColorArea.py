from automaton_commons.types.GamePixel import GamePixel
from yorha.vision.PixelColorArea import PixelColorArea as WindowPixelColorArea


class PixelColorArea(GamePixel, WindowPixelColorArea):
    def Click(self, timeout, variation=0, delay=500):
        return super().Click(timeout, variation, delay)
