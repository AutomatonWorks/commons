"""Every way an account gets used leaves its time, and the account switcher says how long ago that was."""

import datetime
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.i18n import Locale as LocaleModule
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.utils.config.IniFile import IniWrite
from automaton_commons.utils.login import LastUsed as LastUsedModule
from automaton_commons.utils.login import LoginCore as LoginCoreModule
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LastUsed import LastUsed
from automaton_commons.utils.login.LoginCore import LoginCore
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.storage.FileHelper import FileHelper

USED = datetime.datetime(2026, 12, 24, 23, 30).astimezone()
# every other test gets a stub that says no game is open
SlotInGame = LastUsed.SlotInGame


@pytest.fixture(autouse=True)
def texts(monkeypatch):
    monkeypatch.setattr(LocaleModule, "Lang_en", LangCommons_en)


def _At(monkeypatch, moment: datetime.datetime) -> None:
    monkeypatch.setattr(LastUsedModule, "_Now", lambda: moment)


@pytest.mark.parametrize("now,ago", [
    (datetime.datetime(2026, 12, 24, 23, 59), "last used: today"),
    (datetime.datetime(2026, 12, 25, 0, 10), "last used: 1d ago"),
    (datetime.datetime(2026, 12, 27, 9, 0), "last used: 3d ago"),
    (datetime.datetime(2027, 2, 2, 9, 0), "last used: 40d ago"),
])
def test_TheDaysAreCalendarDaysAndTheTooltipSaysTheLocalMoment(host, monkeypatch, now, ago):
    _At(monkeypatch, USED)
    LastUsed.Record(3)
    _At(monkeypatch, now.astimezone())
    assert LastUsed.Texts(3) == (ago, "Last used on Thursday, 24 December 2026 at 23:30")


def test_AnAccountNeverUsedSaysNothing(host, monkeypatch):
    _At(monkeypatch, USED)
    LastUsed.Record(3)
    assert LastUsed.Texts(2) == ("", "")
    IniWrite("yesterday", FileHelper.GetSavFileLocation(), "Account2", LastUsed.KEY)
    assert LastUsed.Texts(2) == ("", "")


def test_MissingDatesAreWrittenTogetherOnce(host, monkeypatch):
    for slot in (1, 2, 3):
        IniWrite(f"{slot}@example.com", FileHelper.GetAccountFileLocation(), f"Account{slot}", "mail")
    write = Mock(wraps=LastUsedModule.IniApply)
    monkeypatch.setattr(LastUsedModule, "IniApply", write)
    LastUsed.StartCounting()
    LastUsed.StartCounting()
    write.assert_called_once()
    assert all(LastUsed.At(slot) is not None for slot in (1, 2, 3))


def test_OnlySavedAccountsWithoutADateStartCountingNow(host, monkeypatch):
    for slot in (1, 3):
        IniWrite(f"{slot}@example.com", FileHelper.GetAccountFileLocation(), f"Account{slot}", "mail")
    _At(monkeypatch, USED)
    LastUsed.Record(3)
    _At(monkeypatch, USED + datetime.timedelta(days=2))
    LastUsed.StartCounting()
    assert [LastUsed.Texts(slot)[0] for slot in (1, 2, 3)] == ["last used: today", "", "last used: 2d ago"]
    _At(monkeypatch, USED + datetime.timedelta(days=5))
    LastUsed.StartCounting()
    assert LastUsed.Texts(1)[0] == "last used: 3d ago"


class Login(LoginCore):
    entered = True
    formShown = True
    BeginLogin = classmethod(lambda cls: True)
    LogIntoAccount = classmethod(lambda cls, num: True)
    InGameScreen = classmethod(lambda cls: cls.world)
    MaintenancePopup = classmethod(lambda cls: "maintenance")
    IsInMaintenance = classmethod(lambda cls: True)
    AnswerWorldPopup = classmethod(lambda cls, waitMs: False)
    ExitIfGameClosed = staticmethod(lambda: None)
    IsShown = classmethod(lambda cls, screen, delay: cls.formShown)
    LoginBox = classmethod(lambda cls: "form")
    PuzzlePopup = EulaPopup = TermsPopup = classmethod(lambda cls: "other")

    # the form first, if the game opens on it, then the world or the maintenance notice
    @classmethod
    def WaitLoginProgress(cls, timeout):
        if cls.formShown and (cls.typedSlot is None) and (not cls.switching):
            return ""
        return cls.world if cls.entered else "maintenance"

    switching = False
    world = SimpleNamespace(Wait=lambda *_args, **_kwargs: True)


@pytest.fixture
def login(host, monkeypatch):
    monkeypatch.setattr(LoginCoreModule.StatusOverlay, "Step", lambda _text: None)
    monkeypatch.setattr(LoginCoreModule, "_SetNumLockState", lambda _on: None)
    AccountSettings.SetActive(1)
    return Login


@pytest.mark.parametrize("entered", [True, False])
def test_ASwitchCountsOnceTheAccountIsInGame(login, monkeypatch, entered):
    monkeypatch.setattr(login, "entered", entered)
    monkeypatch.setattr(login, "switching", True)
    login.SwitchAccount(2)
    assert (LastUsed.At(2) is not None) == entered


# A game that goes in by itself may be on any account.
@pytest.mark.parametrize("formShown,entered,loginSlot,counts", [
    (True, True, None, True), (True, False, None, False), (True, True, "2", False), (False, True, None, False),
])
def test_OpeningTheGameCountsForTheActiveAccountOnceItsCredentialsWereTyped(
        login, monkeypatch, formShown, entered, loginSlot, counts):
    monkeypatch.setattr(login, "formShown", formShown)
    monkeypatch.setattr(login, "entered", entered)
    monkeypatch.setattr(login, "loginSlot", loginSlot)
    login.LogIntoGame()
    assert (LastUsed.At(1) is not None) == counts


@pytest.mark.parametrize("slot", [1, None])
def test_AMacroCountsForTheAccountKnownInGameWhenItStarted(host, monkeypatch, slot):
    monkeypatch.setattr(LastUsed, "KnownSlot", classmethod(lambda cls: slot))
    MacroStack.RunMacro("Macro", lambda: AccountSettings.SetActive(2))
    assert MacroStack.WaitUntilStopped(3000)
    assert (LastUsed.At(1) is not None) == (slot == 1)
    assert LastUsed.At(2) is None


@pytest.mark.parametrize("pid,window,slot", [(0, 0, None), (10, 0, None), (10, 99, 1)])
def test_NoAccountIsInUseWhileTheGameIsClosed(host, monkeypatch, pid, window, slot):
    AccountSettings.SetActive(1)
    monkeypatch.setattr(FileHelper, "GetGamePID", classmethod(lambda cls: pid))
    monkeypatch.setattr(LastUsedModule, "WinExist", lambda _title: window)
    assert SlotInGame() == slot


@pytest.fixture
def game(host, monkeypatch):
    """An open game with account 1 active: `pid` of the game and the `look` at the UID on screen."""
    state = SimpleNamespace(pid=10, look=Mock(return_value=False))
    AccountSettings.SetActive(1)
    monkeypatch.setattr(FileHelper, "GetGamePID", classmethod(lambda cls: state.pid))
    monkeypatch.setattr(LastUsedModule, "WinExist", lambda _title: 99 if state.pid else 0)
    monkeypatch.setattr(LastUsed, "SlotInGame", staticmethod(SlotInGame))
    monkeypatch.setattr(AccountLaunch, "IsSeenInGame", state.look)
    return state


def test_TheActiveAccountIsNotTakenForTheOneInGame(game):
    LastUsed.StartCounting()
    assert LastUsed.KnownSlot() is None
    game.look.side_effect = RuntimeError("no OCR")
    assert LastUsed.KnownSlot() is None


def test_AUidSeenOnceIsRememberedWhileThatGameRuns(game):
    game.look.return_value = True
    assert [int(LastUsed.KnownSlot()) for _ in range(2)] == [1, 1]
    game.look.assert_called_once_with("1")
    game.look.return_value = False
    game.pid = 11
    assert LastUsed.KnownSlot() is None
    game.pid = 0
    assert LastUsed.KnownSlot() is None


def test_TheAccountPutInGameIsKnownUntilItIsLoggedOut(game):
    LastUsed.Record(2)
    assert LastUsed.KnownSlot() == 2
    # a macro that switched accounts ends with the date of the one it started on
    LastUsed.Stamp(1)
    assert LastUsed.KnownSlot() == 2
    LastUsed.Forget()
    assert LastUsed.KnownSlot() is None


def test_LoggingOutForgetsTheAccountInGame(game, login, monkeypatch):
    monkeypatch.setattr(login, "IsInLoginScreen", classmethod(lambda cls, delay: True), raising=False)
    monkeypatch.setattr(login, "SwitchSavedAccount", classmethod(lambda cls: None), raising=False)
    LastUsed.Record(2)
    login.LogOutAccount()
    assert LastUsed.KnownSlot() is None
