"""Startup check for a newer published event calendar: the local copy is replaced only by a valid, newer one.

A failed download or a bad file keeps the local copy as it is.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.request

from automaton_commons.utils.calendar.EventCalendar import SCHEMA, EventCalendar
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage.FileHelper import FileHelper

# @host: the URL of the game's published calendar, assigned by the game's main.
CALENDAR_URL = None

TIMEOUT_SECONDS = 5


def Start() -> None:
    threading.Thread(target=Check, name="calendar-update", daemon=True).start()


def Check() -> None:
    try:
        content = _Download()
        remote = json.loads(content.decode("utf-8-sig"))
        if not EventCalendar.IsValid(remote):
            raise ValueError(f"not a schema {SCHEMA} calendar")
        remoteKey = VersionKey(remote)
    except (OSError, ValueError) as error:
        Logger.Log(f"Event calendar update failed, keeping the local copy: {error}", LogLevel.WARN)
        return

    local = EventCalendar.Load()
    if (local is not None) and (not _IsNewer(remoteKey, local)):
        Logger.Log(f"Event calendar {remote['version']} r{remote['revision']} is up to date.", LogLevel.DEBUG)
        return
    try:
        _Replace(content)
    except OSError as error:
        Logger.Log(f"Event calendar could not be saved, keeping the local copy: {error}", LogLevel.WARN)
        return
    Logger.Log(f"Event calendar updated to {remote['version']} r{remote['revision']}.", LogLevel.INFO)


# (game version as numbers, revision): "3.10" sorts after "3.9"
def VersionKey(root: dict) -> tuple:
    return tuple(int(part) for part in root["version"].split(".")), root["revision"]


def _IsNewer(remoteKey: tuple, local: dict) -> bool:
    try:
        localKey = VersionKey(local)
    except ValueError:
        return True
    return remoteKey > localKey


def _Download() -> bytes:
    with urllib.request.urlopen(CALENDAR_URL, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def _Replace(content: bytes) -> None:
    path = FileHelper.GetCalendarFileLocation()
    temporary = path + ".tmp"
    with open(temporary, "wb") as file:
        file.write(content)
    os.replace(temporary, path)
