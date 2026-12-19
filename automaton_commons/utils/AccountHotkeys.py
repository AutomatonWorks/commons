"""AccountHotkeys: the Account0HK..Account9HK hotkey defs (switch to account N on the numpad).
loginClass is the game's LoginManager (a LoginCore); add the result to the entry file's HotkeyDefs."""

from __future__ import annotations

from automaton_commons.gui.StatusOverlay import StatusOverlay
from automaton_commons.utils.AccountSettings import AccountSettings
from automaton_commons.utils.Logger import Logger, LogLevel


class AccountHotkeys:
    KEYS = ["~NumpadIns", "~NumpadEnd", "~NumpadDown", "~NumpadPgDn", "~NumpadLeft", "~NumpadClear", "~NumpadRight",
            "~NumpadHome", "~NumpadUp", "~NumpadPgUp"]

    @classmethod
    def Build(cls, loginClass) -> list[dict]:
        defs = []
        for index, key in enumerate(cls.KEYS):
            defs.append(cls._Def(loginClass, index, key))
        return defs

    @classmethod
    def _Def(cls, loginClass, num: int, key: str) -> dict:
        return {"name": f"Account{num}HK", "default": key, "opt": "P10 T1",
                "func": lambda *_: cls._Switch(loginClass, num)}

    # Checked before the macro starts: for an empty slot or outside the login prompt no macro runs, so the overlay never
    # shows the switch.
    @staticmethod
    def _Switch(loginClass, num: int) -> None:
        if not AccountSettings.IsDefined(num):
            Logger.Log(f"Account {num} hotkey ignored: no account saved in that slot", LogLevel.VERBOSE)
            return
        if not loginClass.IsShown(loginClass.LoginBox(), 1):
            Logger.Log(f"Account {num} hotkey ignored: not in the login prompt", LogLevel.VERBOSE)
            return
        StatusOverlay.RunMacro(loginClass.SwitchLabel(num), lambda: loginClass.SwitchAccount(num))
