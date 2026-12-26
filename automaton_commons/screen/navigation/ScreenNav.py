"""Navigation between screens. A screen is a PixelDef (or AllOf/AnyOf), and a bare list is read as AllOf."""

from __future__ import annotations

from automaton_commons.screen.window.GameWake import GameWake
from automaton_commons.utils.diagnostics import Logger as LoggerModule
from yorha import Navigation
from yorha.Navigation import (
    LOAD_TIMEOUT_MS as LOAD_TIMEOUT_MS,
)
from yorha.Navigation import (
    SETTLE_MS as SETTLE_MS,
)
from yorha.Navigation import (
    UI_TIMEOUT_MS as UI_TIMEOUT_MS,
)
from yorha.Navigation import (
    ScreenName as ScreenName,
)
from yorha.Navigation import (
    ScreenNavError as ScreenNavError,
)
from yorha.Navigation import (
    ScreenOf as ScreenOf,
)
from yorha.Navigation import (
    WaitGone as WaitGone,
)
from yorha.Navigation import (
    WaitSettled as WaitSettled,
)

# a slow screen also takes a few Esc presses, so the game is not taken for deaf before this many
ESC_PRESSES_BEFORE_WAKE = 3
AFTER_WAKE_MS = 100


# A SendKey that wakes the game up again after every `presses` presses that led nowhere.
# When `pixels` showed up during the wake the key is not sent: it would leave that screen again.
def _SendKeyWaking(presses: int, pixels, variation: int):
    from automaton_commons.LibCommon import SendKey
    sent = 0

    def Send(*args, **kwargs):
        nonlocal sent
        ledNowhere = (sent > 0) and ((sent % presses) == 0)
        sent += 1
        if ledNowhere and GameWake.Wake() and IsInScreen(pixels, AFTER_WAKE_MS, variation):
            return None
        return SendKey(*args, **kwargs)

    return Send


def IsInScreen(pixels, delay: int = 1250, variation: int = 0, log=None):
    if log is None:
        log = LoggerModule.LOG_WAIT
    return Navigation.IsInScreen(pixels, delay, variation, log)


def BackToScreen(pixels, loops=10, delay=500, sleepMs=400, overshoot="", reopenKey="", variation=0):
    return Navigation.BackToScreen(pixels, loops, delay, sleepMs, overshoot, reopenKey, variation,
                                   sendKey=_SendKeyWaking(ESC_PRESSES_BEFORE_WAKE, pixels, variation))


def OpenByKey(key, pixels, from_, timeout=5000, checkMs=50, fromMs=50, settleMs=0, variation=0, attempts=3):
    return Navigation.OpenByKey(key, pixels, from_, timeout, checkMs, fromMs, settleMs, variation, attempts,
                                sendKey=_SendKeyWaking(1, pixels, variation))
