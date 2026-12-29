"""Restarts the app once a settings save changed the language: open windows, the tray and loaded names keep the old one."""

from __future__ import annotations

import os
from collections.abc import Callable

from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.macros.MacroStack import MacroStack
from yorha import SetTimer

# Tells the restarted app to open the launch menu, whatever launch mode the conf holds
SHOW_MENU_ENV = "AUTOMATON_SHOW_MENU"
MACRO_POLL_MS = 1000


class LanguageChange:
    _language = ""
    _waiting = False

    # Runs at startup and after every settings save.
    @classmethod
    def Check(cls, restart: Callable[[], None]) -> None:
        if cls._language == "":
            cls._language = Locale.Lang()
            Locale.KeepGameLang()
        elif not cls._waiting:
            cls._RestartWhenIdle(restart)

    @classmethod
    def _RestartWhenIdle(cls, restart: Callable[[], None]) -> None:
        cls._waiting = (Locale.Lang() != cls._language) and MacroStack.Active()
        if cls._waiting:
            SetTimer(lambda: cls._RestartWhenIdle(restart), -MACRO_POLL_MS)
            return
        if Locale.Lang() == cls._language:
            return
        cls._language = Locale.Lang()
        Logger.Log(f"Language changed to {cls._language}: restarting", LogLevel.INFO)
        os.environ[SHOW_MENU_ENV] = "1"
        restart()

    # True once in an app that restarted for its language.
    @staticmethod
    def TakeShowMenu() -> bool:
        return os.environ.pop(SHOW_MENU_ENV, "") != ""
