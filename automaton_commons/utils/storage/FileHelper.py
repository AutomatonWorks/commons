"""General file/folder helpers.

The data folder is `AUTOMATON_DATA_DIR` when set, else the exe's folder in a compiled build, else the game repo's
root (the folder holding the game package's pyproject.toml), as in AHK. Every file the AHK app kept next to its
scripts (conf, accounts, sav, Locks.json, status.ini, the log and its archives) lives there, and so does the
downloaded event calendar.
"""

from __future__ import annotations

import ntpath
import os
import sys
from pathlib import Path

from automaton_commons.utils.config.SettingsCache import SettingsCache
from yorha import FormatTime, ProcessExist, Run, TickCount
from yorha.windows.Window import ProcessImagePath

# @host: the game's App and Ini constant classes (Constants.ahk2), assigned by the game's main before anything runs.
App = None
Ini = None

# A_IsCompiled: running from the exe built by automaton_commons.tools.Compiler
A_IS_COMPILED = getattr(sys, "frozen", False)


def _GameRepoRoot() -> Path:
    from automaton_gui.runtime import Game

    gameModule = Game.Module().__file__
    for folder in Path(gameModule).resolve().parents:
        if (folder / "pyproject.toml").is_file():
            return folder
    raise RuntimeError("the game's pyproject.toml was not found above " + gameModule)


def _DataDir() -> str:
    configured = os.environ.get("AUTOMATON_DATA_DIR", "")
    if configured != "":
        return str(Path(configured))
    if A_IS_COMPILED:
        return str(Path(sys.executable).parent)
    return str(_GameRepoRoot())


class FileHelper:
    dataDir = _DataDir()
    scriptImageDir = os.path.join(dataDir, ".img")
    logDir = os.path.join(dataDir, ".logs")
    imageDir = os.path.join(dataDir, "images")
    # how many end screens this process wrote: a remote run skips its own when its macro already wrote one
    endStatusWrites = 0

    @classmethod
    def GenerateFolderStructure(cls) -> None:
        try:
            # Create the app data folder structure
            os.makedirs(cls.dataDir, exist_ok=True)
            logFolder = os.path.join(cls.dataDir, "logs") if A_IS_COMPILED else cls.logDir
            os.makedirs(logFolder, exist_ok=True)
            if A_IS_COMPILED:
                os.makedirs(cls.imageDir, exist_ok=True)
        except OSError as error:
            from automaton_commons.gui.GuiBridge import GuiBridge
            from automaton_commons.i18n.Locale import Locale
            GuiBridge.Alert(Locale.Get("app.folders_failed.message").replace("{error}", str(error)),
                            Locale.Get("app.folders_failed.title"))
            raise SystemExit(1) from error

    @staticmethod
    def GetFileCount(folderPath: str) -> int:
        count = 0
        for _root, _dirs, files in os.walk(folderPath):
            count += len(files)
        return count

    @classmethod
    def GetParentScriptDir(cls) -> str:
        """The AHK app's parent folder held its data; here that is the data folder."""
        return cls.dataDir

    @classmethod
    def GetAccountFileLocation(cls) -> str:
        return os.path.join(cls.dataDir, Ini.Accounts.NAME + ".ini")

    @classmethod
    def GetConfFileLocation(cls) -> str:
        return os.path.join(cls.dataDir, Ini.Config.NAME + ".conf")

    @classmethod
    def GetCalendarFileLocation(cls) -> str:
        return os.path.join(cls.dataDir, "Calendar.json")

    @classmethod
    def GetManifestFileLocation(cls) -> str:
        return os.path.join(cls.dataDir, App.name + ".manifest.json")

    @classmethod
    def GetSavFileLocation(cls) -> str:
        cls.GenerateFolderStructure()
        return os.path.join(cls.dataDir, Ini.Save.NAME + ".sav")

    @classmethod
    def GetLocksFileLocation(cls) -> str:
        return os.path.join(cls.dataDir, "Locks.json")

    @classmethod
    def GetBackupFolder(cls) -> str:
        return os.path.join(cls.dataDir, "backups")

    @classmethod
    def GetLogFileLocation(cls) -> str:
        if A_IS_COMPILED:
            return os.path.join(cls.dataDir, "logs", App.name + ".log")
        return os.path.join(cls.GetParentScriptDir(), App.name + ".log")

    @classmethod
    def GetLogZipLocation(cls, archiveNr: int) -> str:
        cls.GenerateFolderStructure()
        folder = os.path.join(cls.dataDir, "logs") if A_IS_COMPILED else cls.logDir
        return os.path.join(folder, f"{App.name}_log-{archiveNr}.zip")

    # =======================================
    # Helpers to launch the game
    # =======================================
    # Timers ask for the PID several times a second (overlay, mods indicator, focus and audio) and a process
    # snapshot walks every process: a found PID is reused while it still runs one of the game's exes, and
    # "not running" is rechecked at most once per GAME_PID_RECHECK_MS.
    GAME_PID_RECHECK_MS = 1000
    _gamePid = {"exes": (), "pid": 0, "checkedAt": -GAME_PID_RECHECK_MS}

    @classmethod
    def GetGamePID(cls) -> int:
        gamePath = SettingsCache.Read(FileHelper.GetConfFileLocation(), Ini.Config.Section.GENERAL, "game_exe", "")
        if gamePath == "":
            return 0
        # SplitPath does not treat "/" as a separator, so a forward-slash path
        # (e.g. copy-pasted from a URL-style source) would make exeName the
        # whole tail of the path instead of just the filename.
        exeName = ntpath.basename(gamePath.replace("/", "\\"))
        exes = tuple(exe.lower() for exe in (exeName, App.gameExecutable) if (exe != ""))
        cached = cls._gamePid
        if cached["exes"] == exes:
            if cached["pid"] and (ntpath.basename(ProcessImagePath(cached["pid"])).lower() in exes):
                return cached["pid"]
            if (not cached["pid"]) and ((TickCount() - cached["checkedAt"]) < cls.GAME_PID_RECHECK_MS):
                return 0
        pid = cls._FindGamePid(exeName)
        cls._gamePid = {"exes": exes, "pid": pid, "checkedAt": TickCount()}
        return pid

    @staticmethod
    def _FindGamePid(exeName: str) -> int:
        # a game that knows its executable is found by it alone: the picked exe can be a launcher with a common
        # name (Silver Palace's Launcher.exe) that another program's process would also match
        target = App.gameExecutable if (App.gameExecutable != "") else exeName
        pid = ProcessExist(target)
        return pid if pid else 0

    @staticmethod
    def GetFolder(interactivePath: str) -> str:
        return ntpath.dirname(interactivePath)

    @classmethod
    def RunExe(cls, interactivePath: str, args: str = "") -> bool:
        if os.path.exists(interactivePath):
            target = f'"{interactivePath}" {args}' if (args != "") else interactivePath
            Run(target, cls.GetFolder(interactivePath))
            return True
        return False

    # Drop a status file Ultra-Automaton polls to know this run finished; the Manager asks the remote pipe instead.
    @classmethod
    def WriteEndStatus(cls, status: str = "completed", action: str = "") -> None:
        from automaton_commons.remote.RemoteRuns import RemoteRuns

        cls.endStatusWrites += 1
        RemoteRuns.RecordEnd(status, str(action))
        cls.GenerateFolderStructure()

        content = ("[EndScreen]\n"
                   + "status=" + status + "\n"
                   + "action=" + str(action) + "\n"
                   + "timestamp=" + FormatTime("", "yyyyMMddHHmmss") + "\n"
                   + "pid=" + str(os.getpid()) + "\n")

        with open(os.path.join(cls.dataDir, "status.ini"), "w", encoding="utf-8", newline="") as file:
            file.write(content)
