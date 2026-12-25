from __future__ import annotations

from automaton_commons.utils.config.IniFile import IniReadSection
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper


class KeyCore:
    """The game's own keys: the active account's where it changed them, else the ones every account shares."""

    # The (file, section) pairs the keys are read from; a later one wins.
    @staticmethod
    def Sources() -> tuple[tuple[str, str], ...]:
        accountSection = FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(AccountSettings.GetActive())
        return (
            (FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GAME_KEYS),
            (FileHelper.GetAccountFileLocation(), accountSection),
        )

    # Kept in SettingsCache, so a save or an account switch applies to the very next key sent.
    @classmethod
    def Get(cls, iniKey: str, default):
        sources = cls.Sources()
        saved = SettingsCache.Get(f"keys|{sources}", lambda: cls._Load(sources))
        return saved.get(iniKey.casefold(), default)

    # Invalid values are left out, so the next source or the default applies.
    @staticmethod
    def _Load(sources: tuple[tuple[str, str], ...]) -> dict[str, str]:
        keys = {}
        for file, section in sources:
            for iniKey, rawValue in IniReadSection(file, section).items():
                value = rawValue.strip()
                if IniValidator.ValidateKey(value, "") != "":
                    keys[iniKey.casefold()] = value
        return keys
