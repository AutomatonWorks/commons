"""LaunchFlow: how an automaton decides what to do at launch, shared by the four games.
The game's main calls LaunchFlow.configure(config) before its hotkeys and LaunchFlow.decide() as its
last step. LauncherSuites, LaunchOption and config_block are the game's own (@host globals below).

Each game keeps its own switch over the launch modes (run): the modes differ in
what they start, in log wording and in the timer handling around the game start, so a
per-button callback would need a log text, an overlay flag and a stage-picker flag as well.

config:
  run          function (launchMode, stageChosen): starts the mode. stageChosen is true when
               the stage was already picked for this dispatch (remote launch or the launch menu)
  beforeMenu   optional, runs before the launch menu payload is built (inside the paused exit timer)
  onMenuReply  optional, function (reply) run when the menu returned a selection, before decide
  teams        optional, function (config block) returning [[id, label], ...] for the menu's team picker
  currentTeam  optional, the team id preselected in the menu
  onSetupDone  optional, runs once the first-run setup wizard is finished, before the restart

The config block's optional "preset_badge" is the badge text shown on the stage modes.

Games with launch modes that need a stage (LaunchOption.needs_stage) also get the
"preset" flag in the payload and the localStageChosen one-shot.
"""

from __future__ import annotations

from functools import partial

from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.updates.AppUpdater import AppUpdater
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.diagnostics.PerfTimer import PerfTimer
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule
from automaton_commons.utils.lifecycle.FirstRun import FirstRun
from automaton_commons.utils.lifecycle.LanguageChange import LanguageChange
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import ProcessExist

# @host: the game's conf file path, LauncherSuites and LaunchOption classes and config_block(), assigned by the game's main.
CONF_FILE = None
LauncherSuites = None
LaunchOption = None
configBlock = None


def _General() -> str:
    return FileHelperModule.Ini.Config.Section.GENERAL


class LaunchFlow:
    cfg: dict = {}

    @classmethod
    def Configure(cls, cfg: dict) -> None:
        cls.cfg = cfg

    @classmethod
    def MenuFn(cls) -> None:
        cls.ShowMenu()

    @classmethod
    def Decide(cls, mode="") -> None:
        commandLineRun = RemoteRuns.CommandLineRun()
        # taken before any return: a later restart inherits the environment and would open the menu too
        isMenuWanted = LanguageChange.TakeShowMenu()
        if not FirstRun.IsDone():
            if commandLineRun is not None:
                RemoteRuns.RefuseCommandLine(commandLineRun, "the first run setup is not done")
            FirstRun.Run(configBlock(), cls.cfg.get("onSetupDone"))
            return
        if (mode == "") and (commandLineRun is not None):
            if commandLineRun.refusal:
                RemoteRuns.RefuseCommandLine(commandLineRun, commandLineRun.refusal)
                return
            target = commandLineRun.target
            account = commandLineRun.account
            if commandLineRun.kind == "macro":
                fn = partial(cls.RunRemoteMacro, target)
            elif account is not None:
                fn = partial(cls.RunRemoteOnAccount, account, target)
            else:
                fn = partial(cls.RunRemote, target)
            RemoteRuns.RunFromCommandLine(commandLineRun, fn)
            return
        remoteMacro = IniRead(CONF_FILE, _General(), "remoteMacro", "")
        if remoteMacro != "":
            # One-shot remote macro command (written by Ultra-Automaton): consume the
            # key, run that single macro, and skip the launch modes entirely.
            SettingsCache.Write("", CONF_FILE, _General(), "remoteMacro")
            LauncherSuites.RunRemoteMacro(remoteMacro)
            return

        # One-shot remote launch mode (written by Ultra-Automaton): runs even when
        # the game is already open, without touching the user's launchMode.
        remoteLaunch = IniRead(CONF_FILE, _General(), "remoteLaunch", "")
        if remoteLaunch != "":
            SettingsCache.Write("", CONF_FILE, _General(), "remoteLaunch")
            cls.RunRemote(remoteLaunch)
            return
        # only a hand-started launch gets here: no remote run ever sees an update notice
        AppUpdater.CheckOnLaunch()
        if (mode == "") and ProcessExist(FileHelper.GetGamePID()):
            # manual start with the game already open: just focus it and keep the
            # hotkeys armed
            Logger.Log("Game is already open!", LogLevel.DEBUG)
            ActivateGame()
            return

        if (mode == "") and isMenuWanted:
            cls.ShowMenu()
            return

        stageChosen = cls._TakeLocalStageChosen()

        Logger.Log("----------------------------Deciding Launch Mode----------------------------", LogLevel.DEBUG)
        # Pick the mode selected via the GUI or pick the mode selected via the conf
        if mode != "":
            launchMode = cls._KnownOrMenu(mode)
        else:
            launchMode = cls._KnownOrMenu(IniRead(CONF_FILE, _General(), "launchMode", LaunchOption.LAUNCH_GUI))
        Logger.Log(f"Selected Launch Mode is: {launchMode}", LogLevel.DEBUG)
        run = cls.cfg["run"]
        run(launchMode, stageChosen)

    # A launch the manager asked for: the stage was picked on the manager's side (the account's preset stage),
    # so the picker never asks again.
    @classmethod
    def RunRemote(cls, mode: str) -> None:
        launchMode = cls._KnownOrMenu(mode)
        Logger.Log(f"Remote launch mode: {launchMode}", LogLevel.INFO)
        # what a hand-run macro left in the report belongs to no one in this run
        LauncherCoreModule.GlobalReport.Clear()
        run = cls.cfg["run"]
        run(launchMode, True)

    # One macro for the check and the run: Stop, the overlay and the game's focus work during the login, and nothing
    # else can start in between.
    @classmethod
    def RunRemoteOnAccount(cls, account: str, mode: str) -> None:
        StatusOverlay.RunMacro(LaunchOption.Label(mode), lambda: cls._RunOnAccount(account, mode))

    @classmethod
    def _RunOnAccount(cls, account: str, mode: str) -> None:
        try:
            AccountLaunch.Ensure(account, mode)
        except Refused as refused:
            LauncherCoreModule.GlobalReport.Clear()
            LauncherSuites.EndRunWithError(Locale.Get(f"login.account_check.{refused.error}"))
            return
        except Exception as error:
            LauncherCoreModule.GlobalReport.Clear()
            LauncherSuites.EndRunWithException(error)
            return
        RemoteRuns.MarkAccountVerified()
        cls.RunRemote(mode)

    @staticmethod
    def RunRemoteMacro(macroId: str) -> None:
        LauncherSuites.RunRemoteMacro(macroId)

    # A mode this game does not have opens the launch menu; running another mode instead could start the wrong run.
    @staticmethod
    def _KnownOrMenu(mode) -> str:
        launchMode = LaunchOption.Resolve(mode)
        if launchMode == "":
            Logger.Log(f"Unknown launch mode '{mode}', opening the launch menu", LogLevel.WARN)
            return LaunchOption.LAUNCH_GUI
        return launchMode

    # Open the launch menu (blocking) and act on the pick. A selection runs
    # decide(mode). Dismissing the menu means quit; a lost menu offers Retry / Exit.
    # The exit timer is paused around the blocking request so it cannot fire
    # (no game yet) and kill the app while the user is choosing.
    @classmethod
    def ShowMenu(cls) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap

        if not GuiBridge.IsConnected():
            Logger.Log("GUI host not connected; cannot show launch options.", LogLevel.WARN)
            return
        if "beforeMenu" in cls.cfg:
            beforeMenu = cls.cfg["beforeMenu"]
            beforeMenu()
        perf = PerfTimer("launch menu payload")
        payload = cls.Payload()
        perf.Lap("LaunchPayload")
        perf.Done()
        reply = cls._Pick(payload)

        if GuiBridge.JsonStr(reply, "type") != "launch_selected":
            AppBootstrap.ExitApp()
        if "onMenuReply" in cls.cfg:
            onMenuReply = cls.cfg["onMenuReply"]
            onMenuReply(reply)
        cls.Decide(GuiBridge.JsonStr(reply, "mode"))

    # Shows the launch menu and waits for the pick. A menu that never shows up, or closes
    # without its answer reaching us, offers Retry / Exit instead of leaving the app in the tray.
    @staticmethod
    def _Pick(payload: dict):
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap

        while True:
            reply = GuiBridge.RequestWhileShown("show_launch", payload)
            if reply != "":
                return reply
            Logger.Log("The launch menu closed without an answer", LogLevel.ERROR)
            buttons = [
                {"id": "retry", "label": Locale.Get("launch.choice.retry"), "primary": 1},
                {"id": "exit", "label": Locale.Get("launch.choice.exit"), "primary": 0},
            ]
            choice = GuiBridge.RequestWhileShown("show_choice", {
                "title": Locale.Get("launch.menu_lost.title"), "message": Locale.Get("launch.menu_lost.message"),
                "buttons": buttons, "dismiss": "exit", "strings": GuiBridge.Strings(),
            })
            if GuiBridge.JsonStr(choice, "choice") != "retry":
                AppBootstrap.ExitApp()

    # The show_launch payload: launch options (key as id, label, tip from LaunchOption), teams and the config block.
    @classmethod
    def Payload(cls) -> dict:
        hasStageModes = cls._HasStageModes()
        config = configBlock()
        badge = config.get("preset_badge", "")
        options = []
        for key, btn in LaunchOption.BUTTONS.items():
            tip = btn["tip"]() if callable(btn["tip"]) else btn["tip"]
            option = {"id": key, "label": LaunchOption.Label(key), "tip": tip}
            if btn.get("notWorking", False):
                option["notWorking"] = 1
            if hasStageModes:
                # "preset" flags the modes that need a stage picked before they can
                # run - the launch window uses it to pick the stage in the still-open
                # window, before ever replying.
                isPreset = 1 if LaunchOption.NeedsStage(key) else 0
                option["preset"] = isPreset
                option["badge"] = badge if isPreset else ""
            options.append(option)
        return {"options": options, "teams": cls._Teams(config), "current_team": cls.cfg.get("currentTeam", 0),
                "config": config}

    @classmethod
    def _Teams(cls, config: dict) -> list[dict]:
        if "teams" not in cls.cfg:
            return []
        teams = cls.cfg["teams"]
        return [{"id": team[0], "label": team[1]} for team in teams(config)]

    # One-shot (written by the launch menu's own preset-mode click): the stage for THIS
    # dispatch was already picked in the still-open launch window, before it
    # replied - the stage picker must not ask again. Games without stage modes have no such key.
    @classmethod
    def _TakeLocalStageChosen(cls) -> bool:
        if not cls._HasStageModes():
            return False
        chosen = str(IniRead(CONF_FILE, _General(), "localStageChosen", "0")) == "1"
        SettingsCache.Write("0", CONF_FILE, _General(), "localStageChosen")
        return chosen

    @staticmethod
    def _HasStageModes() -> bool:
        for key in LaunchOption.BUTTONS:
            if LaunchOption.NeedsStage(key):
                return True
        return False
