"""AccountSettings: per-account settings accessor.

Daily coffee, promoter, training target, team presets and mindscapes used to
be global sections in the conf. They now live per account, inside each
[AccountN] section of the accounts ini, so every account runs with its own
values.

Which account is "active" is persisted in the conf ([General] activeAccount)
and updated whenever the account switcher logs into a different account. Every
runtime read/write of these settings goes through read()/write(), so the
active account is resolved in exactly one place.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from automaton_commons.utils.config.IniFile import IniReadSectionNames
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads
from yorha import Sleep

ACCOUNT_NUMBER = re.compile(r"0|[1-9][0-9]?")


class AccountSettings:
    MIN = 0
    MAX = 99

    _reading = threading.local()

    # The account the automaton currently runs as, clamped to MIN..MAX.
    @staticmethod
    def GetActive() -> int:
        readAs = getattr(AccountSettings._reading, "slot", None)
        if readAs is not None:
            return readAs
        return SettingsCache.Get("activeAccount", lambda: IniValidator.ValidateNumberOption(
            SettingsCache.Read(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, "activeAccount", AccountSettings.MIN),
            AccountSettings.MAX, AccountSettings.MIN))

    # `num` counts as the active account for this thread alone, to read about an account before it is logged in.
    @staticmethod
    @contextmanager
    def ReadingAs(num: int) -> Iterator[None]:
        AccountSettings._reading.slot = num
        try:
            yield
        finally:
            AccountSettings._reading.slot = None

    @staticmethod
    def SetActive(num) -> None:
        SettingsCache.Write(num, FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, "activeAccount")

    # Read/write a setting from the active account's section, or from `account`'s when given.
    # A default is always passed to IniRead so a not-yet-edited account falls back instead of throwing.
    @staticmethod
    def Read(key: str, default="", account=""):
        return SettingsCache.Read(FileHelper.GetAccountFileLocation(), AccountSettings._Section(account), key, default)

    # An account slot is set up once a mail is saved in it.
    @staticmethod
    def IsDefined(num) -> bool:
        return AccountSettings.Read("mail", "", num) != ""

    # In slot order. A slot is never reused, so ten accounts can have numbers up to MAX.
    @staticmethod
    @BatchIniReads()
    def DefinedSlots() -> list[int]:
        prefix = FileHelperModule.Ini.Accounts.Section.ACCOUNT.casefold()
        numbers = [section.casefold().removeprefix(prefix) for section in IniReadSectionNames(FileHelper.GetAccountFileLocation())
                   if section.casefold().startswith(prefix)]
        slots = sorted({int(number) for number in numbers if ACCOUNT_NUMBER.fullmatch(number)})
        return [slot for slot in slots if AccountSettings.IsDefined(slot)]

    # What the user calls the account; an unnamed one goes by its number.
    @staticmethod
    def DisplayName(num) -> str:
        from automaton_commons.i18n.Locale import Locale

        name = str(AccountSettings.Read("AccountName", "", num))
        return name if (name != "") else Locale.Get("login.account_n").replace("{n}", str(num))

    @staticmethod
    def Write(value, key: str, account="") -> None:
        Sleep(15)
        SettingsCache.Write(value, FileHelper.GetAccountFileLocation(), AccountSettings._Section(account), key)

    @staticmethod
    def _Section(account="") -> str:
        if account == "":
            account = AccountSettings.GetActive()
        return FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(account)
