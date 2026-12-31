"""Account-targeted launches use the same checks through the pipe and command line."""

import sys
import threading
from contextlib import nullcontext

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote import RemoteApi
from automaton_commons.remote.AccountLaunch import AccountAdapter, AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.config.IniFile import IniApply
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LastLogin import LastLogin
from automaton_commons.utils.login.LastUsed import LastUsed
from automaton_commons.utils.login.LoginCore import LoginCore
from automaton_commons.utils.storage.FileHelper import FileHelper


def _SaveUids(**uids: str) -> None:
    IniApply(FileHelper.GetAccountFileLocation(), {(section, "uid"): uid for section, uid in uids.items()})


def _UseAdapter(monkeypatch, currentUid, switch=lambda slot: True) -> None:
    monkeypatch.setattr(Locale, "Get", staticmethod(lambda id_: id_))
    monkeypatch.setattr(StatusOverlay, "Step", staticmethod(lambda text: None))
    monkeypatch.setattr(AccountLaunch, "adapter", AccountAdapter(("dailies",), currentUid, switch))


def test_TargetedLaunchIsRefusedWithoutVerifiedModes(runs, monkeypatch):
    reply = Launch("dailies", account="4")
    assert reply["error"] == "unsupported_account_launch"
    args = ["app.exe", "--remote-launch", "dailies", "run-1", "--remote-account", "4", "--remote-ignore-locks"]
    monkeypatch.setattr(sys, "argv", args)
    start = RemoteRuns.CommandLineRun()
    assert start.account == "4" and start.ignoreLocks and start.refusal
    assert RemoteRuns.WithoutRunArgs(args) == ["app.exe"]
    assert not runs.started


@pytest.mark.parametrize("before,after,error", [("123", "123", ""), ("456", "123", ""), ("", "123", ""),
                                                ("456", "456", "account_verification_failed"),
                                                ("456", None, "account_unreadable"), (None, "123", "account_unreadable")])
def test_LaunchOnlyCommitsTheSlotAfterVerification(remote, monkeypatch, before, after, error):
    _SaveUids(Account0="456", Account1="123")
    seen = iter([before, after])
    switches, committed = [], []
    _UseAdapter(monkeypatch, lambda: next(seen), lambda slot: switches.append(slot) is None)
    monkeypatch.setattr(AccountSettings, "SetActive", staticmethod(committed.append))
    with pytest.raises(Refused) if error else nullcontext() as refused:
        AccountLaunch.Ensure("1", "dailies")
    assert (refused.value.error if error else "") == error
    assert switches == ([] if before in (None, "123") else ["1"])
    assert committed == ([] if error else [1])
    assert (LastUsed.At(1) is not None) == (not error)
    assert LastUsed.At(0) is None


@pytest.mark.parametrize("before,after,recorded", [("123", None, "123"), ("456", "123", "123"),
                                                   ("456", None, "456"), ("", None, None)])
def test_EveryUidReadInGameIsRecorded(remote, monkeypatch, before, after, recorded):
    _SaveUids(Account0="456", Account1="123")
    seen = iter([before, after])
    _UseAdapter(monkeypatch, lambda: next(seen))
    with pytest.raises(Refused) if (before != "123") and (after is None) else nullcontext():
        AccountLaunch.Ensure("1", "dailies")
    last = LastLogin.Recorded()
    assert (last and last.uid) == recorded


def test_ATargetedLaunchGoesToItsAccountAndIsUnverifiedUntilMarked(runs, remote, monkeypatch):
    _SaveUids(Account1="123")
    _UseAdapter(monkeypatch, lambda: "123")
    runs.release = threading.Event()
    assert Launch("dailies", account="1")["ok"]
    run = RemoteRuns.Status()["run"]
    assert (run["account"], run["accountVerified"]) == ("1", False)
    RemoteRuns.MarkAccountVerified()
    runs.release.set()
    runs.WaitIdle()
    assert RemoteRuns.Status()["run"]["accountVerified"] is True
    assert runs.started == [("launch on 1", "dailies")]


@pytest.mark.parametrize("uids,error", [
    ({}, "missing_account_uid"),
    ({"Account1": "12a"}, "missing_account_uid"),
    ({"Account0": "123", "Account1": "123"}, "duplicate_account_uid"),
])
def test_ASlotWithoutItsOwnUidIsRefusedBeforeTouchingTheGame(runs, remote, monkeypatch, uids, error):
    touched = []
    _UseAdapter(monkeypatch, lambda: touched.append("read"))
    _SaveUids(**uids)
    assert Launch("dailies", account="1") == {"ok": False, "error": error, "detail": "1"}
    accounts = RemoteApi.Handle({"v": 1, "op": "accounts"})["accounts"]
    assert not next(item for item in accounts if item["id"] == "1")["canLogin"]
    assert not touched
    assert not runs.started


@pytest.mark.parametrize("fails", [False, True])
def test_OpeningTheGameLogsIntoTheTargetedSlotOnlyDuringTheCheck(remote, monkeypatch, fails):
    _SaveUids(Account1="123")
    slots = []

    def _CurrentUid():
        slots.append(LoginCore.loginSlot)
        if fails:
            raise RuntimeError("the game closed")
        return "123"

    _UseAdapter(monkeypatch, _CurrentUid)
    monkeypatch.setattr(AccountSettings, "SetActive", staticmethod(lambda num: None))
    with pytest.raises(RuntimeError) if fails else nullcontext():
        AccountLaunch.Ensure("1", "dailies")
    assert slots == ["1"]
    assert LoginCore.loginSlot is None


def test_AnUntargetedRunSaysNothingAboutAccounts(runs):
    assert Launch("dailies")["ok"]
    runs.WaitIdle()
    assert "accountVerified" not in RemoteRuns.Status()["run"]


@pytest.mark.parametrize("before,switches", [("123", []), ("456", ["1"])])
def test_ALocalRunSwitchesOnlyWhenAnotherAccountIsInGame(remote, monkeypatch, before, switches):
    _SaveUids(Account0="456", Account1="123")
    seen = iter([before, "123"])
    switched = []
    _UseAdapter(monkeypatch, lambda: next(seen), lambda slot: switched.append(slot) is None)
    AccountSettings.SetActive(1)
    assert AccountLaunch.EnsureActive() is True
    assert switched == switches


@pytest.mark.parametrize("uids,active,checked", [({}, 1, False), ({"Account1": "12a"}, 1, False), ({}, 7, True)])
def test_ALocalRunWithoutAUidIsNotChecked(remote, monkeypatch, uids, active, checked):
    touched = []
    _UseAdapter(monkeypatch, lambda: touched.append("read"))
    _SaveUids(**uids)
    AccountSettings.SetActive(active)
    assert AccountLaunch.EnsureActive() is checked
    assert not touched


# In the world the selector only logs out for another account, or when it cannot tell which one is in game.
@pytest.mark.parametrize("uids,inWorld,seen,loggedOut", [
    ({"Account1": "123"}, True, "123", False),
    ({"Account1": "123"}, True, "456", True),
    ({"Account1": "123"}, True, None, True),
    ({}, True, "123", True),
    ({"Account0": "123", "Account1": "123"}, True, "123", True),
    ({"Account1": "123"}, False, "123", True),
])
def test_TheSelectorOnlyLogsOutOfAnotherAccount(remote, monkeypatch, uids, inWorld, seen, loggedOut):
    calls, reads = [], []

    class Login(LoginCore):
        IsInGame = classmethod(lambda cls, delay: inWorld)
        IsInLoginScreen = classmethod(lambda cls, delay: not inWorld)
        LoginBox = classmethod(lambda cls: "")
        ExitGame = classmethod(lambda cls: calls.append("log out"))
        SwitchAccount = classmethod(lambda cls, num: calls.append(num))

    _UseAdapter(monkeypatch, lambda: (reads.append("read"), seen)[1])
    _SaveUids(**uids)
    AccountSettings.SetActive(0)
    Login.SwitchToAccount(1)
    assert calls == (["log out", 1] if loggedOut else [])
    assert int(AccountSettings.GetActive()) == (0 if loggedOut else 1)
    assert (LastUsed.At(1) is not None) == (not loggedOut)
    assert bool(reads) == (inWorld and (uids == {"Account1": "123"}))


@pytest.mark.parametrize("uid,seen,expected", [("123", "123", True), ("123", "456", False),
                                               ("123", None, False), ("", "123", False)])
def test_LookingAtTheScreenNeverTouchesTheGame(remote, monkeypatch, uid, seen, expected):
    touched = []
    adapter = AccountAdapter((), lambda: touched.append("open"), lambda slot: touched.append(slot), seenUid=lambda: seen)
    monkeypatch.setattr(AccountLaunch, "adapter", adapter)
    _SaveUids(Account1=uid)
    assert AccountLaunch.IsSeenInGame("1") is expected
    assert not touched


def test_AGameWithoutAUidReaderAlwaysLogsOut(remote, monkeypatch):
    monkeypatch.setattr(AccountLaunch, "adapter", None)
    _SaveUids(Account1="123")
    assert AccountLaunch.AlreadyOn("1") is False
    assert AccountLaunch.IsSeenInGame("1") is False


def test_ALocalRunIsRefusedWhenTwoSlotsShareTheUid(remote, monkeypatch):
    _UseAdapter(monkeypatch, lambda: "123")
    _SaveUids(Account0="123", Account1="123")
    AccountSettings.SetActive(1)
    with pytest.raises(Refused) as refused:
        AccountLaunch.EnsureActive()
    assert refused.value.error == "duplicate_account_uid"
