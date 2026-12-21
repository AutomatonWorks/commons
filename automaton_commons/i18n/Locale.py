"""Localized strings (i18n).

One file per language (Lang_<code>), each a class with a STRINGS dict of id -> text.

Add a language by adding its file and adding one langs() entry.
It then shows up in the conf dropdown (Locale.languages()) automatically.
Texts shared by every game live in commons (LangCommons_<code>); the game's own file wins.
"""

from __future__ import annotations

from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper

# @host: the game's Lang_en class (its STRINGS dict), assigned by the game's main.
Lang_en = None


class Locale:
    DEFAULT = "en"

    COMMON_LANGS = {
        "en": LangCommons_en,
    }

    # each language as it calls itself, for the conf dropdown; a code missing here shows as the code
    NAMES = {
        "en": "English",
    }

    # Locale.conf / Locale.section / Locale.LANGS / Locale.LANG were static fields in AHK, evaluated once the
    # game's constants existed; they are read when called here because the game assigns them after import.
    @staticmethod
    def Conf() -> str:
        return FileHelper.GetConfFileLocation()

    @staticmethod
    def Section() -> str:
        return FileHelperModule.Ini.Config.Section.GENERAL

    # lang code -> the class holding that language's STRINGS dict.
    @staticmethod
    def Langs() -> dict:
        return {
            "en": Lang_en,
        }

    @classmethod
    def Lang(cls) -> str:
        return SettingsCache.Get("locale.lang", lambda: IniValidator.ValidateLanguage(
            SettingsCache.Read(cls.Conf(), cls.Section(), "language", cls.DEFAULT)))

    @classmethod
    def Get(cls, id_: str) -> str:
        strings = cls.Langs()[cls.Lang()].STRINGS
        return strings[id_] if (id_ in strings) else cls._CommonStrings()[id_]

    @classmethod
    def _CommonStrings(cls) -> dict:
        lang = cls.Lang()
        return (cls.COMMON_LANGS[lang] if (lang in cls.COMMON_LANGS) else cls.COMMON_LANGS[cls.DEFAULT]).STRINGS

    # Available language codes (langs() keys), for the conf dropdown.
    @classmethod
    def Languages(cls) -> list[str]:
        return list(cls.Langs().keys())

    # Every "gui.*" entry in the active language's STRINGS dict, prefix stripped.
    @classmethod
    def GuiStrings(cls) -> dict[str, str]:
        out = {}
        for strings in [cls._CommonStrings(), cls.Langs()[cls.Lang()].STRINGS]:
            for id_, value in strings.items():
                if id_.startswith("gui."):
                    out[id_[4:]] = value
        return out
