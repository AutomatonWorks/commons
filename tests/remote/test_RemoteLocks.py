import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.remote import RemoteApi
from automaton_commons.utils.config.IniFile import IniWrite
from automaton_commons.utils.lifecycle import AppBootstrap
from automaton_commons.utils.locks.LockCore import LockCore, LockDef
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage.FileHelper import FileHelper


class Lock(LockCore):
    DEFINITIONS = [LockDef("Daily"), LockDef("Weekly", LockDef.WEEKLY), LockDef("Quota", options={"quota": 3})]


class MacroMenu:
    @staticmethod
    def Sections():
        return [{"title": "Macros", "cols": 2, "items": [
            {"id": "claim", "run": None},
            {"id": "weekly", "run": None, "lock": "Weekly"},
            {"id": "gated", "run": None, "lock": "Weekly", "lockSetting": "GateOn"},
        ]}]


class LaunchOption:
    BUTTONS = {
        "open_game": {"label": "Open the game", "tip": ""},
        "dailies": {"label": "Do dailies", "tip": "", "lock": "Daily"},
        "gated_mode": {"label": "Gated", "tip": "", "lock": "Weekly", "lockSetting": "GateOn"},
    }


@pytest.fixture
def game(remote, monkeypatch):
    monkeypatch.setattr(AppBootstrap, "Lock", Lock)
    monkeypatch.setattr(AppBootstrap, "MacroMenu", MacroMenu)
    monkeypatch.setattr(AppBootstrap, "LaunchOption", LaunchOption)
    return Lock


def Locks(account="0") -> dict:
    return RemoteApi.Handle({"v": 1, "op": "locks", "account": account})


def State(reply, lockId) -> dict:
    return next(state for state in reply["locks"] if state["id"] == lockId)


def MacroBlocks(reply) -> dict:
    return {macro["id"]: macro["blocks"] for macro in reply["macros"]}


def ModeBlocks(reply) -> dict:
    return {mode["key"]: mode["blocks"] for mode in reply["modes"]}


def test_NothingTakenNothingBlocks(game):
    reply = Locks()
    assert reply["ok"] is True
    assert [state["id"] for state in reply["locks"]] == ["Daily", "Weekly", "Quota"]
    assert State(reply, "Daily") == {"id": "Daily", "held": False, "ignored": False, "blocks": False,
                                     "unlocksAt": None, "count": 0, "countMax": 0}
    assert MacroBlocks(reply) == {"weekly": False, "gated": False}
    assert reply["modes"] == [{"key": "dailies", "lock": "Daily", "blocks": False},
                              {"key": "gated_mode", "lock": "Weekly", "blocks": False}]


def test_ATakenLockBlocksItsMacroUntilItFrees(game):
    game.UpdateLock("Weekly", account="0")
    reply = Locks()
    weekly = State(reply, "Weekly")
    assert (weekly["held"], weekly["blocks"]) == (True, True)
    assert weekly["unlocksAt"] > 0
    assert MacroBlocks(reply)["weekly"] is True


def test_ATakenLockBlocksItsLaunchMode(game):
    game.UpdateLock("Daily", account="0")
    assert ModeBlocks(Locks()) == {"dailies": True, "gated_mode": False}


def test_LocksAreThatAccountsOwn(game):
    game.UpdateLock("Daily", account="1")
    assert State(Locks("1"), "Daily")["blocks"] is True
    assert State(Locks("0"), "Daily")["blocks"] is False


def test_AnEntryWithALockSettingOnlyBlocksWhileItIsOn(game):
    game.UpdateLock("Weekly", account="0")
    assert (MacroBlocks(Locks())["gated"], ModeBlocks(Locks())["gated_mode"]) == (False, False)
    IniWrite(1, FileHelper.GetAccountFileLocation(), "Account0", "GateOn")
    assert (MacroBlocks(Locks())["gated"], ModeBlocks(Locks())["gated_mode"]) == (True, True)


def test_AnIgnoredLockIsHeldButNeverBlocks(game):
    game.UpdateLock("Daily", account="0")
    game.SetIgnored("Daily", True, account="0")
    daily = State(Locks(), "Daily")
    assert (daily["held"], daily["ignored"], daily["blocks"]) == (True, True, False)


def test_TheQuotaCountIsReported(game):
    game.UpdateLock("Quota", account="0")
    quota = State(Locks(), "Quota")
    assert (quota["count"], quota["countMax"]) == (1, 3)


@pytest.mark.parametrize("account", ["7", "x", 0])
def test_AnUnknownAccountIsRefused(game, account):
    assert Locks(account)["error"] == "unknown_account"


def test_TheClosedAppAnswersTheLocksToo(game):
    game.UpdateLock("Weekly", account="0")
    reply = RemoteApi.HandleClosed({"v": 1, "op": "locks", "account": "0"})
    assert State(reply, "Weekly")["blocks"] is True


def test_TheManifestAnnouncesTheLocksOp():
    assert "locks" in RemoteApi.Ops()


def test_TheAccountsNameTheActiveOneTheMacrosRunOn(game):
    assert RemoteApi.Handle({"v": 1, "op": "accounts"})["active"] == "0"
    AccountSettings.SetActive(1)
    assert RemoteApi.Handle({"v": 1, "op": "accounts"})["active"] == "1"


def test_ARunAnywayReadsEveryLockAsOpen(game, runs):
    game.UpdateLock("Weekly")
    assert game.IsLocked("Weekly")
    runs.release = threading.Event()
    assert Launch("dailies", "run-1", ignoreLocks=True)["ok"] is True
    assert game.IsUnlocked("Weekly")
    assert State(Locks(), "Weekly")["blocks"] is True
    runs.release.set()
    runs.WaitIdle()
    assert game.IsLocked("Weekly")
