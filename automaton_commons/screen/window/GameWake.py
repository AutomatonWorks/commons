"""GameWake: a game that was in the background can come back to the front and ignore every key and click, although
Windows says it has the focus. Leaving it once more and coming back wakes it up.

A long absence is woken up from on its own (Check). It happened after half a second too, where nothing gives it away
but keys that do nothing: whoever sends them calls Wake (ScreenNav does).
"""

from __future__ import annotations

import threading
import time

from automaton_commons.screen.capture.LibScreen import _GameWinTitle
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from yorha import SetTimerOnOwnThread, TargetError, WinActivate, WinActive, WinExist

LONG_AWAY_S = 60
LEAVE_S = 0.5
POLL_MS = 100
# always there, and no window of the user's gets restored or raised
TASKBAR = "ahk_class Shell_TrayWnd"


class GameWake:
    _started = False
    _lock = threading.RLock()
    _window = 0
    # None: the game was already in the background when it was first seen, nobody knows since when
    _lastInFront: float | None = None

    @classmethod
    def Start(cls) -> None:
        cls._started = True
        SetTimerOnOwnThread(cls.Check, POLL_MS, "game-wake")

    # Runs on the timer, and before a macro's input so that none is sent to a game still asleep.
    @classmethod
    def Check(cls) -> None:
        if not cls._started:
            return
        with cls._lock:
            title = _GameWinTitle()
            window = WinExist(title) if title else 0
            if not window:
                cls._window = 0
                return
            isNew = (window != cls._window)
            if isNew:
                cls._window = window
                cls._lastInFront = None
            if not WinActive(window):
                return
            if (not isNew) and cls._WasLongAway():
                Logger.Log("Game back after a long time in the background: leaving it once so it takes input",
                           LogLevel.VERBOSE)
                cls._LeaveAndReturn(window)
            cls._lastInFront = time.monotonic()

    # For a game that does not react to its input. False when nothing was done: it is not in front, or this game
    # never needs it (Start).
    @classmethod
    def Wake(cls) -> bool:
        if not cls._started:
            return False
        with cls._lock:
            title = _GameWinTitle()
            window = WinExist(title) if title else 0
            if (not window) or (not WinActive(window)):
                return False
            Logger.Log("Game does not react to its input: leaving it once and coming back", LogLevel.INFO)
            cls._LeaveAndReturn(window)
            return True

    @classmethod
    def _WasLongAway(cls) -> bool:
        return (cls._lastInFront is None) or ((time.monotonic() - cls._lastInFront) >= LONG_AWAY_S)

    @classmethod
    def _LeaveAndReturn(cls, window: int) -> None:
        # marked first: a macro stopped halfway must not find the game long away again
        cls._lastInFront = time.monotonic()
        try:
            WinActivate(TASKBAR)
            time.sleep(LEAVE_S)
        except TargetError:
            # no taskbar while Explorer restarts
            return
        finally:
            cls._Return(window)

    @staticmethod
    def _Return(window: int) -> None:
        try:
            WinActivate(window)
        except TargetError:
            Logger.Log("The game closed while it was being woken up", LogLevel.VERBOSE)
