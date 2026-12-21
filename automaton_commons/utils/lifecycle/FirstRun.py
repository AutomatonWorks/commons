"""FirstRun: the setup wizard a clean install opens before anything else.

A conf from before the wizard is migrated to setup_done=1, and Inischema creates a new conf without
migrations, so only a clean install sees it. The wizard edits copies of the conf and the accounts file;
Finish brings them back here to replace the real ones (after restoring the backup the user imported,
if any), and the app restarts on them. Closing the wizard ends the app, and the next start opens it again.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.utils.config.IniFile import IniApply, IniRead, ReadBytes, ReplaceFiles
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import Backup
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.config.BackupArchive import BackupError
from automaton_gui.config.SharedKeys import SETUP_DONE_KEY

FINISHED = "setup_finished"


class FirstRun:

    @staticmethod
    def IsDone() -> bool:
        general = FileHelperModule.Ini.Config.Section.GENERAL
        return IniRead(FileHelper.GetConfFileLocation(), general, SETUP_DONE_KEY, "0").strip() == "1"

    @classmethod
    def Run(cls, configBlock: dict, onSetupDone: Callable[[], None] | None = None) -> None:
        """Shows the wizard; never returns: the app restarts after Finish and exits when it is closed."""
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap

        Logger.Log("First run: opening the setup wizard", LogLevel.INFO)
        reply = GuiBridge.RequestWhileShown("show_setup_wizard", {
            "config": configBlock,
            "accounts_file": FileHelper.GetAccountFileLocation(),
            "mods_id": AppBootstrap.cfg.get("modsId", ""),
        })
        if GuiBridge.JsonStr(reply, "type") != FINISHED:
            Logger.Log("Setup wizard closed; exiting", LogLevel.INFO)
            AppBootstrap.ExitApp()
            return
        cls.Apply(reply)
        if onSetupDone is not None:
            onSetupDone()
        Logger.Log("Setup finished; restarting on the new settings", LogLevel.INFO)
        AppBootstrap.Restart()

    @staticmethod
    def Apply(reply: dict) -> None:
        """Writes what the wizard staged: the imported backup first, then the reviewed conf and accounts."""
        backup = GuiBridge.JsonStr(reply, "backup")
        if backup != "":
            try:
                Backup.Restore(backup)
            except (BackupError, OSError) as error:
                Logger.Log(f"The imported backup could not be restored, keeping the reviewed settings only: {error}",
                           LogLevel.ERROR)
        confFile = FileHelper.GetConfFileLocation()
        staged = {confFile: reply["conf"], FileHelper.GetAccountFileLocation(): reply["accounts"]}
        ReplaceFiles({real: ReadBytes(copy) for real, copy in staged.items()})
        IniApply(confFile, {(FileHelperModule.Ini.Config.Section.GENERAL, SETUP_DONE_KEY): 1})
        shutil.rmtree(os.path.dirname(reply["conf"]), ignore_errors=True)
