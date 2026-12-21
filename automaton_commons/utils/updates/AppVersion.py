"""get(): the game's VERSION file, <game version>.<our counter> (e.g. 3.2.14), edited by hand.
commons(): the VERSION file of automaton-commons itself.
AssertCommons(minimum): stops the app when the commons next to it is older than the game needs.
"""

from __future__ import annotations

import os

from automaton_commons.utils.storage import FileHelper

# @host: the game's VERSION file path, assigned by the game's main.
VERSION_FILE = None

_COMMONS_VERSION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "VERSION")


def _VerCompare(a: str, b: str) -> int:
    """VerCompare for dotted numeric versions: <0, 0 or >0."""
    left = [int(part) if part.isdigit() else 0 for part in a.split(".")]
    right = [int(part) if part.isdigit() else 0 for part in b.split(".")]
    length = max(len(left), len(right))
    left += [0] * (length - len(left))
    right += [0] * (length - len(right))
    return (left > right) - (left < right)


class AppVersion:

    _value = ""
    _commons = ""

    @classmethod
    def Get(cls) -> str:
        if cls._value == "":
            cls._value = cls._Read(VERSION_FILE)
        return cls._value

    @classmethod
    def Commons(cls) -> str:
        if cls._commons == "":
            cls._commons = cls._Read(_COMMONS_VERSION_FILE)
        return cls._commons

    @classmethod
    def AssertCommons(cls, minimum: str) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.i18n.Locale import Locale
        from automaton_commons.utils.updates.Manifest import Manifest

        if _VerCompare(cls.Commons(), minimum) >= 0:
            return
        if Manifest.IsExportRun():
            raise SystemExit(1)
        message = Locale.Get("commons.outdated.message").replace("{app}", FileHelper.App.name)
        message = message.replace("{minimum}", minimum)
        message = message.replace("{current}", cls.Commons())
        GuiBridge.Alert(message, Locale.Get("commons.outdated.title"))
        raise SystemExit(1)

    @staticmethod
    def _Read(path) -> str:
        if (not path) or (not os.path.isfile(path)):
            return "?"
        with open(path, encoding="utf-8") as file:
            return file.read().strip(" \t\r\n")
