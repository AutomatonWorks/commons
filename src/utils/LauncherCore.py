"""LauncherCore: starting the game, getting into it and running one remote macro, the same
flow in every game.

A game's LauncherSuites extends this class and answers the hooks below; the play_game_* suites
stay in the game. Besides the hooks it relies on the game's own Game, MacroMenu, LoginManager and
GlobalReport (the @host globals below), plus AppBootstrap and LaunchFlow.
"""

from __future__ import annotations

import traceback

from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.screen.ScreenNav import BackToScreen, IsInScreen, ScreenNavError
from automaton_commons.utils import FileHelper as FileHelperModule
from automaton_commons.utils.FileHelper import FileHelper
from automaton_commons.utils.GameLaunch import GameLaunch
from automaton_commons.utils.IniFile import IniRead
from automaton_commons.utils.LaunchDisplay import LaunchDisplay
from automaton_commons.utils.Logger import Logger, LogLevel
from automaton_commons.utils.ModsToggle import ModsToggle
from yorha import ProcessExist, TargetError

# @host: the game's Game, MacroMenu, LoginManager classes and its GlobalReport, assigned by the game's main.
Game = None
MacroMenu = None
LoginManager = None
GlobalReport = None


def _AppBootstrap():
    from automaton_commons.utils.AppBootstrap import AppBootstrap
    return AppBootstrap


def _LaunchFlow():
    from automaton_commons.utils.LaunchFlow import LaunchFlow
    return LaunchFlow


def _Alert(message: str, title: str) -> None:
    from automaton_commons.gui.GuiBridge import GuiBridge
    GuiBridge.Alert(message, title)


class LauncherCore:
    # BackToScreen arguments used to get back to the open world
    BACK_LOOPS = 10
    BACK_DELAY_MS = 1000
    BACK_STEP_MS = 400

    # false: a running XXMI Launcher without the game still goes through ModsToggle.launch.
    # true: it counts as the game running, so LaunchGame only focuses.
    XXMI_COUNTS_AS_RUNNING = False

    @classmethod
    def LaunchGame(cls) -> None:
        gameExe = cls.GameExe()
        if gameExe == "":
            _Alert(Locale.Get("launch.game_exe.missing"), Locale.Get("launch.game_exe.title"))
            _AppBootstrap().ExitApp()

        xxmiRunning = ProcessExist("XXMI Launcher.exe")
        if ProcessExist(FileHelper.GetGamePID()) or (cls.XXMI_COUNTS_AS_RUNNING and xxmiRunning):
            Logger.Log("Game is already running, focusing on it!", LogLevel.DEBUG)
            try:
                ActivateGame()
            except TargetError:
                Logger.Log("Could not focus into the game. Maybe it's still being launched?", LogLevel.ERROR)
            return

        if ModsToggle.Launch():
            Logger.Log("Launching the game through XXMI!", LogLevel.DEBUG)
        elif xxmiRunning:
            # XXMI is up and will handle the launch; don't start the vanilla exe
            Logger.Log("XXMI Launcher is running, leaving the launch to it", LogLevel.DEBUG)
        elif cls.LaunchViaHelper():
            return
        elif FileHelper.RunExe(gameExe, cls.LaunchArgs()):
            Logger.Log("Launching the game!", LogLevel.DEBUG)
        else:
            _Alert(Locale.Get("launch.game_exe.not_found").replace("{path}", gameExe), Locale.Get("launch.game_exe.title"))
            _AppBootstrap().ExitApp()

    # Returns true when the game is in the open world, false when the launch or the login did not get there.
    @classmethod
    def EnterGame(cls) -> bool:
        Logger.Log("----------------------------------EnterGame---------------------------------", LogLevel.DEBUG)

        # Game already running: macros can't start from a random screen, so Esc back to the open world first. If that fails it falls through to the login flow.
        wasRunning = ProcessExist(FileHelper.GetGamePID())
        if wasRunning:
            try:
                ActivateGame()
            except TargetError:
                pass
            try:
                BackToScreen(cls.InGameScreen(), cls.BACK_LOOPS, cls.BACK_DELAY_MS, cls.BACK_STEP_MS)
            except ScreenNavError as navErr:
                Logger.Log(str(navErr), LogLevel.WARN)
            if IsInScreen(cls.InGameScreen(), 500):
                Logger.Log("Already in game", LogLevel.DEBUG)
                return True

        # The exit timer must not fire while the process is still starting up -
        # it genuinely does not exist yet during this window, and the timer
        # would kill the app mid-launch. Re-armed once the process is
        # confirmed (or definitely failed to appear, so a broken launch
        # doesn't hang forever instead of reporting it).
        # A stop (Reload) during the wait raises MacroStopped: without the finally the timer stays off for good.
        appBootstrap = _AppBootstrap()
        appBootstrap.PauseExitTimer()
        try:
            if wasRunning:
                cls.LaunchGame()
            elif not GameLaunch.Start(lambda: cls.LaunchGame(), _LaunchFlow().MenuFn, cls.HelperPaths()):
                return False
        finally:
            appBootstrap.ResumeExitTimer()
        ActivateGame()

        # If Login succeeded
        if LoginManager.LogIntoGame():
            if IsInScreen(cls.InGameScreen(), 500):
                Logger.Log("Loaded in", LogLevel.DEBUG)
                return True
            Logger.Log("Stopped for some reason", LogLevel.DEBUG)
            return False
        Logger.Log("Login failed", LogLevel.ERROR)
        return False

    # Run a single MacroMenu macro by id (remote command from Ultra-Automaton).
    # Enters the game first if needed, then signals completion through the game's end screen so
    # the orchestrator's status contract works like the launch suites.
    @classmethod
    def RunRemoteMacro(cls, id_: str) -> None:
        Logger.Log(f"-------------------Remote macro: {id_} (via EnterGame)----------------", LogLevel.INFO)

        try:
            if not cls.EnterGame():
                return
        except Exception as e:
            Logger.Log(str(e), LogLevel.ERROR)
            Logger.Log(traceback.format_exc(), LogLevel.ERROR)
            GlobalReport.AddError(e)
            GlobalReport.EndReport()
            return

        cls.BeginRemoteRun()
        try:
            MacroMenu.RunById(id_)
            cls.FinishRemoteRun(id_)
        except Exception as e:
            Logger.Log(str(e), LogLevel.ERROR)
            Logger.Log(traceback.format_exc(), LogLevel.ERROR)
            cls.AbortRemoteRun()
            GlobalReport.AddError(e)
            GlobalReport.EndReport()
        Logger.Log(f"-------------------Finished remote macro: {id_}----------------", LogLevel.INFO)

    # Alert and abort instead of exiting, so the user gets another pick without restarting the app.
    @classmethod
    def _AbortPreset(cls, reason: str) -> None:
        appBootstrap = _AppBootstrap()
        appBootstrap.PauseExitTimer()
        _Alert(reason, Locale.Get("launch.preset.title"))
        if not ProcessExist(FileHelper.GetGamePID()):
            _LaunchFlow().ShowMenu()  # keeps the app waiting for another pick
        else:
            appBootstrap.ResumeExitTimer()

    # =======================================
    # Hooks
    # =======================================

    # The PixelDef (or group) that shows the open world.
    @classmethod
    def InGameScreen(cls):
        raise RuntimeError("LauncherCore.InGameScreen must be overridden")

    @classmethod
    def GameExe(cls) -> str:
        return IniRead(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, "game_exe")

    # Extra command line args for the vanilla exe.
    @classmethod
    def LaunchArgs(cls) -> str:
        return LaunchDisplay.Args()

    # A game that starts through a helper exe (FPS unlocker) runs it here and returns true; false goes on to the vanilla exe.
    @classmethod
    def LaunchViaHelper(cls) -> bool:
        return False

    # Exes besides XXMI that start the game: a stuck one is closed before GameLaunch retries.
    @classmethod
    def HelperPaths(cls) -> list:
        return []

    # Runs just before the macro of a remote run.
    @classmethod
    def BeginRemoteRun(cls) -> None:
        GlobalReport.Clear()

    # The macro of a remote run finished without error: close the run and report it.
    @classmethod
    def FinishRemoteRun(cls, id_: str) -> None:
        Game.EndScreen()
        GlobalReport.Add(Locale.Get("launch.remote.done").replace("{id}", id_))
        GlobalReport.EndReport()

    # The macro of a remote run threw: back out and close the run as an error. The caller then reports the error.
    @classmethod
    def AbortRemoteRun(cls) -> None:
        try:
            BackToScreen(cls.InGameScreen(), cls.BACK_LOOPS, cls.BACK_DELAY_MS, cls.BACK_STEP_MS)
        except ScreenNavError as navErr:
            GlobalReport.AddError(navErr)
        Game.EndScreen("error")
