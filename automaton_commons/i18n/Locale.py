"""Localized strings (i18n).

One file per language (Lang_<code>), each a class with a STRINGS dict of id -> text.

Add a language with its file here (COMMON_LANGS, NAMES) and one in the game, listed in the game's OtherLangs.
It then shows up in the conf dropdown (Locale.languages()) automatically.
Texts shared by every game live in commons (LangCommons_<code>); the game's own file wins.
"""

from __future__ import annotations

from automaton_commons.i18n.LangCommons_de import LangCommons_de
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper

# @host: the game's Lang_en class (its STRINGS dict), assigned by the game's main.
Lang_en = None
# @host: the game's other languages, code -> its Lang_<code> class.
OtherLangs: dict[str, type] = {}


class Locale:
    DEFAULT = "en"

    COMMON_LANGS = {
        "en": LangCommons_en,
        "de": LangCommons_de,
    }

    # each language as it calls itself, for the conf dropdown; a code missing here shows as the code
    NAMES = {
        "en": "English",
        "de": "Deutsch",
    }

    # what the OCR engine calls each language
    OCR_LANGUAGES = {
        "en": "en-us",
        "de": "de-DE",
    }

    # the game language the app started with, "" until KeepGameLang
    _gameLang = ""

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
            **OtherLangs,
        }

    @classmethod
    def Lang(cls) -> str:
        return SettingsCache.Get("locale.lang", lambda: IniValidator.ValidateLanguage(
            SettingsCache.Read(cls.Conf(), cls.Section(), "language", cls.DEFAULT)))

    # The language read on screen: the app's own, English in a game with no other one.
    @classmethod
    def GameLang(cls) -> str:
        if cls._gameLang != "":
            return cls._gameLang
        return cls.Lang() if OtherLangs else cls.DEFAULT

    # A language saved during a macro is read on screen only after the restart that follows it.
    @classmethod
    def KeepGameLang(cls) -> None:
        cls._gameLang = cls.GameLang()

    @classmethod
    def OcrLanguage(cls) -> str:
        return cls.OCR_LANGUAGES[cls.GameLang()]

    @classmethod
    def Get(cls, id_: str) -> str:
        return cls._Text(cls.Lang(), id_)

    # Text as the game shows it, to look for on screen.
    @classmethod
    def GameText(cls, id_: str) -> str:
        return cls._Text(cls.GameLang(), id_)

    # A text missing in `lang` shows in English.
    @classmethod
    def _Text(cls, lang: str, id_: str) -> str:
        for strings in reversed(cls._Layers(lang)):
            if id_ in strings:
                return strings[id_]
        raise KeyError(id_)

    # Every STRINGS dict `lang` reads from, the one that wins last.
    @classmethod
    def _Layers(cls, lang: str) -> list[dict]:
        layers = []
        for code in dict.fromkeys([cls.DEFAULT, lang]):
            if code in cls.COMMON_LANGS:
                layers.append(cls.COMMON_LANGS[code].STRINGS)
            layers.append(cls.Langs()[code].STRINGS)
        return layers

    # Available language codes (langs() keys), for the conf dropdown.
    @classmethod
    def Languages(cls) -> list[str]:
        return list(cls.Langs().keys())

    # Every "gui.*" entry in the active language's STRINGS dict, prefix stripped.
    @classmethod
    def GuiStrings(cls) -> dict[str, str]:
        out = {}
        for strings in cls._Layers(cls.Lang()):
            for id_, value in strings.items():
                if id_.startswith("gui."):
                    out[id_[4:]] = value
        return out


class LocaleText:
    """A class attribute that reads as the text of `id_` in the current language."""

    def __init__(self, id_: str) -> None:
        self.id = id_

    def __get__(self, instance, owner=None) -> str:
        return Locale.Get(self.id)
