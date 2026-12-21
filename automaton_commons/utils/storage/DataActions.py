"""The Data menu's actions, sent by the GUI as data_action notifications: create a backup, restore one."""

from __future__ import annotations

import os
from collections.abc import Callable

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import Backup
from automaton_gui.config.BackupArchive import BackupError

CREATE = "create"
RESTORE = "restore"


class DataActions:

    @classmethod
    def Handle(cls, action: str, path: str, backupFirst: bool, restart: Callable[[], None]) -> None:
        if action == CREATE:
            cls.CreateBackup()
        elif action == RESTORE:
            cls.RestoreBackup(path, backupFirst, restart)
        else:
            Logger.Log(f"Unknown data action: {action}", LogLevel.WARN)

    @staticmethod
    def CreateBackup() -> None:
        try:
            path = Backup.Create(Backup.MANUAL)
        except OSError as error:
            Logger.Log(f"Backup failed: {error}", LogLevel.ERROR)
            GuiBridge.Alert(Locale.Get("data.backup_failed.message").replace("{1}", str(error)),
                            Locale.Get("data.backup_failed.title"))
            return
        Logger.Log("Backup written: " + path, LogLevel.INFO)
        GuiBridge.Alert(Locale.Get("data.backup_saved.message").replace("{1}", os.path.basename(path)),
                        Locale.Get("data.backup_saved.title"))

    # The current files are only backed up once the zip is known to be restorable.
    @staticmethod
    def RestoreBackup(path: str, backupFirst: bool, restart: Callable[[], None]) -> None:
        try:
            Backup.Validate(path)
            if backupFirst:
                Logger.Log("Backup of the current files before the restore: " + Backup.Create(Backup.MANUAL),
                           LogLevel.INFO)
            Backup.Restore(path)
        except BackupError as error:
            Logger.Log(f"Restore of {path} refused: {error}", LogLevel.WARN)
            GuiBridge.Alert(Locale.Get(error.textId).replace("{1}", error.detail),
                            Locale.Get("data.restore_failed.title"))
            return
        except OSError as error:
            Logger.Log(f"Restore of {path} failed: {error}", LogLevel.ERROR)
            GuiBridge.Alert(Locale.Get("data.restore_failed.message").replace("{1}", str(error)),
                            Locale.Get("data.restore_failed.title"))
            return
        Logger.Log(f"Restored {path}; restarting", LogLevel.INFO)
        restart()
