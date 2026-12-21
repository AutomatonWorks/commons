from __future__ import annotations

import threading

from automaton_commons.utils.config.IniFile import IniRead, IniReadSection
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper


class KeyCore:
    cache: dict[str, str] = {}
    # The hotkey and macro threads both read keys.
    _lock = threading.Lock()

    # KeyCore.conf / KeyCore.section were static fields read once the game's constants existed.
    @staticmethod
    def Conf() -> str:
        return FileHelper.GetConfFileLocation()

    @staticmethod
    def Section() -> str:
        return FileHelperModule.Ini.Config.Section.GAME_KEYS

    @classmethod
    def Get(cls, iniKey: str, default):
        with cls._lock:
            if iniKey in cls.cache:
                return cls.cache[iniKey]

        val = IniValidator.ValidateKey(
            IniRead(cls.Conf(), cls.Section(), iniKey, default),
            default,
        )
        with cls._lock:
            cls.cache[iniKey] = val
        return val

    # Invalid values stay out of the cache, so get applies its own default.
    # A settings save runs it again, so a changed binding replaces the old one.
    @classmethod
    def LoadKeyMap(cls) -> None:
        with cls._lock:
            cls.cache.clear()
        for rawKey, rawValue in IniReadSection(cls.Conf(), cls.Section()).items():
            key = rawKey.strip()
            value = rawValue.strip()
            if IniValidator.ValidateKey(value, "") != "":
                with cls._lock:
                    cls.cache[key] = value
