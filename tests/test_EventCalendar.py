"""The published event calendar: endpoint resolution in the account's region, the startup update of the local copy
and the pre-combat reminder built from it."""

import json
import time

import pytest

from automaton_commons.i18n import Locale as LocaleModule
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.utils.calendar import CalendarUpdate
from automaton_commons.utils.calendar import Reminder as ReminderModule
from automaton_commons.utils.calendar.EventCalendar import EventCalendar
from automaton_commons.utils.calendar.Reminder import Reminder
from automaton_commons.utils.config.IniFile import IniWrite
from automaton_commons.utils.storage.FileHelper import FileHelper

HOUR = 3600


def Calendar(version="3.3", revision=1, bounties=None, patchEnd=None):
    now = int(time.time())
    return {
        "schema": 2,
        "game": "zzz",
        "version": version,
        "revision": revision,
        "patch": {"start": now - (10 * 86400), "end": now + (30 * 86400) if (patchEnd is None) else patchEnd},
        "upcoming": None,
        "events": [],
        "banners": [],
        "store": [],
        "bounties": bounties or [],
        "battlepass": [],
    }


@pytest.fixture
def published(host, tmp_path, monkeypatch):
    """Writes the "published" calendar to a local file the update reads through a file:// URL."""
    remote = tmp_path / "remote" / "zzz-calendar.json"
    remote.parent.mkdir()
    monkeypatch.setattr(CalendarUpdate, "CALENDAR_URL", remote.as_uri())

    def Publish(content):
        remote.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode("utf-8"))

    return Publish


def LocalCalendar():
    with open(FileHelper.GetCalendarFileLocation(), encoding="utf-8") as file:
        return json.load(file)


def WriteLocal(root):
    with open(FileHelper.GetCalendarFileLocation(), "w", encoding="utf-8") as file:
        json.dump(root, file)


def test_UtcEndpointIsTakenAsIs(host):
    assert EventCalendar.ResolveEndpoint({"utc": 1792533600}) == 1792533600


def test_ServerEndpointUsesTheAccountRegion(host):
    IniWrite("asia", FileHelper.GetAccountFileLocation(), "Account1", "Server")
    IniWrite("america", FileHelper.GetAccountFileLocation(), "Account2", "Server")
    endpoint = {"server": "2026-11-04T04:00"}
    utcWallClock = 1793764800  # 2026-11-04 04:00 UTC
    assert EventCalendar.ResolveEndpoint(endpoint, 1) == utcWallClock - (8 * HOUR)
    assert EventCalendar.ResolveEndpoint(endpoint, 2) == utcWallClock + (5 * HOUR)


def test_EventIsActiveOnlyBetweenItsEndpoints(host):
    now = int(time.time())
    live = {"id": "live", "start": {"utc": now - HOUR}, "end": {"utc": now + HOUR}}
    over = {"id": "over", "start": {"utc": now - (2 * HOUR)}, "end": {"utc": now - HOUR}}
    broken = {"id": "broken", "start": {"server": "not a date"}, "end": {"utc": now + HOUR}}
    assert EventCalendar.IsActive(live)
    assert not EventCalendar.IsActive(over)
    assert not EventCalendar.IsActive(broken)


def test_NewPatchWindowOpensADayAfterThePatchEnds(host):
    now = int(time.time())
    assert not EventCalendar.IsNewPatchWindow(Calendar(patchEnd=now - HOUR))
    assert EventCalendar.IsNewPatchWindow(Calendar(patchEnd=now - 86400 - HOUR))
    assert not EventCalendar.IsNewPatchWindow(Calendar(patchEnd=now - (2 * 86400) - HOUR))


def test_LoadRefusesAnotherSchema(host):
    root = Calendar()
    root["schema"] = 1
    WriteLocal(root)
    assert EventCalendar.Load() is None


def test_LoadRefusesAMissingGroup(host):
    root = Calendar()
    del root["battlepass"]
    WriteLocal(root)
    assert EventCalendar.Load() is None


def test_EventsReadsOneGroup(host):
    now = int(time.time())
    bounty = {"id": "TestBounty", "multiplier": 2, "start": {"utc": now}, "end": {"utc": now + HOUR}}
    assert EventCalendar.Events(Calendar(bounties=[bounty]), "bounties") == [bounty]
    assert EventCalendar.Events(Calendar(bounties=[bounty]), "events") == []


def test_FirstUpdateSavesThePublishedCalendar(published):
    published(Calendar("3.3", 1))
    CalendarUpdate.Check()
    assert (LocalCalendar()["version"], LocalCalendar()["revision"]) == ("3.3", 1)


@pytest.mark.parametrize("local, remote, expected", [
    (("3.9", 4), ("3.10", 1), ("3.10", 1)),
    (("3.3", 1), ("3.3", 2), ("3.3", 2)),
    (("3.3", 2), ("3.3", 2), ("3.3", 2)),
    (("3.10", 1), ("3.9", 7), ("3.10", 1)),
])
def test_UpdateReplacesOnlyWithANewerVersionOrRevision(published, local, remote, expected):
    WriteLocal(Calendar(*local, bounties=["local"]))
    published(Calendar(*remote, bounties=["published"]))
    CalendarUpdate.Check()
    saved = LocalCalendar()
    source = "local" if (expected == local) else "published"
    assert (saved["version"], saved["revision"], saved["bounties"]) == (*expected, [source])


@pytest.mark.parametrize("content", [b"{not json", json.dumps({"schema": 2, "version": "3.4"}).encode("utf-8")])
def test_BadPublishedFileKeepsTheLocalCopy(published, content):
    WriteLocal(Calendar("3.3", 1))
    published(content)
    CalendarUpdate.Check()
    assert (LocalCalendar()["version"], LocalCalendar()["revision"]) == ("3.3", 1)


def test_UnreachableCalendarKeepsTheLocalCopy(published, tmp_path, monkeypatch):
    WriteLocal(Calendar("3.3", 1))
    monkeypatch.setattr(CalendarUpdate, "CALENDAR_URL", (tmp_path / "missing.json").as_uri())
    CalendarUpdate.Check()
    assert (LocalCalendar()["version"], LocalCalendar()["revision"]) == ("3.3", 1)


@pytest.fixture
def reminders(host, monkeypatch):
    """The reminder hosts assigned like the game's main does."""
    monkeypatch.setattr(ReminderModule, "CONF_FILE", FileHelper.GetConfFileLocation())
    monkeypatch.setattr(ReminderModule, "BOUNTY_IDS", ["TestBounty"])
    monkeypatch.setattr(LocaleModule, "Lang_en", LangCommons_en)
    return host


def test_ReminderWarnsTheDayAfterThePatchEnds(reminders):
    WriteLocal(Calendar(patchEnd=int(time.time()) - 86400 - HOUR))
    assert "New patch out" in Reminder.CheckReminders()


def ExpiredBounty():
    now = int(time.time())
    return {"id": "TestBounty", "multiplier": 2, "start": {"utc": now - (2 * HOUR)}, "end": {"utc": now - HOUR}}


def test_NothingToRemindIsAnEmptyText(reminders):
    WriteLocal(Calendar(bounties=[ExpiredBounty()]))
    assert Reminder.CheckReminders() == ""


def test_ReminderOffShowsNothing(reminders):
    IniWrite(0, FileHelper.GetConfFileLocation(), "EventReminders", "pre_combat_reminder")
    WriteLocal(Calendar(patchEnd=int(time.time()) - 86400 - HOUR))
    assert Reminder.CheckReminders() == ""
