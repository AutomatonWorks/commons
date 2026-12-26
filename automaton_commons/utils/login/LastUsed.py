"""LastUsed: when the automaton last had each account in game, kept per slot in the .sav."""

from __future__ import annotations

import datetime

from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.config.IniFile import IniRead, IniWrite
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import WinExist


def _Now() -> datetime.datetime:
    return datetime.datetime.now().astimezone()


class LastUsed:
    KEY = "lastUsedAt"

    @classmethod
    def Record(cls, slot) -> None:
        # a macro that went fine must not end in an error because the file was busy
        try:
            IniWrite(int(_Now().timestamp()), FileHelper.GetSavFileLocation(), cls._Section(slot), cls.KEY)
        except OSError as error:
            Logger.Log(f"Last use of account {slot} not saved: {error}", LogLevel.WARN)

    # An account with no date counts from now, so the switcher has days to show for every one.
    @classmethod
    def StartCounting(cls) -> None:
        for slot in range(AccountSettings.MAX_COUNT):
            if AccountSettings.IsDefined(slot) and (cls.At(slot) is None):
                cls.Record(slot)

    # The active account while the game is open, None while it is closed.
    @staticmethod
    def SlotInGame() -> int | None:
        pid = FileHelper.GetGamePID()
        return AccountSettings.GetActive() if (pid and WinExist(f"ahk_pid {pid}")) else None

    # In local time, None for an account with no date yet.
    @classmethod
    def At(cls, slot) -> datetime.datetime | None:
        saved = IniRead(FileHelper.GetSavFileLocation(), cls._Section(slot), cls.KEY, "")
        if not (saved.isascii() and saved.isdecimal()):
            return None
        return datetime.datetime.fromtimestamp(int(saved)).astimezone()

    # "last used: 3d ago", counted in calendar days, and the moment in words; both "" when unknown.
    @classmethod
    def Texts(cls, slot) -> tuple[str, str]:
        at = cls.At(slot)
        if at is None:
            return "", ""
        days = (_Now().date() - at.date()).days
        ago = (Locale.Get("account_selector.last_used").replace("{days}", str(days)) if (days > 0)
               else Locale.Get("account_selector.last_used_today"))
        moment = f"{at:%A}, {at.day} {at:%B} {at.year}"
        exact = Locale.Get("account_selector.last_used_at").replace("{date}", moment).replace("{time}", f"{at:%H:%M}")
        return ago, exact

    @staticmethod
    def _Section(slot) -> str:
        return FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(slot)
