from __future__ import annotations

from collections.abc import Callable

from automaton_commons.gui.overlay.OverlayMessage import OverlayMessage
from automaton_commons.screen.capture.LibScreen import _GameWinTitle
from yorha import Sleep, TickCount, WinActive


class HumanWait:
    TIMEOUT_MS = 1800000

    # Shows the message on the overlay until the popup is gone or the timeout runs out. Returns true when the popup is still there.
    # `stillOpen` tells a popup that only changed its look from one that is gone.
    @classmethod
    def ForPopup(cls, popup, message: str, stillOpen: Callable[[], bool] = lambda: False) -> bool:
        OverlayMessage.Attention(message)
        deadline = TickCount() + cls.TIMEOUT_MS
        while TickCount() < deadline:
            # reads see the active window: with another one in front the popup only looks gone
            if (not popup.Wait(500)) and cls._GameInFront() and (not stillOpen()):
                break
            Sleep(1000)
        OverlayMessage.ClearAttention()
        return popup.Wait(50) or stillOpen()

    @staticmethod
    def _GameInFront() -> bool:
        title = _GameWinTitle()
        return (not title) or bool(WinActive(title))
