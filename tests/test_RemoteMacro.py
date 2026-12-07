import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui import MacroMenuCore as MacroMenuCoreModule
from automaton_commons.gui.MacroMenuCore import MacroMenuCore
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils import LauncherCore as LauncherCoreModule
from automaton_commons.utils.DevMode import DevMode
from automaton_commons.utils.FileHelper import FileHelper
from automaton_commons.utils.LauncherCore import LauncherCore
from automaton_commons.utils.Logger import Logger
from automaton_commons.utils.MacroStack import MacroStack
from automaton_commons.utils.ModsToggle import ModsToggle
from automaton_commons.utils.SettingsCache import SettingsCache


@pytest.fixture
def events(host, monkeypatch, tmp_path):
    happened = []

    # like every game's EndScreen: press the end screen key, then write the end status
    class Game:
        @staticmethod
        def EndScreen(status="completed") -> None:
            happened.append("end screen " + status)
            FileHelper.WriteEndStatus(status)

    class Report:
        Clear = AddError = EndReport = staticmethod(lambda *args: None)
        Add = staticmethod(lambda text: None)

    def SlowMacro():
        time.sleep(0.2)
        happened.append("macro")

    def SelfEndingMacro():
        happened.append("macro")
        Game.EndScreen()

    class Menu(MacroMenuCore):
        @classmethod
        def Sections(cls) -> list[dict]:
            return [{"title": "Individual macros", "cols": 1, "items": [
                {"id": "claim_mail", "label": "Claim Mail", "run": SlowMacro},
                {"id": "do_hollow_zero", "label": "Do Hollow Zero", "run": SelfEndingMacro}]}]

    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, message, level: None))
    monkeypatch.setattr(DevMode, "PerfMetrics", classmethod(lambda cls: False))
    monkeypatch.setattr(ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(ModsToggle, "End", classmethod(lambda cls: None))
    monkeypatch.setattr(SettingsCache, "Invalidate", classmethod(lambda cls: None))
    monkeypatch.setattr(FileHelper, "dataDir", str(tmp_path))
    monkeypatch.setattr(MacroMenuCoreModule, "ActivateGame", lambda: None)
    monkeypatch.setattr(Locale, "Get", classmethod(lambda cls, key: key))
    monkeypatch.setattr(LauncherCoreModule, "Game", Game)
    monkeypatch.setattr(LauncherCoreModule, "GlobalReport", Report)
    monkeypatch.setattr(LauncherCoreModule, "MacroMenu", Menu)
    monkeypatch.setattr(LauncherCore, "EnterGame", classmethod(lambda cls: True))
    yield happened
    RemoteRuns.Reset()


def test_TheRemoteMacroEndsTheRunOnlyAfterTheMacroRan(events):
    LauncherCore.RunRemoteMacro("claim_mail")
    assert MacroStack.WaitUntilStopped(3000)
    assert events == ["macro", "end screen completed"]


def test_AMacroThatEndsItselfGetsNoSecondEndScreen(events):
    LauncherCore.RunRemoteMacro("do_hollow_zero")
    assert MacroStack.WaitUntilStopped(3000)
    assert events == ["macro", "end screen completed"]
