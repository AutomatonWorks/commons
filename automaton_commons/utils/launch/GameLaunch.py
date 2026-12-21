"""Starts the game and makes sure it came up: a launch whose game process never appears is
retried, and after ATTEMPTS failures the user picks Retry / Back to menu / Exit."""

from __future__ import annotations

import ntpath
import threading

from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import WaitForGameProcess
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from yorha import Checkpoint, ProcessClose, SetTimer


class GameLaunch:
    ATTEMPTS = 3

    # launchFn starts the game (or the loader / unlocker that starts it). helper_paths are the exes that
    # start it besides XXMI; a stuck one is closed before a retry, or the next launch would skip or double it.
    # Returns true once the game process runs, false when the user went back to the menu (backToMenuFn runs next)
    # or, in a manager run, when every attempt failed.
    @classmethod
    def Start(cls, launchFn, backToMenuFn, helperPaths=None) -> bool:
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap

        if helperPaths is None:
            helperPaths = []
        while True:
            Checkpoint()
            for attempt in range(1, cls.ATTEMPTS + 1):
                if attempt > 1:
                    cls._CloseHelpers(helperPaths)
                Logger.Log(f"Launching the game, attempt {attempt}/{cls.ATTEMPTS}", LogLevel.DEBUG)
                launchFn()
                if WaitForGameProcess():
                    LaunchDisplay.PlaceWindow()
                    return True
            if RemoteRuns.IsRemoteRun():
                Logger.Log(f"The game did not start after {cls.ATTEMPTS} attempts", LogLevel.ERROR)
                return False
            choice = cls._AskAfterFailure()
            if choice == "retry":
                cls._CloseHelpers(helperPaths)
            elif choice == "menu":
                # deferred so the macro that called this unwinds before the menu opens; on its own
                # thread, as the menu blocks until the user picks and the timer thread runs every timer
                SetTimer(lambda: threading.Thread(target=backToMenuFn, name="launch-menu", daemon=True).start(), -50)
                return False
            else:
                AppBootstrap.ExitApp()

    @classmethod
    def _AskAfterFailure(cls) -> str:
        from automaton_commons.gui.GuiBridge import GuiBridge

        Logger.Log(f"The game did not start after {cls.ATTEMPTS} attempts", LogLevel.ERROR)
        buttons = [
            {"id": "retry", "label": Locale.Get("launch.choice.retry"), "primary": 1},
            {"id": "menu", "label": Locale.Get("launch.choice.back_to_menu"), "primary": 0},
            {"id": "exit", "label": Locale.Get("launch.choice.exit"), "primary": 0},
        ]
        message = Locale.Get("launch.failed.message").replace("{n}", str(cls.ATTEMPTS))
        reply = GuiBridge.RequestWhileShown("show_choice", {
            "title": Locale.Get("launch.failed.title"), "message": message, "buttons": buttons,
            "dismiss": "exit", "strings": GuiBridge.Strings(),
        })
        if reply == "":
            return "exit"
        return GuiBridge.JsonStr(reply, "choice")

    # Closes only processes running from the configured paths, never every process with that name.
    @staticmethod
    def _CloseHelpers(helperPaths: list) -> None:
        import pythoncom
        import win32com.client

        # COM is per thread, and this runs on the macro thread
        pythoncom.CoInitialize()
        paths = list(helperPaths)
        paths.append(ModsToggle.LauncherPath())
        for path in paths:
            if path == "":
                continue
            path = path.replace("/", "\\")
            exeName = ntpath.basename(path)
            query = ("Select ProcessId, ExecutablePath from Win32_Process where Name='"
                     + exeName.replace("'", "''") + "'")
            for proc in win32com.client.GetObject("winmgmts:").ExecQuery(query):
                # WMI hands back NULL (None) for a process whose path it can't read
                exePath = proc.ExecutablePath
                if (exePath is None) or (exePath.lower() != path.lower()):
                    continue
                Logger.Log(f"Closing {exeName} (pid {proc.ProcessId}) before relaunching", LogLevel.DEBUG)
                ProcessClose(proc.ProcessId)
