"""LastCounts: item counts last read in game, kept per account in the .sav, for the manager to show as approximate.

The game names them in App.lastCounts and lists <name>Count and <name>At under Account in its .sav schema.
"""

from __future__ import annotations

import time

from automaton_commons.utils.config.IniFile import IniApply, IniReadSection
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper


class LastCounts:
    # For the active account, the one the locks count for too.
    @classmethod
    def Record(cls, name: str, count: int) -> None:
        section = cls._Section(AccountSettings.GetActive())
        # a run must not end in an error because the file was busy
        try:
            IniApply(FileHelper.GetSavFileLocation(),
                     {(section, f"{name}Count"): count, (section, f"{name}At"): int(time.time())})
        except OSError as error:
            Logger.Log(f"Last count of {name} not saved: {error}", LogLevel.WARN)

    # {name: {"count", "at": epoch seconds}}, without the ones never read
    @classmethod
    def Of(cls, slot) -> dict[str, dict[str, int]]:
        names = getattr(FileHelperModule.App, "lastCounts", ())
        if not names:
            return {}
        saved = IniReadSection(FileHelper.GetSavFileLocation(), cls._Section(slot))
        texts = {name: (saved.get(f"{name}Count", ""), saved.get(f"{name}At", "")) for name in names}
        return {name: {"count": int(count), "at": int(at)} for name, (count, at) in texts.items()
                if (count.isascii() and count.isdecimal() and at.isascii() and at.isdecimal())}

    @staticmethod
    def _Section(slot) -> str:
        return FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(slot)
