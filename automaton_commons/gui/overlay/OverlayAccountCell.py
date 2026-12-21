"""OverlayAccountCell: text of the status strip's account cell, "name - server" over "WxH ratio".

  text(clientW, clientH)   both lines
  AccountLine()             the first line of the last text(), for measuring where the indicators go
"""

from __future__ import annotations

from automaton_commons.screen.capture.LibScreen import GetAspectRatio
from automaton_commons.utils.login.AccountSettings import AccountSettings


class OverlayAccountCell:
    _layoutText = ""
    _layoutSize = ""
    _accountLine = ""

    @classmethod
    def Text(cls, clientW: int, clientH: int) -> str:
        name = str(AccountSettings.Read("AccountName", ""))
        server = str(AccountSettings.Read("Server", ""))
        accountText = (name if (name != "") else f"Acc {AccountSettings.GetActive()}") + ((" - " + server) if (server != "") else "")
        size = f"{clientW}x{clientH}"
        if size != cls._layoutSize:
            cls._layoutSize = size
            cls._layoutText = size + " " + GetAspectRatio()
        cls._accountLine = accountText
        return accountText + "\n" + cls._layoutText

    @classmethod
    def AccountLine(cls) -> str:
        return cls._accountLine
