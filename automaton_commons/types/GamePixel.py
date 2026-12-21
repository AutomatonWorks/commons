"""Apply the Automaton display profile and guarded input to Yorha targets."""

from automaton_commons.screen.capture.LibScreen import ConvertAspectRatio
from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel


class GamePixel:
    Snapshot = ScreenSnapshot
    Convert = staticmethod(ConvertAspectRatio)

    @staticmethod
    def Trace(message):
        Logger.Log(message, LogLevel.VERBOSE)

    @staticmethod
    def ExtraVariation():
        return DevMode.ExtraVariation()

    @staticmethod
    def ClickAt(coords, delay):
        from automaton_commons.LibCommon import Click
        Click(coords, delay)
