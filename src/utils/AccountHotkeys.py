"""AccountHotkeys: the Account0HK..Account9HK hotkey defs (switch to account N on the numpad).
loginClass is the game's LoginManager (a LoginCore); add the result to the entry file's HotkeyDefs."""

from __future__ import annotations

from automaton_commons.gui.StatusOverlay import StatusOverlay


class AccountHotkeys:
    KEYS = ["~NumpadIns", "~NumpadEnd", "~NumpadDown", "~NumpadPgDn", "~NumpadLeft", "~NumpadClear", "~NumpadRight",
            "~NumpadHome", "~NumpadUp", "~NumpadPgUp"]

    @classmethod
    def Build(cls, loginClass) -> list[dict]:
        defs = []
        for index, key in enumerate(cls.KEYS):
            defs.append(cls._Def(loginClass, index, key))
        return defs

    @staticmethod
    def _Def(loginClass, num: int, key: str) -> dict:
        return {"name": f"Account{num}HK", "default": key, "opt": "P10 T1",
                "func": lambda *_: StatusOverlay.RunMacro(loginClass.SwitchLabel(num),
                                                           lambda: loginClass.SwitchAccount(num))}
