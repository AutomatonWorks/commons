"""LauncherCore: starting the game, getting into it and running one remote macro, the same
flow in every game.

A game's LauncherSuites extends this class and answers the hooks below; the play_game_* suites
stay in the game. Besides the hooks it relies on the game's own Game, MacroMenu, LoginManager and
GlobalReport (the @host globals below), plus AppBootstrap and LaunchFlow.
"""

from __future__ import annotations

import traceback

from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.screen.navigation.ScreenNav import BackToScreen, IsInScreen, ScreenNavError
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.GameLaunch import GameLaunch
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LoginCore import LoginCore, LoginLimited
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import ProcessExist, Sleep, TargetError, TickCount

# @host: the game's Game, MacroMenu, LoginManager classes and its GlobalReport, assigned by the game's main.
Game = None
MacroMenu = None
LoginManager = None
GlobalReport = None


def _AppBootstrap():
    from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap
    return AppBootstrap


def _LaunchFlow():
    from automaton_commons.utils.launch.LaunchFlow import LaunchFlow
    return LaunchFlow


def _Alert(message: str, title: str) -> None:
    from automaton_commons.gui.GuiBridge import GuiBridge
    GuiBridge.Alert(message, title)


def _ToastTray(message: str) -> None:
    tray = _AppBootstrap().tray
    if tray is not None:
        tray.messageRequested.emit(FileHelperModule.App.name, message)


def _IsRemoteRun() -> bool:
    from automaton_commons.remote.RemoteRuns import RemoteRuns
    return RemoteRuns.IsRemoteRun()


class LaunchImpossible(RuntimeError):
    """The game cannot be started at all (no exe set, or not found), so retrying the launch is pointless."""


class LauncherCore:
    # BackToScreen arguments used to get back to the open world
    BACK_LOOPS = 10
    BACK_DELAY_MS = 1000
    BACK_STEP_MS = 400

    # false: a running XXMI Launcher without the game still goes through ModsToggle.launch.
    # true: it counts as the game running, so LaunchGame only focuses.
    XXMI_COUNTS_AS_RUNNING = False

    # a started game shows no login screen before this, so nothing is looked for
    LAUNCH_QUIET_MS = 0

    # an all accounts run checks each account and shows its preset card itself
    accountVerified = False

    _endStatusWritesAtStart = 0

    @classmethod
    def LaunchGame(cls) -> None:
        gameExe = cls.GameExe()
        if gameExe == "":
            cls._CannotLaunch(Locale.Get("launch.game_exe.missing"))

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
            cls._CannotLaunch(Locale.Get("launch.game_exe.not_found").replace("{path}", gameExe))

    # By hand the user is told and the app exits; a manager run has nobody to tell, so it raises and the run
    # closes as an error.
    @staticmethod
    def _CannotLaunch(message: str) -> None:
        if _IsRemoteRun():
            raise LaunchImpossible(message)
        _Alert(message, Locale.Get("launch.game_exe.title"))
        _AppBootstrap().ExitApp()

    # The "Open the game" launch mode: start the game and stop at its login screen, done once the game process runs.
    @classmethod
    def OpenGame(cls) -> None:
        try:
            opened = GameLaunch.Start(lambda: cls.LaunchGame(), _LaunchFlow().MenuFn, cls.HelperPaths())
        except LaunchImpossible as e:
            cls.EndRunWithError(str(e))
            return
        FileHelper.WriteEndStatus("completed" if opened else "error")

    # The "Log in" launch mode: enter the game and stay where the login left it.
    @classmethod
    def LogIn(cls) -> None:
        if cls.EnterGameOrEnd():
            FileHelper.WriteEndStatus("completed")

    # EnterGame for a run that goes on in the game: false when it could not get in, and then the run is already
    # closed as an error (with a report when it threw), so the caller just returns. Every launch mode needs an end
    # status: the manager takes a run without one for a run that died.
    @classmethod
    def EnterGameOrEnd(cls) -> bool:
        try:
            if cls.EnterGame():
                # a manager run checks its own account before it gets here
                if not (_IsRemoteRun() or LauncherCore.accountVerified):
                    cls._CheckActiveAccount()
                return True
        except LoginLimited as limited:
            cls.EndRunWithError(str(limited))
            return False
        except Refused as refused:
            cls.EndRunWithError(Locale.Get(f"login.account_check.{refused.error}"))
            return False
        except Exception as e:
            cls.EndRunWithException(e)
            return False
        FileHelper.WriteEndStatus("error")
        return False

    # The game goes on with its own saved session, whichever account the launch menu has selected.
    @staticmethod
    def _CheckActiveAccount() -> None:
        if AccountLaunch.EnsureActive():
            return
        name = AccountSettings.DisplayName(AccountSettings.GetActive())
        message = Locale.Get("login.account_check.not_checked").replace("{name}", name)
        Logger.Log(message, LogLevel.WARN)
        _ToastTray(message)

    # A manager run without an account plays on whichever one is in game.
    @staticmethod
    def _OpensOnAnotherAccount() -> bool:
        if LoginCore.loginSlot is not None:
            return AccountLaunch.OpensOnAnother(LoginCore.loginSlot)
        return (not _IsRemoteRun()) and AccountLaunch.OpensOnAnother(str(AccountSettings.GetActive()))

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
                cls.ReturnToWorld()
            except ScreenNavError as navErr:
                Logger.Log(str(navErr), LogLevel.WARN)
            if IsInScreen(cls.InGameScreen(), 500):
                Logger.Log("Already in game", LogLevel.DEBUG)
                return True

        # asked before the launch: the game rewrites its files while it opens
        opensOnAnother = (not wasRunning) and cls._OpensOnAnotherAccount()
        if wasRunning:
            cls.LaunchGame()
        elif not GameLaunch.Start(lambda: cls.LaunchGame(), _LaunchFlow().MenuFn, cls.HelperPaths()):
            return False
        startedAt = TickCount()
        ActivateGame()
        if not wasRunning:
            Sleep(cls.LAUNCH_QUIET_MS - (TickCount() - startedAt))

        # If Login succeeded
        if LoginManager.LogIntoGame(opensOnAnother):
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
    # The whole run is one macro: started from the remote thread, RunById would only spawn the macro
    # thread and the end screen (and the manager's power action) would fire before the macro ran.
    @classmethod
    def RunRemoteMacro(cls, id_: str) -> None:
        StatusOverlay.RunMacro(MacroMenu.LabelOf(id_), lambda: cls._RunRemoteMacro(id_))

    @classmethod
    def _RunRemoteMacro(cls, id_: str) -> None:
        Logger.Log(f"-------------------Remote macro: {id_} (via EnterGame)----------------", LogLevel.INFO)

        GlobalReport.Clear()
        if not cls.EnterGameOrEnd():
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
    # A manager run has nobody to alert or to pick: it ends as an error instead.
    @classmethod
    def _AbortPreset(cls, reason: str) -> None:
        if _IsRemoteRun():
            cls.EndRunWithError(reason)
            return
        _Alert(reason, Locale.Get("launch.preset.title"))
        if not ProcessExist(FileHelper.GetGamePID()):
            _LaunchFlow().ShowMenu()  # keeps the app waiting for another pick

    # Closes the run as an error with the reason in its report, for what a manager run cannot ask anyone about.
    @staticmethod
    def EndRunWithError(reason: str) -> None:
        Logger.Log(reason, LogLevel.ERROR)
        GlobalReport.AddItem("failed", reason)
        FileHelper.WriteEndStatus("error")
        GlobalReport.EndReport()

    @staticmethod
    def EndRunWithException(error: Exception) -> None:
        Logger.Log(str(error), LogLevel.ERROR)
        Logger.Log(traceback.format_exc(), LogLevel.ERROR)
        GlobalReport.AddError(error)
        FileHelper.WriteEndStatus("error")
        GlobalReport.EndReport()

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

    # Backs out of whatever a game that was already running shows when a run starts.
    @classmethod
    def ReturnToWorld(cls) -> None:
        BackToScreen(cls.InGameScreen(), cls.BACK_LOOPS, cls.BACK_DELAY_MS, cls.BACK_STEP_MS)

    # Also used to verify the open world before a paused queue can change accounts.
    @classmethod
    def BackToGame(cls) -> bool:
        try:
            return BackToScreen(cls.InGameScreen(), cls.BACK_LOOPS, cls.BACK_DELAY_MS, cls.BACK_STEP_MS)
        except ScreenNavError as navErr:
            GlobalReport.AddError(navErr)
            return False

    # Runs just before the macro of a remote run.
    @classmethod
    def BeginRemoteRun(cls) -> None:
        GlobalReport.Clear()
        cls._endStatusWritesAtStart = FileHelper.endStatusWrites

    # Many macros close their own run (end screen, report): close only what they did not, or the end screen key
    # is pressed twice and toggles the menu shut again, and a second report window opens.
    @classmethod
    def FinishRemoteRun(cls, id_: str) -> None:
        if not cls._EndScreenWritten():
            Game.EndScreen()
        if not GlobalReport.ended:
            GlobalReport.AddItem("done", Locale.Get("launch.remote.done").replace("{id}", id_))
            GlobalReport.EndReport()

    # The macro of a remote run threw: back out and close the run as an error. The caller then reports the error.
    @classmethod
    def AbortRemoteRun(cls) -> None:
        if cls._EndScreenWritten():
            FileHelper.WriteEndStatus("error")
            return
        cls.BackToGame()
        Game.EndScreen("error")

    @classmethod
    def _EndScreenWritten(cls) -> bool:
        return FileHelper.endStatusWrites != cls._endStatusWritesAtStart
