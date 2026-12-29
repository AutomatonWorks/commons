"""GameFocus: keeps the game in front for the macro's input without fighting the user for the PC.

Screen reads capture the game's own window, so waiting never needs the game in front. Input does: before
a click, key or typed text the macro thread brings the game back, but only once the user has left the mouse
and keyboard alone for a moment, so nothing is pulled forward while they work in another window.
"""

from __future__ import annotations

from automaton_commons.screen.capture.LibScreen import _GameWinTitle
from automaton_commons.screen.window.GameWake import GameWake
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.lifecycle.GameWatcher import GameWatcher
from yorha import (
    Checkpoint,
    IsMacroThread,
    MacroStopped,
    Sleep,
    TargetError,
    TimeIdlePhysical,
    WinActivate,
    WinActive,
    WinExist,
    WinWaitActive,
)

ACTIVATE_WAIT_S = 2
ACTIVATE_ATTEMPTS = 5
USER_IDLE_MS = 2500
IDLE_POLL_MS = 100


# The game's window handle, 0 when there is no game window.
def GameWindow() -> int:
    title = _GameWinTitle()
    return WinExist(title) if title else 0


def KeepGameInFront() -> None:
    # Only the macro thread: a timer or the GUI reading the screen must never pull the game forward.
    if not IsMacroThread():
        return
    # the game exited: stop here instead of clicking and typing into whatever window took its place
    if GameWatcher.GameClosed():
        raise MacroStopped()
    title = _GameWinTitle()
    if not title:
        return
    if not WinActive(title):
        _BringToFront(title)
    GameWake.Check()


# Raises when the game does not come: the input that follows can be a password.
def _BringToFront(title: str) -> None:
    for _ in range(ACTIVATE_ATTEMPTS):
        if (not _WaitForIdleUser(title)) or _Reactivate(title):
            return
        if GameWatcher.GameClosed():
            raise MacroStopped()
        Sleep(IDLE_POLL_MS)
    raise RuntimeError("The game could not be brought to the front, so no input was sent")


def _Reactivate(title: str) -> bool:
    Logger.Log("Game not active, reactivating.", LogLevel.VERBOSE)
    try:
        WinActivate(title)
        return bool(WinWaitActive(title, ACTIVATE_WAIT_S))
    except TargetError:
        # the game is closing: GameWatcher stops the macro and ends the app
        return False


# Waits until the user stops using mouse and keyboard; False when they brought the game back themselves. The status
# strip says so meanwhile, and gets the macro's own step back afterwards.
def _WaitForIdleUser(title: str) -> bool:
    if TimeIdlePhysical() >= USER_IDLE_MS:
        return True
    # MacroStack reaches GameInput through its imports: imported here to avoid the cycle
    from automaton_commons.i18n.Locale import Locale
    from automaton_commons.utils.macros.MacroStack import MacroStack
    Logger.Log("Game not active and the user is busy: input waits until they stop", LogLevel.VERBOSE)
    step = MacroStack.StepText()
    MacroStack.Step(Locale.Get("focus.step.waiting_for_user"))
    try:
        while TimeIdlePhysical() < USER_IDLE_MS:
            Checkpoint()
            if GameWatcher.GameClosed():
                raise MacroStopped()
            if WinActive(title):
                return False
            Sleep(IDLE_POLL_MS)
        return True
    finally:
        MacroStack.Step(step)
