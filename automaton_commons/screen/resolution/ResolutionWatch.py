"""ResolutionWatch: polls the game client size and reports when it moves to or from an unsupported resolution.
Launch already exits on one (AssertSupportedResolution); this covers a change while the app runs.
PixelDefs return false at a size they have no entry for, so screen detection stays paused meanwhile.

  start()        starts the poll timer.
  Unsupported    "WxH" while the game sits at an unsupported resolution, "" otherwise.
  message()      one-line text for the overlay.
  Paused         true while GameDisplay resizes the game, which passes through odd sizes.
"""

from __future__ import annotations

from automaton_commons.i18n.Locale import Locale
from automaton_commons.screen.capture.LibScreen import GetGameClientSize, SupportedResolutions
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from yorha import SetTimer


class ResolutionWatch:
    TICK_MS = 1000

    Unsupported = ""
    Paused = False

    @classmethod
    def Start(cls) -> None:
        SetTimer(cls.Check, cls.TICK_MS)

    @classmethod
    def Check(cls) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        if cls.Paused:
            return
        size = GetGameClientSize()
        key = f"{size[0]}x{size[1]}"
        supported = SupportedResolutions.Contains(size[0], size[1])
        if (not supported) and (key != cls.Unsupported):
            cls.Unsupported = key
            Logger.Log(f"Unsupported game resolution {key}. Screen detection paused until it changes.", LogLevel.WARN)
            message = Locale.Get("resolution.unsupported.message").replace("{size}", key)
            GuiBridge.Alert(message.replace("{list}", SupportedResolutions.List()), Locale.Get("resolution.unsupported.title"))
        elif supported and (cls.Unsupported != ""):
            Logger.Log(f"Game resolution back to supported {key} (was {cls.Unsupported}). Screen detection resumed.", LogLevel.INFO)
            cls.Unsupported = ""

    @classmethod
    def Message(cls) -> str:
        return Locale.Get("resolution.unsupported.overlay").replace("{size}", cls.Unsupported)
