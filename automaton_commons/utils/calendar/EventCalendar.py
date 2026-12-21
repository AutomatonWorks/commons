"""The game's published event calendar (patch dates and timed events), read from the local copy in the data folder.

CalendarUpdate keeps that copy current. An event endpoint is {"utc": <unix>} or {"server": "YYYY-MM-DDTHH:MM"}, a wall
clock time in the account's server region.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime

from automaton_commons.LibCommon import ServerTime
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage.FileHelper import FileHelper

SCHEMA = 2
# The calendar's top-level lists, one per kind of timed item
GROUPS = ("events", "banners", "store", "bounties", "battlepass")
DAY_SECONDS = 86400
_SERVER_FORMAT = "%Y-%m-%dT%H:%M"


class EventCalendar:

    # None when there is no usable local copy
    @staticmethod
    def Load() -> dict | None:
        path = FileHelper.GetCalendarFileLocation()
        try:
            with open(path, encoding="utf-8-sig") as file:
                root = json.load(file)
        except FileNotFoundError:
            Logger.Log(f"No event calendar at {path}.", LogLevel.DEBUG)
            return None
        except (OSError, ValueError) as error:
            Logger.Log(f"Unreadable event calendar at {path}: {error}", LogLevel.WARN)
            return None
        if not EventCalendar.IsValid(root):
            Logger.Log(f"Invalid event calendar at {path}.", LogLevel.WARN)
            return None
        return root

    @staticmethod
    def IsValid(root) -> bool:
        if (not isinstance(root, dict)) or (root.get("schema") != SCHEMA):
            return False
        patch = root.get("patch")
        return (isinstance(root.get("version"), str) and isinstance(root.get("revision"), int)
                and isinstance(patch, dict) and isinstance(patch.get("end"), int)
                and all(isinstance(root.get(group), list) for group in GROUPS))

    # group: one of GROUPS, e.g. "bounties"
    @staticmethod
    def Events(root: dict, group: str) -> list[dict]:
        return [event for event in root[group] if isinstance(event, dict)]

    @staticmethod
    def ResolveEndpoint(endpoint: dict, account="") -> int:
        if "utc" in endpoint:
            return int(endpoint["utc"])
        wallClock = datetime.strptime(endpoint["server"], _SERVER_FORMAT).replace(tzinfo=UTC)
        return int(wallClock.timestamp() - (ServerTime.ServerUtcOffset(account) * 3600))

    @classmethod
    def IsActive(cls, event: dict, account="") -> bool:
        try:
            start = cls.ResolveEndpoint(event["start"], account)
            end = cls.ResolveEndpoint(event["end"], account)
        except (KeyError, TypeError, ValueError) as error:
            Logger.Log(f"Event {event.get('id', '?')} has a bad start/end: {error}", LogLevel.WARN)
            return False
        now = int(time.time())
        Logger.Log(f"Event {event.get('id', '?')}: {start} -> {end} (now {now})", LogLevel.VERBOSE)
        return (now >= start) and (now < end)

    # One day long, opening one day after the patch ends: the new version may have broken macros
    @staticmethod
    def IsNewPatchWindow(root: dict) -> bool:
        start = root["patch"]["end"] + DAY_SECONDS
        now = int(time.time())
        return (now >= start) and (now < (start + DAY_SECONDS))
