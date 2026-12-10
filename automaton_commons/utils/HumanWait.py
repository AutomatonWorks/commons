from __future__ import annotations

from automaton_commons.gui.OverlayMessage import OverlayMessage
from yorha import Sleep, TickCount


class HumanWait:
    TIMEOUT_MS = 1800000

    # Shows the message on the overlay until the popup is gone or the timeout runs out. Returns true when the popup is still there.
    @classmethod
    def ForPopup(cls, popup, message: str) -> bool:
        OverlayMessage.Attention(message)
        deadline = TickCount() + cls.TIMEOUT_MS
        while popup.Wait(500) and (TickCount() < deadline):
            Sleep(1000)
        OverlayMessage.ClearAttention()
        return popup.Wait(50)
