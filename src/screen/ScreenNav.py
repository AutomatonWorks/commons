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
# checkMs is the already-open check, fromMs the wait for `from_`, timeout the wait after the key.
def OpenByKey(key: str, pixels, from_, timeout: int = 5000, checkMs: int = 50, fromMs: int = 50, settleMs: int = 0,
                variation: int = 0) -> bool:
    from automaton_commons.LibCommon import SendKey
    Logger.Log(f"+=+=+ OpenByKey {ScreenName(pixels)} +=+=+", LogLevel.DEBUG)
    if IsInScreen(pixels, checkMs, variation):
        return True
    if not IsInScreen(from_, fromMs):
        raise ScreenNavError(f"Can't open {ScreenName(pixels)} from here")
    SendKey(key)
    if not IsInScreen(pixels, timeout, variation):
        raise ScreenNavError(f"Couldn't open {ScreenName(pixels)}")
    Sleep(settleMs)
    return True
