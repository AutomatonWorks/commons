"""GameFocus: keeps the game in front while a macro runs.

Screen reads and clicks work on the active window. A click on another window (a browser on the other
monitor) would make them read and click that one, and the macro would give up. The macro thread's next
read, click or typed credential brings the game back first instead, as the AHK version did.
"""

from __future__ import annotations

from automaton_commons.screen.LibScreen import _GameWinTitle
from automaton_commons.utils.GameWatcher import GameWatcher
from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import IsMacroThread, MacroStopped, TargetError, WinActivate, WinActive, WinWaitActive

ACTIVATE_WAIT_S = 2


def KeepGameInFront() -> None:
    # Only the macro thread: a timer or the GUI reading the screen must never pull the game forward.
    if not IsMacroThread():
        return
    # the game exited: stop here instead of clicking and typing into whatever window took its place
    if GameWatcher.GameClosed():
        raise MacroStopped()
    title = _GameWinTitle()
    if (not title) or WinActive(title):
        return
    Logger.Log("Game not active, reactivating.", LogLevel.VERBOSE)
    try:
        WinActivate(title)
        WinWaitActive(title, ACTIVATE_WAIT_S)
    except TargetError:
        # the game is closing: GameWatcher stops the macro and ends the app
        return
