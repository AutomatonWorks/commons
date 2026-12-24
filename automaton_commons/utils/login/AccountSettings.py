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

from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import Sleep


class AccountSettings:
    MIN = 0
    MAX = 99
    MAX_COUNT = 10

    # The account the automaton currently runs as, clamped to MIN..MAX.
    @staticmethod
    def GetActive() -> int:
        return SettingsCache.Get("activeAccount", lambda: IniValidator.ValidateNumberOption(
            IniRead(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, "activeAccount", AccountSettings.MIN),
            AccountSettings.MAX, AccountSettings.MIN))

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

    # What the user calls the account; an unnamed one goes by its number.
    @staticmethod
    def DisplayName(num) -> str:
        from automaton_commons.i18n.Locale import Locale

        name = str(AccountSettings.Read("AccountName", "", num))
        return name if (name != "") else Locale.Get("login.account_n").replace("{n}", str(num))

    @staticmethod
    def Write(value, key: str) -> None:
        Sleep(15)
        SettingsCache.Write(value, FileHelper.GetAccountFileLocation(), AccountSettings._Section(), key)

    @staticmethod
    def _Section(account="") -> str:
        if account == "":
            account = AccountSettings.GetActive()
        return FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(account)
