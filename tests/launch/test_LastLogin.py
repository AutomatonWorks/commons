"""A run logs the saved account out at the title screen only when the game most likely opens on another one."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.remote.AccountLaunch import AccountAdapter, AccountLaunch
from automaton_commons.utils.config.IniFile import IniApply
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule
from automaton_commons.utils.launch.LauncherCore import LauncherCore
from automaton_commons.utils.login import LastLogin as LastLoginModule
from automaton_commons.utils.login import LoginCore as LoginCoreModule
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LastLogin import LastLogin, SavedLogin
from automaton_commons.utils.login.LoginCore import LoginCore
from automaton_commons.utils.storage.FileHelper import FileHelper

MINE, OTHER = "700000001", "700000002"


def _Record(monkeypatch, uid: str, at: int) -> None:
    monkeypatch.setattr(LastLoginModule.time, "time", lambda: at)
    LastLogin.Record(uid)


@pytest.mark.parametrize("recorded,game,likely", [
    (None, None, ""),
    ((MINE, 100), None, ""),
    (None, (OTHER, None), OTHER),
    ((OTHER, 100), (OTHER, None), OTHER),
    ((MINE, 100), (OTHER, None), ""),
    ((MINE, 100), (OTHER, 200), OTHER),
    ((MINE, 200), (OTHER, 100), MINE),
])
def test_TheNewestOfBothRecordsWinsAndATimelessContradictionTellsNothing(host, monkeypatch, recorded, game, likely):
    if recorded:
        _Record(monkeypatch, *recorded)
    assert LastLogin.Likely(SavedLogin(*game) if game else None) == likely


@pytest.mark.parametrize("uid", ["", "12a", None])
def test_WhatIsNoUidLeavesTheRecordAlone(host, monkeypatch, uid):
    _Record(monkeypatch, MINE, 100)
    LastLogin.Record(uid)
    assert LastLogin.Recorded() == SavedLogin(MINE, 100)


def test_ALogLineNeverHoldsAWholeUid():
    assert str(SavedLogin(MINE, 100)) == "..01"


def test_TheLogNamesOurAccountsAndOnlyShowsTheLastDigitsOfAStranger(host, monkeypatch):
    lines = []
    monkeypatch.setattr(LastLoginModule.Logger, "Log", lambda text, *_: lines.append(text))
    IniApply(FileHelper.GetAccountFileLocation(), {("Account1", "uid"): MINE, ("Account1", "AccountName"): "Alt"})
    _Record(monkeypatch, MINE, 100)
    LastLogin.Likely(SavedLogin(OTHER, 200))
    assert lines == ["Account in game: Alt", "Last account: Alt by our record, ..02 by the game, most likely ..02"]


# The game is closed, launches fine and lands in the world; returns what the login was told and what happened when.
@pytest.fixture
def opened(remote, monkeypatch):
    state = SimpleNamespace(running=0, steps=[], leaveSaved=None, gameUid=OTHER)

    def _GameLogin():
        state.steps.append("trace")
        return SavedLogin(state.gameUid, 100)

    def _LogIntoGame(leaveSaved=False):
        state.leaveSaved = leaveSaved
        return True

    def _Launch(*_args):
        state.steps.append("launch")
        return True

    IniApply(FileHelper.GetAccountFileLocation(), {("Account0", "uid"): MINE, ("Account0", "AccountName"): "Main",
                                                  ("Account1", "uid"): OTHER, ("Account1", "AccountName"): "Alt"})
    AccountSettings.SetActive(0)
    monkeypatch.setattr(AccountLaunch, "adapter", AccountAdapter(("dailies",), lambda: MINE, lambda _slot: True, _GameLogin))
    monkeypatch.setattr(LauncherCore, "InGameScreen", classmethod(lambda cls: "world"))
    monkeypatch.setattr(LauncherCore, "LaunchGame", classmethod(lambda cls: None))
    monkeypatch.setattr(LauncherCoreModule, "LoginManager", SimpleNamespace(LogIntoGame=_LogIntoGame))
    monkeypatch.setattr(LauncherCoreModule, "ProcessExist", lambda _pid: state.running)
    monkeypatch.setattr(LauncherCoreModule, "ActivateGame", lambda: None)
    monkeypatch.setattr(LauncherCoreModule, "BackToScreen", lambda *_: None)
    monkeypatch.setattr(LauncherCoreModule, "IsInScreen", lambda *_: state.leaveSaved is not None)
    monkeypatch.setattr(LauncherCoreModule.GameLaunch, "Start", _Launch)
    return state


def test_AGameThatOpensOnAnotherAccountIsLoggedOutFirst(opened):
    assert LauncherCore.EnterGame() is True
    assert opened.leaveSaved is True
    assert opened.steps == ["trace", "launch"]


def test_TheRightAccountStaysLoggedIn(opened):
    opened.gameUid = MINE
    assert LauncherCore.EnterGame() is True
    assert opened.leaveSaved is False


def test_AGameAlreadyOpenIsNeverGuessedAt(opened):
    opened.running = 1
    assert LauncherCore.EnterGame() is True
    assert opened.leaveSaved is False
    assert opened.steps == []


# Nothing is looked for while the game starts; the time getting its window counts, and an open game is not waited for.
@pytest.mark.parametrize("running,waits", [(0, [11000]), (1, [])])
def test_OnlyAStartedGameIsLeftAloneAtFirst(opened, monkeypatch, running, waits):
    clock = iter((1000, 5000))
    slept = []
    opened.running = running
    monkeypatch.setattr(LauncherCore, "LAUNCH_QUIET_MS", 15000)
    monkeypatch.setattr(LauncherCoreModule, "TickCount", lambda: next(clock))
    monkeypatch.setattr(LauncherCoreModule, "Sleep", slept.append)
    assert LauncherCore.EnterGame() is True
    assert slept == waits


@pytest.mark.parametrize("slot,leaves", [(None, False), ("0", True), ("1", False)])
def test_AManagerRunOnlyLeavesTheSavedAccountForTheOneItNames(opened, monkeypatch, slot, leaves):
    monkeypatch.setattr(LauncherCoreModule, "_IsRemoteRun", lambda: True)
    monkeypatch.setattr(LoginCore, "loginSlot", slot)
    assert LauncherCore.EnterGame() is True
    assert opened.leaveSaved is leaves


@pytest.mark.parametrize("key", ["uid", "passwd", "mail"])
def test_AnAccountThatCannotBeLoggedInKeepsTheSavedOne(opened, key):
    IniApply(FileHelper.GetAccountFileLocation(), {("Account0", key): ""})
    assert LauncherCore.EnterGame() is True
    assert opened.leaveSaved is False


@pytest.mark.parametrize("screen,logsOut", [("title", True), ("splash", True), ("form", False), ("puzzle", False)])
def test_OnlyATitleScreenIsLoggedOutAndAFailureGoesOn(monkeypatch, screen, logsOut):
    calls = []
    hud = SimpleNamespace(Wait=lambda *_args, **_kwargs: True)
    # a splash screen looks like the HUD until the title screen replaces it
    splashes = [hud, hud] if (screen == "splash") else []

    class Login(LoginCore):
        @classmethod
        def LoginBox(cls):
            return SimpleNamespace(Wait=lambda _delay: screen == "form")

        @classmethod
        def InGameScreen(cls):
            return hud

        @classmethod
        def WaitLoginProgress(cls, timeout):
            if splashes:
                return splashes.pop()
            return "puzzle" if (screen == "puzzle") else ""

        @classmethod
        def IsInLoginScreen(cls, delay):
            return (screen in ("title", "splash")) and (not splashes)

        @classmethod
        def AcceptUpdateNotice(cls):
            pass

        @classmethod
        def LogOutAccount(cls):
            calls.append("log out")
            raise RuntimeError("no switcher")

        @classmethod
        def BeginLogin(cls):
            calls.append("log in")
            return True

        @classmethod
        def _ContinueLogin(cls, triedCredentials):
            return True

    monkeypatch.setattr(LoginCoreModule.StatusOverlay, "Step", lambda _text: None)
    monkeypatch.setattr(LoginCoreModule.Locale, "Get", lambda key: key)
    monkeypatch.setattr(LoginCoreModule.Logger, "Log", lambda *_: None)
    monkeypatch.setattr(LoginCoreModule.LastUsed, "Record", lambda _slot: None)
    monkeypatch.setattr(LoginCoreModule.AccountSettings, "GetActive", lambda: 0)
    assert Login.LogIntoGame(True) is True
    assert calls == ((["log out"] if logsOut else []) + ["log in"])


@pytest.mark.parametrize("comesBack", [True, False])
def test_AWorldThatGoesAwayAfterTheLoginIsWaitedForAgain(monkeypatch, comesBack):
    looks = [False, True]
    logins = [True, comesBack]
    recorded = []

    class Login(LoginCore):
        BeginLogin = classmethod(lambda cls: True)
        InGameScreen = classmethod(lambda cls: SimpleNamespace(Wait=lambda *_args, **_kwargs: looks.pop(0)))

        # the credentials go in the second time, once the world went away
        @classmethod
        def _ContinueLogin(cls, triedCredentials):
            cls.typedSlot = None if (len(logins) == 2) else 0
            return logins.pop(0)

    monkeypatch.setattr(LoginCoreModule.StatusOverlay, "Step", lambda _text: None)
    monkeypatch.setattr(LoginCoreModule.Locale, "Get", lambda key: key)
    monkeypatch.setattr(LoginCoreModule.Logger, "Log", lambda *_: None)
    monkeypatch.setattr(LoginCoreModule.LastUsed, "Record", recorded.append)
    monkeypatch.setattr(LoginCoreModule.AccountSettings, "GetActive", lambda: 0)
    assert Login.LogIntoGame() is comesBack
    assert logins == []
    assert recorded == ([0] if comesBack else [])


@pytest.mark.parametrize("entered", [True, False])
def test_AnAccountSwitchByHandIsRecordedOnceInGame(remote, monkeypatch, entered):
    class Login(LoginCore):
        LogIntoAccount = classmethod(lambda cls, num: True)
        _ContinueLogin = classmethod(lambda cls, triedCredentials: entered)

    IniApply(FileHelper.GetAccountFileLocation(), {("Account1", "uid"): OTHER})
    monkeypatch.setattr(LoginCoreModule.StatusOverlay, "Step", lambda _text: None)
    monkeypatch.setattr(LoginCoreModule.Locale, "Get", lambda key: key)
    monkeypatch.setattr(LoginCoreModule, "_SetNumLockState", lambda _on: None)
    Login.SwitchAccount(1)
    last = LastLogin.Recorded()
    assert (last and last.uid) == (OTHER if entered else None)
