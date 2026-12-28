"""Every way an account gets used leaves its time, and the account switcher says how long ago that was."""

import datetime
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.i18n import Locale as LocaleModule
from automaton_commons.i18n.LangCommons_en import LangCommons_en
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
    BeginLogin = classmethod(lambda cls: True)
    LogIntoAccount = classmethod(lambda cls, num: True)
    _ContinueLogin = classmethod(lambda cls, triedCredentials: cls.entered)
    InGameScreen = classmethod(lambda cls: SimpleNamespace(Wait=lambda *_args, **_kwargs: True))


@pytest.fixture
def login(host, monkeypatch):
    monkeypatch.setattr(LoginCoreModule.StatusOverlay, "Step", lambda _text: None)
    monkeypatch.setattr(LoginCoreModule, "_SetNumLockState", lambda _on: None)
    AccountSettings.SetActive(1)
    return Login


@pytest.mark.parametrize("entered", [True, False])
def test_ASwitchCountsOnceTheAccountIsInGame(login, monkeypatch, entered):
    monkeypatch.setattr(login, "entered", entered)
    login.SwitchAccount(2)
    assert (LastUsed.At(2) is not None) == entered


@pytest.mark.parametrize("entered,loginSlot,counts", [(True, None, True), (False, None, False), (True, "2", False)])
def test_OpeningTheGameCountsForTheActiveAccountUnlessTheRunNamesOne(login, monkeypatch, entered, loginSlot, counts):
    monkeypatch.setattr(login, "entered", entered)
    monkeypatch.setattr(login, "loginSlot", loginSlot)
    login.LogIntoGame()
    assert (LastUsed.At(1) is not None) == counts


@pytest.mark.parametrize("slot", [1, None])
def test_AMacroCountsForTheAccountItStartedOnWhileTheGameIsOpen(host, monkeypatch, slot):
    monkeypatch.setattr(LastUsed, "SlotInGame", staticmethod(lambda: slot))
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
