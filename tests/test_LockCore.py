import json
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.LibCommon import ServerTime  # noqa: E402
from automaton_commons.utils.FileHelper import FileHelper  # noqa: E402
from automaton_commons.utils.LockCore import LockCore, LockDef  # noqa: E402
from yorha import ANow, DateAdd  # noqa: E402


@pytest.fixture
def utcLocal(monkeypatch):
    """Local time is UTC, so the reset math does not depend on the machine's time zone."""
    monkeypatch.setattr(ServerTime, "_LocalToUtc", staticmethod(lambda stamp: stamp))
    monkeypatch.setattr(ServerTime, "_UtcToLocal", staticmethod(lambda stamp: stamp))


@pytest.fixture
def locks(host, utcLocal, monkeypatch):
    class Lock(LockCore):
        DEFINITIONS = [
            LockDef("Daily"),
            LockDef("Weekly", LockDef.WEEKLY),
            LockDef("Cooldown", LockDef.COOLDOWN, {"hours": 20}),
            LockDef("Quota", LockDef.DAILY, {"quota": 2, "quotaPeriod": LockDef.WEEKLY, "internal": True}),
        ]
    return Lock


def test_LocalUtcRoundTrip():
    for stamp in ("20260115120000", "20260715120000"):
        assert ServerTime._UtcToLocal(ServerTime._LocalToUtc(stamp)) == stamp


def test_NextResetIsTheNextServerResetHour(utcLocal, host):
    # europe is UTC+1: 03:00 local is 04:00 server, the reset itself, so the next one is a day later.
    assert ServerTime.NextReset("20261124030000") == "20261125030000"
    assert ServerTime.NextReset("20261124025959") == "20261124030000"


def test_NextWeeklyResetLandsOnMonday(utcLocal, host):
    # 2026-11-24 is a Tuesday; the next server Monday 04:00 is 2026-11-30.
    assert ServerTime.NextWeeklyReset("20261124120000") == "20261130030000"


def test_DailyLockHoldsUntilTheNextReset(locks):
    assert locks.IsUnlocked("Daily")
    locks.UpdateLock("Daily")
    assert locks.IsLocked("Daily")
    node = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))["accounts"]["0"]["Daily"]
    assert node["unlocks_at"] == ServerTime.NextReset(node["locked_at"])
    locks.ReleaseLock("Daily")
    assert locks.IsUnlocked("Daily")


def test_CooldownLockAddsItsHours(locks):
    locks.UpdateLock("Cooldown")
    node = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))["accounts"]["0"]["Cooldown"]
    assert node["unlocks_at"] == DateAdd(node["locked_at"], 20, "Hours")


def test_QuotaLockCountsUntilItsMax(locks):
    locks.UpdateLock("Quota")
    assert locks.count("Quota") == 1
    node = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))["accounts"]["0"]["Quota"]
    assert node["unlocks_at"] == ServerTime.NextReset(node["locked_at"])
    locks.UpdateLock("Quota")
    assert locks.count("Quota") == 2
    node = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))["accounts"]["0"]["Quota"]
    assert node["unlocks_at"] == node["count_resets_at"] == ServerTime.NextWeeklyReset(node["locked_at"])


def test_SetCountBelowMaxFreesAQuotaHold(locks):
    locks.SetCount("Quota", 2)
    assert locks.IsLocked("Quota")
    locks.SetCount("Quota", 1)
    assert locks.IsUnlocked("Quota")
    assert locks.count("Quota") == 1
    locks.SetCount("Quota", 0)
    node = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))["accounts"]["0"]["Quota"]
    assert node["count_resets_at"] == ""


def test_IgnoredLockNeverBlocksAndFlagsAreJsonBooleans(locks):
    locks.UpdateLock("Daily")
    locks.SetIgnored("Daily", True)
    assert locks.IsUnlocked("Daily")
    text = open(FileHelper.GetLocksFileLocation(), encoding="utf-8").read()
    assert '"ignore_enabled": true' in text
    assert '"internal": false' in text


def test_UpdateMigratesIgnoredAndDropsUndeclaredLocks(locks):
    old = {"version": 1, "accounts": {"0": {
        "Daily": {"locked_at": "", "unlocks_at": "", "ignored": 1, "stale": 5},
        "Gone": {"locked_at": "", "unlocks_at": ""},
    }}}
    with open(FileHelper.GetLocksFileLocation(), "w", encoding="utf-8") as file:
        json.dump(old, file)
    locks.Update()
    root = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))
    node = root["accounts"]["0"]["Daily"]
    assert root["version"] == LockCore.VERSION
    assert "Gone" not in root["accounts"]["0"]
    assert node["ignore_enabled"] is True
    assert ("stale" not in node) and ("ignored" not in node)
    assert all(key in node for key in ("count", "history", "definition"))
    assert node["count"] == 0
    assert node["history"] == []


def test_HistoryKeepsOnlyTheCurrentServerWeek(locks):
    locks.UpdateLock("Daily")
    root = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))
    root["accounts"]["0"]["Daily"]["history"].insert(0, {"action": "lock", "at": "20200101000000", "by": "run", "count": 0})
    with open(FileHelper.GetLocksFileLocation(), "w", encoding="utf-8") as file:
        json.dump(root, file)
    locks.ReleaseLock("Daily")
    history = json.load(open(FileHelper.GetLocksFileLocation(), encoding="utf-8"))["accounts"]["0"]["Daily"]["history"]
    assert [entry["action"] for entry in history] == ["lock", "release"]
    assert all(entry["at"] <= ANow() for entry in history)
