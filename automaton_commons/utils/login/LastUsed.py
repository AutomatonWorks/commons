"""LastUsed: when the automaton last had each account in game, kept per slot in the .sav."""

from __future__ import annotations

import datetime

from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.utils.config.IniFile import IniApply, IniRead
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads
from yorha import WinExist


def _Now() -> datetime.datetime:
    return datetime.datetime.now().astimezone()


class LastUsed:
    KEY = "lastUsedAt"
    # (game pid, slot) of the last account known to be in game
    _known: tuple[int, int | str] | None = None

    # Only for an account known to be in game now: its credentials were typed or its UID read.
    @classmethod
    def Record(cls, slot) -> None:
        cls._known = (FileHelper.GetGamePID(), slot)
        cls.Stamp(slot)

    # The game is at the login form, so whoever was in game is not any more.
    @classmethod
    def Forget(cls) -> None:
        cls._known = None

    @classmethod
    def Stamp(cls, slot) -> None:
        cls._StampSlots([slot])

    @classmethod
    def _StampSlots(cls, slots: list) -> None:
        timestamp = int(_Now().timestamp())
        # a macro that went fine must not end in an error because the file was busy
        try:
            IniApply(FileHelper.GetSavFileLocation(), {(cls._Section(slot), cls.KEY): timestamp for slot in slots})
        except OSError as error:
            Logger.Log(f"Last use of accounts {slots} not saved: {error}", LogLevel.WARN)

    # An account with no date counts from now, so the switcher has days to show for every one.
    @classmethod
    @BatchIniReads()
    def StartCounting(cls) -> None:
        missing = [slot for slot in AccountSettings.DefinedSlots() if cls.At(slot) is None]
        if missing:
            cls._StampSlots(missing)

    # The active account while the game is open, None while it is closed.
    @staticmethod
    def SlotInGame() -> int | None:
        pid = FileHelper.GetGamePID()
        return AccountSettings.GetActive() if (pid and WinExist(f"ahk_pid {pid}")) else None

    # The account known to be in game, None when nothing tells: the active one may not be the one the game opened on.
    @classmethod
    def KnownSlot(cls) -> int | str | None:
        active = cls.SlotInGame()
        if active is None:
            return None
        pid = FileHelper.GetGamePID()
        if (cls._known is not None) and (cls._known[0] == pid):
            return cls._known[1]
        try:
            seen = AccountLaunch.IsSeenInGame(str(active))
        except Exception as error:
            Logger.Log(f"Account in game not checked for its last use: {error!r}", LogLevel.WARN)
            return None
        if not seen:
            return None
        cls._known = (pid, active)
        return active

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
