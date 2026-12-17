"""Navigation between screens. A screen is a PixelDef (or AllOf/AnyOf), and a bare list is read as AllOf."""

from __future__ import annotations

from automaton_commons.utils import Logger as LoggerModule
from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import Sleep


class ScreenNavError(RuntimeError):
    pass


def ScreenOf(pixels):
    from automaton_commons.types.PixelGroup import AllOf
    return AllOf(*pixels) if isinstance(pixels, (list, tuple)) else pixels


def ScreenName(pixels) -> str:
    screen = ScreenOf(pixels)
    return screen.name if hasattr(screen, "name") else screen._name


def IsInScreen(pixels, delay: int = 1250, variation: int = 0, log=None):
    if log is None:
        log = LoggerModule.LOG_WAIT
    return ScreenOf(pixels).Wait(delay, variation, log)


# How long a screen is given to finish drawing after its pixels show, before it is clicked
SETTLE_MS = 100
# Generous waits for slow PCs: a menu or button showing up, and a loading screen ending
UI_TIMEOUT_MS = 5000
LOAD_TIMEOUT_MS = 30000


# Waits for `pixels` with a generous `timeout` for loads and slow PCs, then lets the screen settle.
# Use it instead of a fixed Sleep: it goes on as soon as the screen shows.
def WaitSettled(pixels, timeout: int, variation: int = 0) -> bool:
    if not IsInScreen(pixels, timeout, variation):
        return False
    Sleep(SETTLE_MS)
    return True


# Waits until `pixels` is no longer on screen; False when it is still there after `timeout`. For a load that
# starts a moment after its key: the old screen lingers, and waiting for the next one right away would match it.
def WaitGone(pixels, timeout: int, variation: int = 0) -> bool:
    from yorha import Checkpoint, TickCount
    screen = ScreenOf(pixels)
    start = TickCount()
    while screen.Wait(1, variation, False):
        Checkpoint()
        if (TickCount() - start) >= timeout:
            return False
    return True


# Presses Esc until `pixels` is on screen (`variation` applies to `pixels` only). Reaching `overshoot` (the screen Esc leads out to) reopens `pixels` with `reopenKey`.
def BackToScreen(pixels, loops: int = 10, delay: int = 500, sleepMs: int = 400, overshoot="", reopenKey: str = "",
                   variation: int = 0) -> bool:
    from automaton_commons.LibCommon import SendKey
    Logger.Log(f"+=+=+ BackToScreen {ScreenName(pixels)} +=+=+", LogLevel.DEBUG)
    if IsInScreen(pixels, 100, variation):
        return True
    for _ in range(loops):
        if (overshoot != "") and IsInScreen(overshoot, 50):
            if reopenKey == "":
                raise ScreenNavError(f"Went past {ScreenName(pixels)} into {ScreenName(overshoot)}")
            return OpenByKey(reopenKey, pixels, overshoot, 5000, 50, 50, 0, variation)
        SendKey("Esc")
        Sleep(sleepMs)
        if IsInScreen(pixels, delay, variation):
            return True
    raise ScreenNavError(f"Couldn't get back to {ScreenName(pixels)}")


# Presses `key` from the `from_` screen and waits for `pixels`. Does nothing when `pixels` is already on screen.
# checkMs is the already-open check, fromMs the wait for `from_`, timeout the wait after each of the `attempts` presses
# (the game drops keys right after a load).
def OpenByKey(key: str, pixels, from_, timeout: int = 5000, checkMs: int = 50, fromMs: int = 50, settleMs: int = 0,
                variation: int = 0, attempts: int = 3) -> bool:
    from automaton_commons.LibCommon import SendKeyUntil
    Logger.Log(f"+=+=+ OpenByKey {ScreenName(pixels)} +=+=+", LogLevel.DEBUG)
    if IsInScreen(pixels, checkMs, variation):
        return True
    if not IsInScreen(from_, fromMs):
        raise ScreenNavError(f"Can't open {ScreenName(pixels)} from here")
    if not SendKeyUntil(key, pixels, timeout, attempts, variation):
        raise ScreenNavError(f"Couldn't open {ScreenName(pixels)}")
    Sleep(settleMs)
    return True
