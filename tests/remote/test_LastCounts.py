"""What a game last read of its items goes to the manager with the account settings, read only."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteFixtures import Read, Write

from automaton_commons.utils.config.IniFile import IniRead, IniWrite
from automaton_commons.utils.login import LastCounts as LastCountsModule
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LastCounts import LastCounts
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper


@pytest.fixture
def counted(remote, monkeypatch):
    monkeypatch.setattr(FileHelperModule.App, "lastCounts", ("tickets", "keys"), raising=False)
    monkeypatch.setattr(LastCountsModule.time, "time", lambda: 1767000000.7)


def test_TheLastCountGoesOutForItsOwnAccountOnly(counted):
    AccountSettings.SetActive(1)
    LastCounts.Record("tickets", 5)
    LastCounts.Record("tickets", 0)
    assert Read("1")["counts"] == {"tickets": {"count": 0, "at": 1767000000}}
    assert "counts" not in Read("0")


def test_AGameThatKeepsNoneSendsNone(remote):
    LastCounts.Record("tickets", 5)
    assert "counts" not in Read("0")


@pytest.mark.parametrize(("key", "text"), [("ticketsCount", ""), ("ticketsCount", "many"), ("ticketsAt", "-1")])
def test_ADamagedCountIsLeftOut(counted, key, text):
    LastCounts.Record("tickets", 5)
    LastCounts.Record("keys", 2)
    IniWrite(text, FileHelper.GetSavFileLocation(), "Account0", key)
    assert set(Read("0")["counts"]) == {"keys"}


def test_TheManagerCannotWriteACount(counted):
    LastCounts.Record("tickets", 5)
    assert Write("0", {"ticketsCount": 9})["error"] == "unknown_key"
    assert IniRead(FileHelper.GetSavFileLocation(), "Account0", "ticketsCount", "") == "5"


def test_ABusyFileDoesNotEndTheRun(counted, monkeypatch):
    def Fail(*args):
        raise PermissionError("in use")

    monkeypatch.setattr(LastCountsModule, "IniApply", Fail)
    LastCounts.Record("tickets", 5)
    assert LastCounts.Of("0") == {}
