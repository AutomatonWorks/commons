"""AccountSelectorCore: the window that lists the saved accounts and switches to the one picked.

Opened by AccountSelectorHK, and over the macro menu by the Account switcher button next to its account dropdown (see
MacroMenuCore). From the login prompt the pick logs straight in; in game it logs out first.

@host AccountDetails: the game's fn(slot) -> {"lines": [[label, value]], "image": path, "caption": [line, line]}
describing what that account's runs are set to, or None when the game has nothing to show.
"""

from __future__ import annotations

import threading

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.overlay.OverlayLegend import OverlayLegend
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch import LauncherCore
from automaton_commons.utils.login.AccountHotkeys import AccountHotkeys
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper

# @host: the game's account details fn (see the module docstring).
AccountDetails = None

MAIL_SHOWN_CHARS = 3
# shorter names than this keep only their first MAIL_SHOWN_CHARS: their end would give the rest away
MAIL_MIN_FOR_ENDS = 10
NUMPAD_NAMES = {
    "NumpadIns": "Num 0", "NumpadEnd": "Num 1", "NumpadDown": "Num 2", "NumpadPgDn": "Num 3", "NumpadLeft": "Num 4",
    "NumpadClear": "Num 5", "NumpadRight": "Num 6", "NumpadHome": "Num 7", "NumpadUp": "Num 8", "NumpadPgUp": "Num 9",
}


# The part before the @ keeps its first and last 3 characters (only the first 3 when it is short); the domain shows.
def MaskMail(mail: str) -> str:
    name, at, domain = mail.partition("@")
    if len(name) <= MAIL_SHOWN_CHARS:
        return mail
    shownEnd = name[-MAIL_SHOWN_CHARS:] if (len(name) >= MAIL_MIN_FOR_ENDS) else ""
    hidden = len(name) - MAIL_SHOWN_CHARS - len(shownEnd)
    return name[:MAIL_SHOWN_CHARS] + ("*" * hidden) + shownEnd + at + domain


class AccountSelectorCore:
    _showing = False
    _showingLock = threading.Lock()

    # The hotkey blocks until the user picks, so the window gets its own thread rather than the hotkey dispatcher's.
    @classmethod
    def ShowInThread(cls, *_) -> None:
        threading.Thread(target=cls.Show, name="account-selector", daemon=True).start()

    # Opens the selector (blocking) and switches to the account picked.
    @classmethod
    def Show(cls) -> None:
        if not GuiBridge.IsConnected():
            Logger.Log("GUI host not connected; cannot open the account selector.", LogLevel.WARN)
            return
        with cls._showingLock:
            alreadyShowing = cls._showing or GuiBridge.WaitingOnWindow()
            if not alreadyShowing:
                cls._showing = True
        if alreadyShowing:
            GuiBridge.ActivateHostWindow()
            return
        try:
            reply = GuiBridge.RequestWhileShown("show_accounts", cls.Payload())
        finally:
            cls._showing = False
        if GuiBridge.JsonStr(reply, "type") != "account_chosen":
            return
        cls.SwitchTo(GuiBridge.JsonNum(reply, "slot"))

    @classmethod
    def SwitchTo(cls, slot: int) -> None:
        Logger.Log(f"Account chosen in the selector: {slot}", LogLevel.DEBUG)
        login = LauncherCore.LoginManager

        def Switch() -> None:
            ActivateGame()
            login.SwitchToAccount(slot)

        StatusOverlay.RunMacro(login.SwitchLabel(slot), Switch)

    @classmethod
    def Payload(cls) -> dict:
        return {"accounts": cls.Accounts(), "strings": {
            "heading": Locale.Get("account_selector.heading"),
            "logged_in": Locale.Get("account_selector.logged_in"),
            "cancel": Locale.Get("account_selector.cancel"),
        }}

    # Every slot with an account saved, in slot order.
    @classmethod
    def Accounts(cls) -> list[dict]:
        active = AccountSettings.GetActive()
        accounts = []
        for slot in range(AccountSettings.MAX_COUNT):
            if not AccountSettings.IsDefined(slot):
                continue
            accounts.append({
                "slot": slot,
                "name": AccountSettings.Read("AccountName", "", slot) or Locale.Get("login.account_n").replace("{n}", str(slot)),
                "mail": MaskMail(AccountSettings.Read("mail", "", slot)),
                "key": cls._KeyLabel(slot),
                "current": slot == active,
                "details": AccountDetails(slot) if AccountDetails else None,
            })
        return accounts

    @staticmethod
    def _KeyLabel(slot: int) -> str:
        raw = str(IniRead(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.HOTKEYS,
                          f"Account{slot}HK", AccountHotkeys.KEYS[slot]))
        if (raw == "") or (raw.lower() == "unassigned"):
            return ""
        key = OverlayLegend.FormatKey(raw)
        return NUMPAD_NAMES.get(key, key)
