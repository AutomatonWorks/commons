"""Navigation between screens. A screen is a PixelDef (or AllOf/AnyOf), and a bare list is read as AllOf."""

from __future__ import annotations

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


def IsInScreen(pixels, delay: int = 1250, variation: int = 0, log=None):
    if log is None:
        log = LoggerModule.LOG_WAIT
    return Navigation.IsInScreen(pixels, delay, variation, log)


def BackToScreen(pixels, loops=10, delay=500, sleepMs=400, overshoot="", reopenKey="", variation=0):
    from automaton_commons.LibCommon import SendKey
    return Navigation.BackToScreen(pixels, loops, delay, sleepMs, overshoot, reopenKey, variation, sendKey=SendKey)


def OpenByKey(key, pixels, from_, timeout=5000, checkMs=50, fromMs=50, settleMs=0, variation=0, attempts=3):
    from automaton_commons.LibCommon import SendKey
    return Navigation.OpenByKey(key, pixels, from_, timeout, checkMs, fromMs, settleMs, variation, attempts,
                                sendKey=SendKey)
