"""Stand-ins for what the game assigns to the commons' @host globals, for tests that run without a game."""

from __future__ import annotations

import pytest

from automaton_gui.FakeGame.GameConf import APP_NAME


class App:
    name = APP_NAME
    releaseRepo = "AutomatonWorks/Test-Automaton"
    gameExecutable = ""
    ZOOM_AMOUNT = 50
    exclamationColor = "0xFF0100"


class Ini:
    class Accounts:
        NAME = "Accounts"

        class Section:
            ACCOUNT = "Account"

    class Config:
        NAME = APP_NAME

        class Section:
            GENERAL = "General"
            EVENT_REMINDERS = "EventReminders"
            HOTKEYS = "Hotkeys"
            GAME_KEYS = "GameKeys"
            DEV = "Dev"

    class Save:
        NAME = APP_NAME

        class Section:
            STATE = "State"


class ResetRules:
    HOUR = 4
    WEEK_START = 2  # 1 is Sunday
    DEFAULT_REGION = "europe"
    REGION_UTC_OFFSETS = {"america": -5, "europe": 1, "asia": 8}


@pytest.fixture(autouse=True)
def macroReport(monkeypatch):
    """The report every macro starts on, assigned like the game's main does."""
    from automaton_commons.utils.login.LastUsed import LastUsed
    from automaton_commons.utils.macros import MacroStack
    from automaton_commons.utils.reporting.ReportCore import ReportCore

    # no game is open in a test, whatever runs on this PC
    monkeypatch.setattr(LastUsed, "SlotInGame", staticmethod(lambda: None))
    monkeypatch.setattr(LastUsed, "_known", None)
    report = ReportCore()
    monkeypatch.setattr(MacroStack, "GlobalReport", report)
    return report


@pytest.fixture
def host(tmp_path, monkeypatch):
    """The data folder in tmp_path and the game's constants assigned, like the game's main does."""
    from automaton_commons import LibCommon
    from automaton_commons.utils.config import IniValidator
    from automaton_commons.utils.config.SettingsCache import SettingsCache
    from automaton_commons.utils.diagnostics import DevMode
    from automaton_commons.utils.diagnostics.Logger import Logger
    from automaton_commons.utils.storage import FileHelper as FileHelperModule
    from automaton_commons.utils.storage.FileHelper import FileHelper

    monkeypatch.setattr(FileHelperModule, "App", App)
    monkeypatch.setattr(FileHelperModule, "Ini", Ini)
    monkeypatch.setattr(LibCommon, "ResetRules", ResetRules)
    monkeypatch.setattr(IniValidator, "ResetRules", ResetRules)
    monkeypatch.setattr(FileHelper, "dataDir", str(tmp_path))
    monkeypatch.setattr(FileHelper, "logDir", str(tmp_path / ".logs"))
    monkeypatch.setattr(DevMode, "CONF_FILE", str(tmp_path / f"{APP_NAME}.conf"))
    SettingsCache.Invalidate()
    yield tmp_path
    Logger.CloseLog()
    SettingsCache.Invalidate()
