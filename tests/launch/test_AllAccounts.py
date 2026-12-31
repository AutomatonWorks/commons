"""One launch mode played on several accounts: only the last one ends the run, whatever happened on the others."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui import ConfigPayloadCore
from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.config.IniFile import IniApply, IniRead
from automaton_commons.utils.launch import AllAccounts as module
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule
from automaton_commons.utils.launch.AllAccounts import AllAccounts
from automaton_commons.utils.login import LoginCore as LoginCoreModule
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LoginCore import LoginCore, LoginLimited
from automaton_commons.utils.macros.MacroStack import MacroStopped
from automaton_commons.utils.reporting import ReportCore as ReportModule
from automaton_commons.utils.reporting.ReportCore import ReportCore
from automaton_commons.utils.storage.FileHelper import FileHelper

NOT_PLAYED = LangCommons_en.STRINGS["report.account_not_played"]


@pytest.fixture
def run(host, monkeypatch):
    """`refusals` is what the login of a slot raises; `played` is each play with whether another account follows."""
    state = SimpleNamespace(refusals={}, played=[], reports=[], gameOpen=True, inGame=None, events=[],
                            report=ReportCore())
    IniApply(FileHelper.GetAccountFileLocation(), {(f"Account{slot}", "AccountName"): f"A{slot}" for slot in range(4)})
    IniApply(FileHelper.GetAccountFileLocation(), {(f"Account{slot}", "mail"): "a@example.com" for slot in range(4)})
    slotInGame = []

    def Ensure(account, mode):
        assert mode == "everything"
        if int(account) in state.refusals:
            raise state.refusals[int(account)]
        if state.inGame not in (None, int(account)):
            LoginCore.LeftWorld()
        state.inGame = int(account)
        state.gameOpen = True
        state.events.append(f"login {account}")
        slotInGame.append(int(account))

    def Play():
        state.played.append((slotInGame[-1], RemoteRuns.IsFollowed()))
        state.report.Clear()
        state.report.AddItem("done", "Dailies")
        state.report.EndReport()

    def ShowCard():
        state.events.append(f"card {AccountSettings.DisplayName(AccountSettings.GetActive())}"
                            + ("" if RemoteRuns.IsFollowed() else " last"))

    state.Play = Play
    state.ShowCard = ShowCard
    monkeypatch.setattr(ReportModule, "CONF_FILE", FileHelper.GetConfFileLocation())
    monkeypatch.setattr(LauncherCoreModule, "GlobalReport", state.report)
    monkeypatch.setattr(Locale, "Get", staticmethod(lambda id_: LangCommons_en.STRINGS[id_]))
    monkeypatch.setattr(module.AccountLaunch, "Ensure", Ensure)
    monkeypatch.setattr(module, "ProcessExist", lambda pid: state.gameOpen)
    monkeypatch.setattr(GuiBridge, "Strings", staticmethod(dict))
    monkeypatch.setattr(GuiBridge, "Report",lambda payload, text: state.reports.append(payload))
    return state


def _Run(state, *slots) -> None:
    AllAccounts._Run(list(slots), "everything", state.Play, state.ShowCard)


def _Lines(payload) -> list[tuple]:
    return [(item["status"], item["name"]) for item in payload["items"]]


def test_OnlyTheLastAccountEndsTheRunAndShowsOneReport(run):
    _Run(run, 1, 2, 0)
    assert run.played == [(1, True), (2, True), (0, False)]
    assert [_Lines(report) for report in run.reports] == [[
        ("account", "A1"), ("done", "Dailies"), ("account", "A2"), ("done", "Dailies"), ("account", "A0"), ("done", "Dailies")]]
    assert run.reports[0]["account"] == "All accounts"


def test_NobodyIsAskedOnAnyAccountTheLastOneIncluded(run):
    unattended = []
    run.Play = lambda: unattended.append(RemoteRuns.IsUnattended())
    _Run(run, 1, 0)
    assert unattended == [True, True]
    assert not RemoteRuns.IsUnattended()


def test_AStoppedRunSendsTheManagerEveryAccountSoFar(run, monkeypatch):
    sent = []
    monkeypatch.setattr(RemoteRuns, "IsRemoteRun", lambda: True)
    monkeypatch.setattr(RemoteRuns, "RecordReport", sent.append)
    playFirst = run.Play

    def Play():
        if run.inGame != 2:
            playFirst()
            return
        run.report.AddItem("done", "Coffee")
        raise MacroStopped()

    run.Play = Play
    with pytest.raises(MacroStopped):
        _Run(run, 1, 2, 0)
    assert [_Lines(report) for report in sent] == [[
        ("account", "A1"), ("done", "Dailies"), ("account", "A2"), ("done", "Coffee")]]
    assert run.reports == []
    assert run.report.accounts is None


def test_AnAccountThatCannotLogInDoesNotStopTheOthers(run):
    run.refusals[1] = Refused("account_verification_failed", "1")
    _Run(run, 1, 0)
    assert run.played == [(0, False)]
    assert _Lines(run.reports[0]) == [
        ("account", "A1"), ("failed", "Could not log into the chosen account."), ("account", "A0"), ("done", "Dailies")]


def test_AnErrorNamesItsAccount(run):
    run.refusals[1] = RuntimeError("wrong password")
    _Run(run, 1, 0)
    assert ("failed", "wrong password") in _Lines(run.reports[0])
    assert run.reports[0]["error"]["summary"] == "A1: wrong password"


def test_ALoginLimitStopsTheRunAndStillReports(run):
    run.refusals[1] = LoginLimited()
    _Run(run, 2, 1, 3, 0)
    assert run.played == [(2, True)]
    assert len(run.reports) == 1
    assert _Lines(run.reports[0])[2:] == [
        ("account", "A1"), ("failed", LangCommons_en.STRINGS["login.account_check.login_limit"]),
        ("account", "A3"), ("failed", NOT_PLAYED), ("account", "A0"), ("failed", NOT_PLAYED)]


def test_AClosedGameStopsTheRun(run, monkeypatch):
    monkeypatch.setattr(module, "ProcessExist", lambda pid: False)
    _Run(run, 1, 0)
    assert run.played == [(1, True)]
    assert _Lines(run.reports[0])[-1] == ("failed", NOT_PLAYED)


def test_ASuiteThatEndsEarlyStillReports(run):
    run.Play = lambda: run.report.AddItem("failed", "Outposts")
    _Run(run, 1, 0)
    assert _Lines(run.reports[0]) == [("account", "A1"), ("failed", "Outposts"), ("account", "A0"), ("failed", "Outposts")]


# The first account's card shows while the game starts, the next one's on leaving the world, before its login.
def test_EachCardShowsBeforeItsLoginWithItsOwnAccount(run):
    run.gameOpen = False
    _Run(run, 1, 2, 0)
    assert run.events == ["card A1", "login 1", "card A2", "login 2", "card A0 last", "login 0"]


def test_AnAccountAlreadyInGameShowsItsCardAfterTheCheck(run):
    run.inGame = 1
    _Run(run, 1, 0)
    assert run.events == ["login 1", "card A1", "card A0 last", "login 0"]


def test_ReadingAsAnotherAccountEndsWithTheBlock(run):
    before = AccountSettings.GetActive()
    with pytest.raises(RuntimeError), AccountSettings.ReadingAs(3):
        assert AccountSettings.Read("AccountName") == "A3"
        raise RuntimeError
    assert AccountSettings.GetActive() == before


# The login screen takes the card down before anything on it is clicked.
def test_TheCardGoesOnceTheLoginScreenIsThere(run, monkeypatch):
    steps = []

    class Login(LoginCore):
        IsInGame = classmethod(lambda cls, delay: True)
        LogOutAccount = classmethod(lambda cls: steps.append("log out"))

        @classmethod
        def LeaveToLoginScreen(cls):
            cls.LeftWorld()
            steps.append("login screen")

    monkeypatch.setattr(LoginCore, "onLeftWorld", lambda: steps.append("card"))
    monkeypatch.setattr(LoginCoreModule.OverlayNotice, "Dismiss", lambda: steps.append("card gone"))
    monkeypatch.setattr(LoginCoreModule, "_SetNumLockState", lambda on: None)
    Login.ExitGame()
    assert steps == ["card", "login screen", "card gone", "log out"]


def test_AStoppedRunLeavesNothingBehind(run):
    def Stop():
        raise MacroStopped()

    run.Play = Stop
    with pytest.raises(MacroStopped):
        _Run(run, 1, 0)
    assert not RemoteRuns.accountFollows
    assert not RemoteRuns.IsUnattended()
    assert not LauncherCoreModule.LauncherCore.accountVerified
    assert run.report.accounts is None
    assert LoginCore.onLeftWorld is None


def test_ThePickIsPlayedInItsOrderAndSavesTheLastEndScreen(run, monkeypatch):
    started = []
    monkeypatch.setattr(AllAccounts, "Payload", classmethod(lambda cls, mode: {}))
    monkeypatch.setattr(module.StatusOverlay, "RunMacro", lambda label, fn: started.append(label) or fn())
    monkeypatch.setattr(GuiBridge, "RequestWhileShown",
                        lambda *args: {"type": "all_accounts_chosen", "slots": [2, 1], "end_screen": 1})
    assert AllAccounts.Start("Everything", "everything", run.Play, run.ShowCard)
    assert started == ["Everything"]
    assert run.played == [(2, True), (1, False)]
    accountsFile = FileHelper.GetAccountFileLocation()
    assert [IniRead(accountsFile, f"Account{slot}", "end_screen", "") for slot in (1, 2)] == ["1", ""]


def test_AClosedWindowStartsNothing(run, monkeypatch):
    monkeypatch.setattr(AllAccounts, "Payload", classmethod(lambda cls, mode: {}))
    monkeypatch.setattr(GuiBridge, "RequestWhileShown", lambda *args: {"type": "gui_closed"})
    assert not AllAccounts.Start("Everything", "everything", run.Play, run.ShowCard)
    assert run.played == []


@pytest.mark.parametrize(("refusal", "isReady", "stage", "problem"), [
    (None, True, [1, 2], ""),
    (Refused("missing_account_uid"), True, [1, 2], "login.account_check.missing_account_uid"),
    (None, False, [1, 2], "gui.all_accounts.no_password"),
    (None, True, [0, 0], "gui.all_accounts.no_stage"),
    (None, True, [9, 1], "gui.all_accounts.stage_not_allowed"),
])
def test_WhatKeepsAnAccountOutIsTold(run, monkeypatch, refusal, isReady, stage, problem):
    def Check(account, mode):
        if refusal:
            raise refusal

    monkeypatch.setattr(module.AccountLaunch, "Check", Check)
    monkeypatch.setattr(module.AccountLaunch, "Ready", lambda account: isReady)
    monkeypatch.setattr(module, "PresetStageIDs", lambda account: stage)
    stageTypes = SimpleNamespace(PresetAllowed=lambda typeID: typeID != 9)
    monkeypatch.setattr(ConfigPayloadCore, "StageTypeDatabase", SimpleNamespace(GetInstance=lambda: stageTypes))
    assert AllAccounts._Problem(1, "everything") == (LangCommons_en.STRINGS[problem] if problem else "")
