"""Stand-ins for what the game assigns to the commons' @host globals, for tests that run without a game."""

from __future__ import annotations

import pytest


class App:
    name = "Test-Automaton"
    gameExecutable = ""
    ZOOM_AMOUNT = 50
    exclamationColor = "0xFF0100"


class Ini:
    class Accounts:
        NAME = "Accounts"

        class Section:
            ACCOUNT = "Account"

    class Config:
        NAME = "Test-Automaton"

        class Section:
            GENERAL = "General"
            HOTKEYS = "Hotkeys"
            GAME_KEYS = "GameKeys"
            DEV = "Dev"

    class Save:
        NAME = "Test-Automaton"


class ResetRules:
    HOUR = 4
    WEEK_START = 2  # 1 is Sunday
    DEFAULT_REGION = "europe"
    REGION_UTC_OFFSETS = {"america": -5, "europe": 1, "asia": 8}


@pytest.fixture
def host(tmp_path, monkeypatch):
    """The data folder in tmp_path and the game's constants assigned, like the game's main does."""
    from automaton_commons import LibCommon
    from automaton_commons.utils import DevMode, FileHelper as FileHelperModule, IniValidator
    from automaton_commons.utils.FileHelper import FileHelper
    from automaton_commons.utils.Logger import Logger
    from automaton_commons.utils.SettingsCache import SettingsCache

    monkeypatch.setattr(FileHelperModule, "App", App)
    monkeypatch.setattr(FileHelperModule, "Ini", Ini)
    monkeypatch.setattr(LibCommon, "ResetRules", ResetRules)
    monkeypatch.setattr(IniValidator, "ResetRules", ResetRules)
    monkeypatch.setattr(FileHelper, "dataDir", str(tmp_path))
    monkeypatch.setattr(FileHelper, "logDir", str(tmp_path / ".logs"))
    monkeypatch.setattr(DevMode, "CONF_FILE", str(tmp_path / "Test-Automaton.conf"))
    SettingsCache.Invalidate()
    yield tmp_path
    Logger.CloseLog()
    SettingsCache.Invalidate()
