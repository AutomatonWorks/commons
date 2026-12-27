"""Keys the automaton answers on game menus (key hints), set in the QoL buttons tab."""

from __future__ import annotations

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.hotkeys.KeyCore import KeyCore
from automaton_commons.utils.storage.FileHelper import FileHelper


class _KeyProperty:
    # AHK static `=>` property: read on every access through KeyCore.get (which caches the ini value)
    def __init__(self, iniKey: str, default: str) -> None:
        self._iniKey = iniKey
        self._default = default

    def __get__(self, instance, owner):
        return owner.Get(self._iniKey, self._default)


class QoLKey(KeyCore):
    @staticmethod
    def Sources() -> tuple[tuple[str, str], ...]:
        return ((FileHelper.GetConfFileLocation(), "QoLKeys"),)

    @classmethod
    def IsEnabled(cls) -> bool:
        [(file, section)] = cls.Sources()
        return IniValidator.ValidateBool(SettingsCache.Read(file, section, "qol_enabled", 1))

    Up = _KeyProperty("qol_up", "w")
    Down = _KeyProperty("qol_down", "s")
    Left = _KeyProperty("qol_left", "a")
    Right = _KeyProperty("qol_right", "d")
    Previous = _KeyProperty("qol_previous", "q")
    Next = _KeyProperty("qol_next", "e")
    Decrease = _KeyProperty("qol_decrease", "1")
    Increase = _KeyProperty("qol_increase", "3")
    MainAction = _KeyProperty("qol_main_action", "f")
    SecondAction = _KeyProperty("qol_second_action", "r")
    ThirdAction = _KeyProperty("qol_third_action", "t")

    # One key cap of a hint, labelled with the key the user set.
    @staticmethod
    def Cap(key: str, arrow: str = "") -> dict:
        cap = {"key": key, "label": key.upper()}
        if arrow != "":
            cap["arrow"] = arrow
        return cap
