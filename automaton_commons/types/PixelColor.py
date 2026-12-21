from automaton_commons.types.GamePixel import GamePixel
from yorha.vision.PixelColor import PixelColor as WindowPixelColor


class PixelColor(GamePixel, WindowPixelColor):
    def Click(self, timeout, variation=0, delay=500):
        return super().Click(timeout, variation, delay)
