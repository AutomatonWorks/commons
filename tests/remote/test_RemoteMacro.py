import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.menus import MacroMenuCore as MacroMenuCoreModule
from automaton_commons.gui.menus.MacroMenuCore import MacroMenuCore
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.launch import GameLaunch as GameLaunchModule
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule
from automaton_commons.utils.launch.LauncherCore import LauncherCore
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.reporting import ReportCore as ReportCoreModule
from automaton_commons.utils.reporting.ReportCore import ReportCore
from automaton_commons.utils.storage.FileHelper import FileHelper


@pytest.fixture
def events(host, monkeypatch, tmp_path):
    happened = []
    report = ReportCore()

    # like every game's EndScreen: press the end screen key, then write the end status the report allows
    class Game:
        @staticmethod
        def EndScreen(status="completed") -> None:
            status = report.EndStatus(status)
            happened.append("end screen " + status)
            FileHelper.WriteEndStatus(status)

    def SlowMacro():
        time.sleep(0.2)
        happened.append("macro")

    def SelfEndingMacro():
        happened.append("macro")
        Game.EndScreen()
        report.EndReport()

    def MacroThatSwallowsAnError():
        report.AddError(RuntimeError("OCR missed"))
        happened.append("macro")

    class Menu(MacroMenuCore):
        @classmethod
        def Sections(cls) -> list[dict]:
            return [{"title": "Individual macros", "cols": 1, "items": [
                {"id": "claim_mail", "label": "Claim Mail", "run": SlowMacro},
                {"id": "do_hollow_zero", "label": "Do Hollow Zero", "run": SelfEndingMacro},
                {"id": "do_dailies", "label": "Do dailies", "run": MacroThatSwallowsAnError}]}]

    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, message, level: None))
    monkeypatch.setattr(DevMode, "PerfMetrics", classmethod(lambda cls: False))
    monkeypatch.setattr(ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(ModsToggle, "End", classmethod(lambda cls: None))
    monkeypatch.setattr(SettingsCache, "Invalidate", classmethod(lambda cls: None))
    monkeypatch.setattr(FileHelper, "dataDir", str(tmp_path))
    monkeypatch.setattr(MacroMenuCoreModule, "ActivateGame", lambda: None)
    monkeypatch.setattr(Locale, "Get", classmethod(lambda cls, key: key))
    monkeypatch.setattr(ReportCoreModule, "CONF_FILE", FileHelper.GetConfFileLocation())
    monkeypatch.setattr(GuiBridge, "Report", classmethod(lambda cls, payload, text: happened.append("report")))
    monkeypatch.setattr(GuiBridge, "Strings", classmethod(lambda cls: {}))
    monkeypatch.setattr(GuiBridge, "Alert", classmethod(lambda cls, *args: happened.append("alert")))
    monkeypatch.setattr(LauncherCoreModule, "Game", Game)
    monkeypatch.setattr(LauncherCoreModule, "GlobalReport", report)
    monkeypatch.setattr(LauncherCoreModule, "MacroMenu", Menu)
    monkeypatch.setattr(LauncherCore, "EnterGame", classmethod(lambda cls: True))
    yield happened
    RemoteRuns.Reset()


def _RemoteRun(monkeypatch) -> None:
    monkeypatch.setattr(RemoteRuns, "IsRemoteRun", classmethod(lambda cls: True))


def _Written(monkeypatch) -> list:
    written = []
    monkeypatch.setattr(FileHelper, "WriteEndStatus", classmethod(lambda cls, status="completed", action="": written.append(status)))
    return written


def test_TheRemoteMacroEndsTheRunOnlyAfterTheMacroRan(events):
    LauncherCore.RunRemoteMacro("claim_mail")
    assert MacroStack.WaitUntilStopped(3000)
    assert events == ["macro", "end screen completed", "report"]


def test_AMacroThatEndsItselfGetsNoSecondEndScreenNorReport(events):
    LauncherCore.RunRemoteMacro("do_hollow_zero")
    assert MacroStack.WaitUntilStopped(3000)
    assert events == ["macro", "end screen completed", "report"]


def test_AMacroThatSwallowedAnErrorEndsAsAnError(events):
    LauncherCore.RunRemoteMacro("do_dailies")
    assert MacroStack.WaitUntilStopped(3000)
    assert events == ["macro", "end screen error", "report"]


def test_AManagerRunWhoseGameNeverStartsAsksNobody(events, monkeypatch):
    _RemoteRun(monkeypatch)
    written = _Written(monkeypatch)
    monkeypatch.setattr(LauncherCoreModule.GameLaunch, "ATTEMPTS", 1)
    monkeypatch.setattr(GameLaunchModule, "WaitForGameProcess", lambda: False)
    monkeypatch.setattr(GameLaunchModule.GameLaunch, "_AskAfterFailure", classmethod(lambda cls: events.append("asked")))
    monkeypatch.setattr(LauncherCore, "LaunchGame", classmethod(lambda cls: None))
    LauncherCore.OpenGame()
    assert "asked" not in events
    assert written == ["error"]


@pytest.mark.parametrize("gameExe", ["", "D:/nowhere/Game.exe"])
def test_AManagerRunWithoutAGameExeEndsAsAnErrorWithoutAlerting(events, monkeypatch, gameExe):
    _RemoteRun(monkeypatch)
    written = _Written(monkeypatch)
    monkeypatch.setattr(LauncherCore, "GameExe", classmethod(lambda cls: gameExe))
    monkeypatch.setattr(LauncherCoreModule, "ProcessExist", lambda pid: 0)
    monkeypatch.setattr(LauncherCoreModule.ModsToggle, "Launch", classmethod(lambda cls: False))
    LauncherCore.OpenGame()
    assert "alert" not in events
    assert written == ["error"]


def test_AManagerRunWithoutAPresetStageEndsAsAnErrorWithoutAlerting(events, monkeypatch):
    _RemoteRun(monkeypatch)
    written = _Written(monkeypatch)
    LauncherCore._AbortPreset("No stage is set for preset mode.")
    assert events == ["report"]
    assert written == ["error"]


def test_AnAlertByHandIsShown(events):
    report = LauncherCoreModule.GlobalReport
    report.AlertOrError("Combat is not ported yet")
    assert events == ["alert"]
    assert not report.HasError()


def test_AnAlertInAManagerRunBecomesAReportedError(events, monkeypatch):
    _RemoteRun(monkeypatch)
    report = LauncherCoreModule.GlobalReport
    report.AlertOrError("Combat is not ported yet")
    assert events == []
    assert report.EndStatus("completed") == "error"


def test_AnAlertInAnAllAccountsRunBecomesAReportedError(events, monkeypatch):
    monkeypatch.setattr(RemoteRuns, "allAccountsRun", True)
    report = LauncherCoreModule.GlobalReport
    report.AlertOrError("Combat is not ported yet")
    assert events == []
    assert report.HasError()


@pytest.mark.parametrize(("entered", "status"), [(True, "completed"), (False, "error")])
def test_LogInClosesTheRunWithItsEndStatus(events, monkeypatch, entered, status):
    written = []
    monkeypatch.setattr(LauncherCore, "EnterGame", classmethod(lambda cls: entered))
    monkeypatch.setattr(FileHelper, "WriteEndStatus", classmethod(lambda cls, status="completed", action="": written.append(status)))
    LauncherCore.LogIn()
    assert written == [status]


@pytest.mark.parametrize(("opened", "status"), [(True, "completed"), (False, "error")])
def test_OpenGameClosesTheRunWithItsEndStatus(events, monkeypatch, opened, status):
    written = []
    monkeypatch.setattr(LauncherCoreModule.GameLaunch, "Start", classmethod(lambda cls, *args: opened))
    monkeypatch.setattr(FileHelper, "WriteEndStatus", classmethod(lambda cls, status="completed", action="": written.append(status)))
    LauncherCore.OpenGame()
    assert written == [status]


def test_ALoginThatThrowsClosesTheRunAsAnError(events, monkeypatch):
    written = []

    def Boom(cls):
        raise RuntimeError("no login screen")

    monkeypatch.setattr(LauncherCore, "EnterGame", classmethod(Boom))
    monkeypatch.setattr(FileHelper, "WriteEndStatus", classmethod(lambda cls, status="completed", action="": written.append(status)))
    assert LauncherCore.EnterGameOrEnd() is False
    assert written == ["error"]


@pytest.mark.parametrize(("checked", "toasts"), [(True, []), (False, ["login.account_check.not_checked"])])
def test_ALocalRunWarnsWhenItsAccountHasNoUid(events, monkeypatch, checked, toasts):
    shown = []
    monkeypatch.setattr(AccountLaunch, "EnsureActive", classmethod(lambda cls: checked))
    monkeypatch.setattr(LauncherCoreModule, "_ToastTray", shown.append)
    assert LauncherCore.EnterGameOrEnd() is True
    assert shown == toasts


def test_ALocalRunOnTheWrongAccountEndsAsAnError(events, monkeypatch):
    def _Refuse(cls):
        raise Refused("account_verification_failed", "1")

    written, reasons = _Written(monkeypatch), []
    monkeypatch.setattr(AccountLaunch, "EnsureActive", classmethod(_Refuse))
    monkeypatch.setattr(LauncherCoreModule.GlobalReport, "AddItem", lambda status, name: reasons.append((status, name)))
    assert LauncherCore.EnterGameOrEnd() is False
    assert written == ["error"]
    assert reasons == [("failed", "login.account_check.account_verification_failed")]


def test_AManagerRunLeavesTheActiveAccountAlone(events, monkeypatch):
    checks = []
    _RemoteRun(monkeypatch)
    monkeypatch.setattr(AccountLaunch, "EnsureActive", classmethod(lambda cls: checks.append("check")))
    assert LauncherCore.EnterGameOrEnd() is True
    assert checks == []
