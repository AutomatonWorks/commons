import json
import sys
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from HostStubs import Ini, ResetRules  # noqa: E402

from automaton_commons.LibCommon import ServerTime  # noqa: E402
from automaton_commons.utils.config.IniFile import IniWrite  # noqa: E402
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel  # noqa: E402
from automaton_commons.utils.locks.LockCore import LockCore, LockDef  # noqa: E402
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402
from yorha import ANow, DateAdd, DateDiff, FormatTime, ParseTimestamp  # noqa: E402

# A Tuesday, so a weekly reset is days away
SERVER_DAY = "20261124"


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


FIXED_NOW = "20261124120000"


@pytest.fixture
def fixedNow(monkeypatch):
    monkeypatch.setattr(sys.modules[LockCore.__module__], "ANow", lambda: FIXED_NOW)


def _Node(lockId):
    root = json.loads(Path(FileHelper.GetLocksFileLocation()).read_text(encoding="utf-8"))
    return root["accounts"]["0"][lockId]


def test_LocalUtcRoundTrip():
    for stamp in ("20260115120000", "20260715120000"):
        assert ServerTime._UtcToLocal(ServerTime._LocalToUtc(stamp)) == stamp


def test_NextResetIsTheNextServerResetHour(utcLocal, host):
    # europe is UTC+1: 03:00 local is 04:00 server, the reset itself, so the next one is a day later.
    assert ServerTime.NextReset("20261124030000") == "20261125030000"
    assert ServerTime.NextReset("20261124025959") == "20261124030000"


def test_DailyLockHoldsUntilTheNextReset(locks, fixedNow):
    assert locks.IsUnlocked("Daily")
    locks.UpdateLock("Daily")
    assert locks.IsLocked("Daily")
    node = _Node("Daily")
    assert node["locked_at"] == FIXED_NOW
    assert node["unlocks_at"] == "20261125030000"
    locks.ReleaseLock("Daily")
    assert locks.IsUnlocked("Daily")


def test_QuotaLockCountsUntilItsMax(locks, fixedNow):
    locks.UpdateLock("Quota")
    assert locks.count("Quota") == 1
    node = _Node("Quota")
    assert node["unlocks_at"] == "20261125030000"
    assert node["count_resets_at"] == "20261130030000"
    locks.UpdateLock("Quota")
    assert locks.count("Quota") == 2
    node = _Node("Quota")
    assert node["unlocks_at"] == node["count_resets_at"] == "20261130030000"


def test_SetCountBelowMaxFreesAQuotaHold(locks):
    locks.SetCount("Quota", 2)
    assert locks.IsLocked("Quota")
    locks.SetCount("Quota", 1)
    assert locks.IsUnlocked("Quota")
    assert locks.count("Quota") == 1
    locks.SetCount("Quota", 0)
    node = json.loads(Path(FileHelper.GetLocksFileLocation()).read_text(encoding="utf-8"))["accounts"]["0"]["Quota"]
    assert node["count_resets_at"] == ""


def test_IgnoredLockNeverBlocksAndFlagsAreJsonBooleans(locks):
    locks.UpdateLock("Daily")
    locks.SetIgnored("Daily", True)
    assert locks.IsUnlocked("Daily")
    text = Path(FileHelper.GetLocksFileLocation()).read_text(encoding="utf-8")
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
    root = json.loads(Path(FileHelper.GetLocksFileLocation()).read_text(encoding="utf-8"))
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
    root = json.loads(Path(FileHelper.GetLocksFileLocation()).read_text(encoding="utf-8"))
    root["accounts"]["0"]["Daily"]["history"].insert(0, {"action": "lock", "at": "20200101000000", "by": "run", "count": 0})
    with open(FileHelper.GetLocksFileLocation(), "w", encoding="utf-8") as file:
        json.dump(root, file)
    locks.ReleaseLock("Daily")
    history = json.loads(Path(FileHelper.GetLocksFileLocation()).read_text(encoding="utf-8"))["accounts"]["0"]["Daily"]["history"]
    assert [entry["action"] for entry in history] == ["lock", "release"]
    assert all(entry["at"] <= ANow() for entry in history)


def ServerDay(dayOffset, hhmmss):
    """The local stamp of server day SERVER_DAY + dayOffset at hhmmss."""
    return ServerTime.ToLocal(DateAdd(SERVER_DAY + hhmmss, dayOffset, "Days"))


def UnlockedAt(lockDef, lockedAt, now):
    return now >= lockDef.NextUnlock(lockedAt)


def ReadNode(id_):
    with open(FileHelper.GetLocksFileLocation(), encoding="utf-8") as file:
        return json.load(file)["accounts"]["0"][id_]


def EditNode(id_, key, value):
    path = FileHelper.GetLocksFileLocation()
    with open(path, encoding="utf-8") as file:
        root = json.load(file)
    root["accounts"]["0"][id_][key] = value
    with open(path, "w", encoding="utf-8") as file:
        json.dump(root, file)


def AhkWeekDay(stamp):
    """AHK's WDay: 1 is Sunday."""
    return ((ParseTimestamp(stamp).weekday() + 1) % 7) + 1


@pytest.mark.parametrize(("lockedDay", "lockedTime", "nowDay", "nowTime", "unlocked"), [
    (-1, "230000", 0, "070000", True),
    (0, "030000", 0, "070000", True),
    (0, "070000", 0, "170000", False),
    (-1, "140000", 0, "070000", True),
    (0, "050000", 0, "050100", False),
    (0, "040100", 0, "070100", False),
    (0, "035500", 0, "070100", True),
    (0, "040000", 1, "035900", False),
    (0, "040000", 1, "040000", True),
], ids=["yesterday23-today07", "today03-today07", "today07-today17", "yesterday14-today07", "today05-today0501",
        "today0401-today0701", "today0355-today0701", "today04-tomorrow0359", "today04-tomorrow04"])
def test_DailyLockFreesAtTheServerReset(locks, lockedDay, lockedTime, nowDay, nowTime, unlocked):
    lockDef = locks.Def_("Daily")
    assert UnlockedAt(lockDef, ServerDay(lockedDay, lockedTime), ServerDay(nowDay, nowTime)) is unlocked


def test_WeeklyLockFreesAtTheNextWeekStartReset(locks):
    lockDef = locks.Def_("Weekly")
    lockedAt = ServerDay(0, "120000")
    unlocksAt = ServerTime.ToServer(lockDef.NextUnlock(lockedAt))

    assert AhkWeekDay(unlocksAt) == ResetRules.WEEK_START
    assert FormatTime(unlocksAt, "HHmmss") == f"{ResetRules.HOUR:02d}0000"
    assert 0 <= DateDiff(unlocksAt, ServerTime.ToServer(lockedAt), "Days") < 7
    assert not UnlockedAt(lockDef, lockedAt, DateAdd(lockDef.NextUnlock(lockedAt), -1, "Minutes"))


def test_CooldownLockHoldsForItsHours(locks):
    lockDef = locks.Def_("Cooldown")
    lockedAt = ServerDay(0, "100000")

    assert not UnlockedAt(lockDef, lockedAt, DateAdd(lockedAt, 1199, "Minutes"))
    assert UnlockedAt(lockDef, lockedAt, DateAdd(lockedAt, 20, "Hours"))


def test_LockFileStateFollowsLockIgnoreAndRelease(locks):
    id_ = "Daily"
    assert locks.IsUnlocked(id_)

    locks.UpdateLock(id_)
    node = ReadNode(id_)
    assert locks.IsLocked(id_)
    assert node["unlocks_at"] == locks.Def_(id_).NextUnlock(node["locked_at"])
    assert node["history"][-1]["action"] == "lock"

    locks.SetIgnored(id_, True)
    assert locks.IsUnlocked(id_)
    with open(FileHelper.GetLocksFileLocation(), encoding="utf-8") as file:
        assert '"ignore_enabled": true' in file.read()
    locks.SetIgnored(id_, False)
    assert locks.IsLocked(id_)

    locks.ReleaseLock(id_)
    assert locks.IsUnlocked(id_)


def test_ReleaseAllLocksFreesEveryLock(locks):
    locks.UpdateLock("Daily")
    locks.UpdateLock("Cooldown")
    locks.ReleaseAllLocks()
    assert locks.IsUnlocked("Daily")
    assert locks.IsUnlocked("Cooldown")


def test_ExpiredLockReadsAsUnlocked(locks):
    locks.UpdateLock("Daily")
    EditNode("Daily", "unlocks_at", DateAdd(ANow(), -1, "Minutes"))
    assert locks.IsUnlocked("Daily")


def test_AGroupOfLocksLogsOneSummary(locks, monkeypatch):
    lines = []
    monkeypatch.setattr(Logger, "Log", staticmethod(lambda text, level=LogLevel.DEBUG, *_args: lines.append((level, text))))
    for id_ in ("Daily", "Weekly"):
        locks.UpdateLock(id_)
    locks.SetIgnored("Weekly", True)
    lines.clear()
    assert locks.LockedOf(["Daily", "Weekly", "Cooldown"], "Some locks") == ["Daily"]
    assert lines == [
        (LogLevel.VERYVERBOSE, "|+|+| Daily: locked"),
        (LogLevel.VERYVERBOSE, "|+|+| Weekly: unlocked (the lock is ignored)"),
        (LogLevel.VERYVERBOSE, "|+|+| Cooldown: unlocked"),
        (LogLevel.VERBOSE, "|+|+| Some locks: 1 of 3 locked (Daily), 1 treated as unlocked: the lock is ignored"),
    ]


def test_UnknownLockThrows(locks):
    with pytest.raises(ValueError):
        locks.UpdateLock("NotALock")


def test_SetCountWithoutQuotaThrows(locks):
    with pytest.raises(ValueError):
        locks.SetCount("Daily", 1)


def test_IgnoreLocksInTheConfUnlocksEverything(locks):
    locks.UpdateLock("Daily")
    IniWrite(1, FileHelper.GetConfFileLocation(), Ini.Config.Section.DEV, "ignore_locks")
    assert locks.IsUnlocked("Daily")


def test_IgnoreLocksInTheConfLeavesALockThatIsNotDevIgnorable(locks):
    locks.DEFINITIONS.append(LockDef("Popups", LockDef.DAILY, {"devIgnorable": False}))
    IniWrite(1, FileHelper.GetConfFileLocation(), Ini.Config.Section.DEV, "ignore_locks")
    assert locks.IsUnlocked("Popups")
    locks.UpdateLock("Popups")
    locks.UpdateLock("Daily")
    assert locks.IsLocked("Popups")
    blocks = {state["id"]: state["blocks"] for state in locks.StateJson("0")}
    assert blocks["Popups"]
    assert not blocks["Daily"]


def test_SetCountToTheMaxExtendsADailyHoldToTheQuotaPeriod(locks, fixedNow):
    locks.UpdateLock("Quota")
    daily = _Node("Quota")["unlocks_at"]
    locks.SetCount("Quota", 2)
    node = _Node("Quota")
    assert daily < node["unlocks_at"] == node["count_resets_at"]


def test_AWeeklyResetAcrossADstChangeKeepsTheServerHour(host, monkeypatch):
    # local time is an hour ahead of UTC until 2026-10-25 01:00 UTC
    change = "20261025010000"
    monkeypatch.setattr(ServerTime, "_LocalToUtc", staticmethod(lambda stamp: DateAdd(stamp, -1, "Hours")))
    monkeypatch.setattr(ServerTime, "_UtcToLocal", staticmethod(
        lambda stamp: DateAdd(stamp, 1, "Hours") if (stamp < change) else stamp))
    # Friday; the server's Monday 04:00 is 03:00 UTC
    assert ServerTime.NextWeeklyReset("20261023120000") == "20261026030000"
