"""Writes the automatic backup once the interval set in [Backups] has gone by since the newest one."""

from __future__ import annotations

import datetime
import os

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import Backup
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import SetTimer

SECTION = "Backups"
# the first check waits for the startup to settle; after it, a check is only a folder listing
FIRST_CHECK_MS = 60 * 1000
CHECK_MS = 10 * 60 * 1000
DEFAULT_INTERVAL_HOURS = 24
DEFAULT_KEEP = 7


class BackupRunner:

    @classmethod
    def Start(cls) -> None:
        SetTimer(cls._FirstCheck, -FIRST_CHECK_MS)

    @classmethod
    def _FirstCheck(cls) -> None:
        cls.Check()
        SetTimer(cls.Check, CHECK_MS)

    @classmethod
    def Check(cls) -> None:
        conf = FileHelper.GetConfFileLocation()
        if not IniValidator.ValidateBool(SettingsCache.Read(conf, SECTION, "backup_auto", 1)):
            return
        hours = _PositiveNumber(conf, "backup_interval_hours", DEFAULT_INTERVAL_HOURS)
        keep = _PositiveNumber(conf, "backup_keep", DEFAULT_KEEP)
        last = Backup.LastAuto()
        if (last is not None) and ((datetime.datetime.now() - last) < datetime.timedelta(hours=hours)):
            return
        # a failure is tried again on the next check
        try:
            path = Backup.Create(Backup.AUTO)
            removed = Backup.Prune(keep)
        except OSError as error:
            Logger.Log(f"Automatic backup failed: {error}", LogLevel.WARN)
            return
        Logger.Log(f"Automatic backup written: {os.path.basename(path)}, {len(removed)} old one(s) deleted",
                   LogLevel.INFO)


def _PositiveNumber(conf: str, key: str, default: int) -> int:
    raw = str(SettingsCache.Read(conf, SECTION, key, default)).strip()
    if raw.isdigit() and (int(raw) > 0):
        return int(raw)
    Logger.Log(f"[{SECTION}] {key}={raw} is not a whole number above 0, using {default}", LogLevel.WARN)
    return default
