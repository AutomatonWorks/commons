"""The manager edits the numbers of a lock's rule like the PC's Locks menu does."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteFixtures import Read, Write

from automaton_commons.remote import RemoteSchema
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.utils.config.IniFile import IniRead, IniWrite
from automaton_commons.utils.lifecycle import AppBootstrap
from automaton_commons.utils.locks.LockCore import LockCore, LockDef
from automaton_commons.utils.storage.FileHelper import FileHelper

LIMITS = {"Tickets": [{"key": "Start", "default": 900, "max": 1000, "not_below": "Keep"},
                      {"key": "Keep", "default": 700, "max": 1000, "not_above": "Start"}]}


class Lock(LockCore):
    DEFINITIONS = [LockDef("Daily"), LockDef("Tickets", LockDef.WEEKLY)]


@pytest.fixture
def limited(remote, monkeypatch):
    monkeypatch.setattr(RemoteSchema, "LockLimits", LIMITS)
    monkeypatch.setattr(AppBootstrap, "Lock", Lock)


def _Held(account: str) -> list[str]:
    return [state["id"] for state in Lock.StateJson(account) if state["held"]]


def _Saved(key: str) -> str:
    return IniRead(FileHelper.GetAccountFileLocation(), "Account0", key, "")


def test_TheLockGetsItsOwnGroupWithTheBounds(limited):
    group = next(group for group in RemoteSchema.ManifestJson()["groups"] if group["title"] == "Tickets")
    assert group["fields"] == [
        {"key": "Start", "type": "number", "label": "Start", "default": 900, "min": 0, "max": 1000, "not_below": "Keep"},
        {"key": "Keep", "type": "number", "label": "Keep", "default": 700, "min": 0, "max": 1000, "not_above": "Start"}]


@pytest.mark.parametrize("saved", ["abc", "1001", "-5", ""])
def test_AnInvalidSavedNumberReadsAsTheDefaultTheRunUses(limited, saved):
    IniWrite(saved, FileHelper.GetAccountFileLocation(), "Account0", "Keep")
    assert Read("0")["values"]["Keep"] == 700


@pytest.mark.parametrize(("values", "refused"), [
    ({"Start": 800}, ""), ({"Start": 700}, ""), ({"Keep": 900}, ""), ({"Start": 400, "Keep": 300}, ""),
    ({"Start": 699}, "Start"), ({"Keep": 901}, "Keep"), ({"Start": 300, "Keep": 400}, "Start"),
    ({"Start": 1001}, "Start"), ({"Keep": -1}, "Keep"),
])
def test_NeitherNumberPassesTheOther(limited, values, refused):
    reply = Write("0", values)
    if refused:
        assert (reply["error"], reply["detail"]) == ("invalid_value", refused)
        assert (_Saved("Start"), _Saved("Keep")) == ("", "")
    else:
        assert reply["ok"]
        assert {key: Read("0")["values"][key] for key in values} == values


def test_AChangeReleasesOnlyItsLockOfItsAccount(limited):
    for account in ("0", "1"):
        Lock.UpdateLock("Tickets", account=account)
        Lock.UpdateLock("Daily", account=account)
    # the default written out, and another setting, change no rule
    Write("0", {"Keep": 700, "boost": 60})
    assert _Held("0") == ["Daily", "Tickets"]
    Write("0", {"Keep": 500})
    assert (_Held("0"), _Held("1")) == (["Daily"], ["Daily", "Tickets"])


def test_DuringAMacroTheLockIsReleasedOnceTheNumberIsWritten(limited, monkeypatch):
    busy = [True]
    monkeypatch.setattr(RemoteSettings, "isBusy", staticmethod(lambda: busy[0]))
    monkeypatch.setattr(RemoteSettings, "_StartFlusher", classmethod(lambda cls: None))
    assert Write("0", {"Keep": 500})["applied"] == "next_run"
    # the macro takes the lock by the old number
    Lock.UpdateLock("Tickets", account="0")
    assert Write("0", {"Start": 499})["detail"] == "Start"
    busy[0] = False
    RemoteSettings.FlushPending()
    assert (_Saved("Keep"), _Held("0")) == ("500", [])
