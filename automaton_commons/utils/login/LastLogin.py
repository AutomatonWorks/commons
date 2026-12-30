"""LastLogin: which account a closed game most likely opens with, from our own record of the last UID and the trace the
game leaves on disk. Only a hint to save a login: the UID in game has the last word (AccountLaunch)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from automaton_commons.utils.config.IniFile import IniApply, IniRead, IniReadSectionNames
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads


@dataclass(frozen=True)
class SavedLogin:
    uid: str
    # epoch seconds, None when the source does not tell
    at: float | None = None

    # Logs get shared, so they never hold a whole UID.
    def __str__(self) -> str:
        return f"..{self.uid[-2:]}"


class LastLogin:
    UID_KEY = "lastUid"
    TIME_KEY = "lastUidAt"

    @classmethod
    def Record(cls, uid) -> None:
        uid = str(uid)
        if not cls._IsNumber(uid):
            return
        login = SavedLogin(uid, int(time.time()))
        section = FileHelperModule.Ini.Save.Section.STATE
        IniApply(FileHelper.GetSavFileLocation(), {(section, cls.UID_KEY): login.uid, (section, cls.TIME_KEY): login.at})
        Logger.Log(f"Account in game: {cls._Name(login)}", LogLevel.DEBUG)

    @classmethod
    @BatchIniReads()
    def Recorded(cls) -> SavedLogin | None:
        file = FileHelper.GetSavFileLocation()
        section = FileHelperModule.Ini.Save.Section.STATE
        uid = IniRead(file, section, cls.UID_KEY, "")
        at = IniRead(file, section, cls.TIME_KEY, "")
        return SavedLogin(uid, int(at)) if (cls._IsNumber(uid) and cls._IsNumber(at)) else None

    # The UID, or "" when it cannot be told. Our record alone does not count: it misses every login made without us.
    @classmethod
    @BatchIniReads()
    def Likely(cls, gameLogin: SavedLogin | None) -> str:
        recorded = cls.Recorded()
        likely = cls._Newest(recorded, gameLogin)
        Logger.Log(f"Last account: {cls._Name(recorded)} by our record, {cls._Name(gameLogin)} by the game, "
                   f"most likely {cls._Name(likely)}", LogLevel.DEBUG)
        return likely.uid if likely else ""

    # The account slot that holds the UID, "" when none does.
    @staticmethod
    @BatchIniReads()
    def SlotOf(uid: str) -> str:
        file = FileHelper.GetAccountFileLocation()
        prefix = FileHelperModule.Ini.Accounts.Section.ACCOUNT.casefold()
        for section in IniReadSectionNames(file):
            slot = section.casefold().removeprefix(prefix)
            if slot.isdecimal() and (str(IniRead(file, section, "uid", "")) == uid):
                return slot
        return ""

    # What the user calls the account; a UID that is in no slot goes by its last digits.
    @classmethod
    def _Name(cls, login: SavedLogin | None) -> str:
        if login is None:
            return "unknown"
        slot = cls.SlotOf(login.uid)
        return AccountSettings.DisplayName(slot) if slot else str(login)

    @staticmethod
    def _Newest(recorded: SavedLogin | None, gameLogin: SavedLogin | None) -> SavedLogin | None:
        if (gameLogin is None) or (recorded is None) or (recorded.uid == gameLogin.uid):
            return gameLogin
        if gameLogin.at is None:
            return None
        return gameLogin if (gameLogin.at > recorded.at) else recorded

    @staticmethod
    def _IsNumber(text: str) -> bool:
        return text.isascii() and text.isdecimal()
