"""AppBootstrap: the startup every game's main shares, in the order ZZZ runs it.
The game's main calls AppBootstrap.run(config) once and AppBootstrap.finish_startup() after its
hotkeys. LaunchOption, MacroMenu and Lock are the game's own (@host globals below).
It also owns the app's exit, reload and manual pause, and installs the tray icon (gui/TrayMenu).

config (a dict, every key optional):
  modsId             ModsToggle.configure id (ZZMI, SRMI, GIMI); "" for a game without mods
  savFile            true when the game keeps a .sav file the IniUpdater maintains
  unsupportedContext true for a game with no contextual action yet
  contextAction      false for a game that registers no contextual action key nor its on/off toggle (default true)
  postedClicks       true for a game whose anti-cheat drops injected clicks: hold-click posts window messages
  afterPythonSetup   function run where the AHK app had set up the GUI files and venv
  afterMods          function run after ModsToggle.configure, before the overlay starts
  afterTimers        function run once the standard timers are armed (extra timers, ScreenKeys)
"""

from __future__ import annotations

import atexit
import ctypes
import faulthandler
import os
import signal
import sys
import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QObject, QThread, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.menus.TrayMenu import TrayIcon
from automaton_commons.gui.overlay.OverlayLegend import OverlayLegend
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.libs.Ocr import OCR
from automaton_commons.remote import RemoteApi
from automaton_commons.remote.RemoteRuns import HALTED_BY_USER, RemoteRuns
from automaton_commons.screen.capture.LibScreen import (
    AssertSupportedResolution,
    CloseConsole,
    PlaceConsole,
    PrintScreenReport,
    SetupConsole,
)
from automaton_commons.updates.AppUpdater import CHECK_NOTIFY, AppUpdater
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.config.IniUpdater import IniUpdater
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics import Logger as LoggerModule
from automaton_commons.utils.diagnostics import SystemReport, UncaughtErrors
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel, levelNum
from automaton_commons.utils.diagnostics.PerfTimer import PerfTimer
from automaton_commons.utils.hotkeys.ReloadKeyFocus import ReloadKeyFocus
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.lifecycle import EmergencyStop
from automaton_commons.utils.lifecycle.GameWatcher import GameWatcher
from automaton_commons.utils.lifecycle.LanguageChange import LanguageChange
from automaton_commons.utils.login.LastUsed import LastUsed
from automaton_commons.utils.macros.BasicAutoCore import BasicAutoCore
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.reporting.ReportCore import ReportCore
from automaton_commons.utils.screen.ImageLoader import ImageLoader
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.BackupRunner import BackupRunner
from automaton_commons.utils.storage.DataActions import DataActions
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_commons.utils.updates.AppVersion import AppVersion
from automaton_commons.utils.updates.Manifest import Manifest
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads
from yorha import (
    ClearHotkeys,
    HookDropped,
    IsAdmin,
    IsPaused,
    RelaunchAsAdmin,
    RelaunchOverlapped,
    ReleaseHeldInputs,
    RequestStop,
    SetDefaultMouseSpeed,
    SetKeyDelay,
    SetMouseCurvedMotion,
    SetMouseDelay,
    SetPaused,
    SetSuspendExempt,
    SetTimer,
    Sleep,
    Suspend,
    Suspended,
    WaitForReplacedProcess,
    WinActive,
    WinExist,
    WinGetTitle,
)
from yorha import Win32Api as api

# The reload hands its key press time (epoch ms) to the new process, so PerfMetrics can time the whole reload.
EXIT_WATCHDOG_S = 2
RELOAD_ENV = "AUTOMATON_RELOAD_AT_MS"

# @host: the game's LaunchOption, MacroMenu and Lock classes, assigned by the game's main.
LaunchOption = None
MacroMenu = None
Lock = None

# The game's conf file, set by run() (the AHK `global CONF_FILE`).
CONF_FILE = None

SINGLE_INSTANCE_WAIT_MS = 1000
ASFW_ANY = -1
CTRL_C_POLL_MS = 200

# Hotkeys that keep working while a bot owns the input (LockHotkeysTo): the status bar's own controls (reload,
# kill, fold, hide, darken), the boss key and the game mute.
LOCK_CONTROL_HOTKEYS = [hint["name"] for hint in OverlayLegend.HINTS] + ["BossKeyHK", "MuteGameHK"]


class _QtCaller(QObject):
    """Runs a callable on the Qt thread and wakes the caller when it is done."""

    call = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(self._Run)

    @staticmethod
    def _Run(fn: Callable[[], None], done: threading.Event) -> None:
        try:
            fn()
        finally:
            done.set()


def _OnQtThread() -> bool:
    app = QCoreApplication.instance()
    return (app is not None) and (QThread.currentThread() is app.thread())


class AppBootstrap:
    manualPause = False
    # the hotkeys that still fire while a bot owns the input (LockHotkeysTo); empty when nothing is locked
    lockedKeys: list[str] = []
    firstStatementMs = 0.0
    # epoch ms: when this process was asked to reload, and when the reload that started it was pressed
    reloadRequestedAt = 0.0
    reloadPressedAt = 0.0
    replacedProcessWaitMs = 0.0
    _exitWatchdogFile = None
    cfg: dict = {}
    perf: PerfTimer | None = None
    exitCode = 0
    tray = None
    _caller: _QtCaller | None = None
    _instanceServer: QLocalServer | None = None
    _onSave: list[Callable[[], None]] = []
    _console = 0

    @classmethod
    def Run(cls, cfg: dict) -> None:
        global CONF_FILE
        cls.cfg = cfg
        UncaughtErrors.Install()
        SetKeyDelay(25)
        SetMouseDelay(5)
        SetDefaultMouseSpeed(12, 6)
        SetMouseCurvedMotion(100, 0)
        atexit.register(cls._OnExit)

        CONF_FILE = FileHelper.GetConfFileLocation()
        cls.perf = PerfTimer("startup")
        cls.perf.Note("process start to first statement", cls.firstStatementMs)
        cls.perf.Note("process start to startup timer", PerfTimer.ProcessAgeMs())
        reloadAt = os.environ.pop(RELOAD_ENV, "")
        if reloadAt:
            cls.reloadPressedAt = float(reloadAt)
            processStartedAt = (time.time() * 1000) - PerfTimer.ProcessAgeMs()
            cls.perf.Note("reload key to new process start", round(processStartedAt - cls.reloadPressedAt, 1))
            cls.perf.Note("waited for the old process", cls.replacedProcessWaitMs)
        cls._ReadLogLevel()
        cls.perf.Lap("conf and log level")

        AppVersion.AssertCommons(FileHelperModule.App.minCommons)
        cls._ExportManifest()
        cls._EnsureAdmin()
        cls._SetupPython()
        cls._StartGuiHost()
        cls._PrepareConsoleAndImages()
        cls._StartLog()
        cls._UpdateSettings()
        LastUsed.StartCounting()
        cls._ConfigureRemoteRuns()
        RemoteApi.Serve(MacroStack.Running)
        cls._StartTimers()

    @classmethod
    def FinishStartup(cls) -> None:
        if cls.reloadPressedAt:
            cls.perf.Note("reload key to ready", round((time.time() * 1000) - cls.reloadPressedAt, 1))
        cls.perf.Done()
        cls.ApplyOnSave(lambda: LanguageChange.Check(cls.Restart))
        # after the hotkeys and the tray: loading the models would otherwise slow the startup down
        cls.ApplyOnSave(lambda: OCR.Preload("" if (Locale.GameLang() == Locale.DEFAULT) else Locale.OcrLanguage()))

    # Runs on the watcher thread the moment the game exits: a macro left running would click and type into
    # whatever window now sits where the game was.
    @classmethod
    def _OnGameClosed(cls) -> None:
        Logger.Log("Game closed: stopping every macro and exiting", LogLevel.INFO)
        RequestStop()
        ReleaseHeldInputs()
        cls.ExitApp()

    @classmethod
    def ToggleManualPause(cls) -> None:
        if cls.lockedKeys:
            return
        cls.manualPause = not cls.manualPause
        Suspend(cls.manualPause)
        Logger.Log(("Pause key: paused" if cls.manualPause else "Pause key: resumed"), LogLevel.INFO)
        # Suspend only stops hotkeys; pausing the thread underneath freezes a macro that is already running.
        if IsPaused() != cls.manualPause:
            SetPaused(cls.manualPause)

    @classmethod
    def SuspendOnGameInactive(cls) -> None:
        if cls.manualPause or cls.lockedKeys:
            return
        if WinActive(f"ahk_pid {FileHelper.GetGamePID()}"):
            if Suspended():
                cls._SetTrayIcon("game.ico")
                Suspend(False)
                Logger.Log("Game active: hotkeys on", LogLevel.VERBOSE)
        elif not Suspended():
            cls._SetTrayIcon("suspend.ico")
            Suspend(True)
            front = WinGetTitle("A") if WinExist("A") else "no window"
            Logger.Log(f"Game not active ({front!r} in front): hotkeys suspended", LogLevel.VERBOSE)

    # A bot that owns the input (fishing, a rhythm game) leaves only its stop keys and the app and status bar
    # controls working: every other hotkey, the pause key and the tray's suspend toggle stay off until UnlockHotkeys.
    @classmethod
    def LockHotkeysTo(cls, keys: list[str]) -> None:
        registered = IniValidator.registeredKeys
        controls = [registered.get(name, "") for name in LOCK_CONTROL_HOTKEYS]
        pauseKey = registered.get("PauseHK", "")
        cls.lockedKeys = [key for key in [*keys, *controls] if key != ""]
        if pauseKey != "":
            SetSuspendExempt(pauseKey, False)
        for key in cls.lockedKeys:
            SetSuspendExempt(key)
        Suspend(True)
        Logger.Log(f"Hotkeys locked to {', '.join(cls.lockedKeys)}", LogLevel.DEBUG)

    @classmethod
    def UnlockHotkeys(cls) -> None:
        if not cls.lockedKeys:
            return
        for key in cls.lockedKeys:
            SetSuspendExempt(key, False)
        pauseKey = IniValidator.registeredKeys.get("PauseHK", "")
        if pauseKey != "":
            SetSuspendExempt(pauseKey)
        cls.lockedKeys = []
        # SuspendOnGameInactive suspends them again on its next tick if the game is not in front
        Suspend(cls.manualPause)
        Logger.Log("Hotkeys unlocked", LogLevel.DEBUG)

    # Windows drops a low-level hook that answers too slowly; without it no hotkey fires. Elevated runs
    # only: a hook without admin rights never sees input aimed at elevated windows, which looks the same.
    @staticmethod
    def CheckInputHook() -> None:
        if IsAdmin() and HookDropped(lambda message: Logger.Log(message, LogLevel.VERBOSE)):
            Logger.Log("Windows dropped the keyboard and mouse hook, reinstalled it", LogLevel.ERROR)

    # ExitApp: stops the macro and closes the GUI (after an open report, as GuiHost does on "quit").
    # From any thread but the Qt one the calling thread ends here too.
    @classmethod
    def ExitApp(cls, code: int = 0) -> None:
        cls.exitCode = code
        cls._ArmExitWatchdog()
        RequestStop()
        if not GuiBridge.IsConnected():
            raise SystemExit(code)
        GuiBridge.Send("quit")
        if not _OnQtThread():
            raise SystemExit(code)

    # Only one copy runs. A second launch makes the running copy run onSecondLaunch (on
    # its own thread) and returns True: the caller exits. Otherwise this copy listens for later launches.
    @classmethod
    def SingleInstance(cls, name: str, onSecondLaunch: Callable[[], None]) -> bool:
        running = QLocalSocket()
        # the running copy may bring its window to the front: this launch is what the user just did
        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
        running.connectToServer(name)
        if running.waitForConnected(SINGLE_INSTANCE_WAIT_MS):
            running.waitForDisconnected(SINGLE_INSTANCE_WAIT_MS)
            return True
        QLocalServer.removeServer(name)
        server = QLocalServer()
        # an elevated copy still answers a launch without admin rights
        server.setSocketOptions(QLocalServer.SocketOption.WorldAccessOption)
        server.newConnection.connect(lambda: cls._SecondLaunch(onSecondLaunch))
        server.listen(name)
        cls._instanceServer = server
        return False

    @classmethod
    def _SecondLaunch(cls, onSecondLaunch: Callable[[], None]) -> None:
        cls._instanceServer.nextPendingConnection().disconnectFromServer()
        Logger.Log("Launched again: focusing the game", LogLevel.INFO)
        threading.Thread(target=onSecondLaunch, name="second-launch", daemon=True).start()

    # Qt's event loop keeps Python from seeing Ctrl+C; a short timer hands control back so the handler runs.
    @classmethod
    def ExitOnCtrlC(cls) -> None:
        signal.signal(signal.SIGINT, lambda *_: cls.ExitApp())
        cls._signalTimer = QTimer(interval=CTRL_C_POLL_MS, timeout=lambda: None)
        cls._signalTimer.start()

    # Reload (the panic button): stops every macro and action. With [Dev] FullReload it also ends this
    # process and starts the app again with the same command line, so code changes are picked up.
    @classmethod
    def Reload(cls) -> None:
        # the panic button stops everything: the manager's queue too, not only the step it is on
        RemoteRuns.MarkHalted(HALTED_BY_USER)
        if not DevMode.FullReload():
            cls._StopEverything()
            return
        Logger.Log("Reload: stopping everything and restarting", LogLevel.INFO)
        cls.Restart()

    @classmethod
    def _StopEverything(cls) -> None:
        EmergencyStop.Start(lambda: cls.ToggleManualPause() if cls.manualPause else None)

    # Ends this process and starts the app again with the same command line (a full reload, a backup restore).
    @classmethod
    def Restart(cls) -> None:
        cls.reloadRequestedAt = time.time() * 1000
        os.environ[RELOAD_ENV] = str(cls.reloadRequestedAt)
        RequestStop()
        # the new process knows nothing of the run: the manager sees the app restarted, this log says why
        if RemoteRuns.IsRemoteRun():
            Logger.Log("Restarting during a remote run: the run ends here as an error", LogLevel.WARN)
            FileHelper.WriteEndStatus("error")
        # without a remote run the command line asked for: a reload must not start that run again
        RelaunchOverlapped([sys.executable, *RemoteRuns.WithoutRunArgs(sys.orig_argv[1:])])
        cls._ArmExitWatchdog(kill=True)
        cls.ExitApp()

    @classmethod
    def InstallTray(cls, openMacros: Callable[[], None], configFn: Callable[[], dict]) -> None:
        def Create() -> None:
            cls.tray = TrayIcon(openMacros, configFn)

        cls.RunOnQt(Create)

    # Blocks until fn ran on the Qt thread (windows, timers and the tray live there).
    @classmethod
    def RunOnQt(cls, fn: Callable[[], None]) -> None:
        if _OnQtThread():
            fn()
            return
        if cls._caller is None:
            caller = _QtCaller()
            caller.moveToThread(QCoreApplication.instance().thread())
            cls._caller = caller
        done = threading.Event()
        cls._caller.call.emit(fn, done)
        done.wait()

    @classmethod
    def _SetTrayIcon(cls, name: str) -> None:
        if cls.tray is None:
            return
        try:
            cls.tray.iconRequested.emit(ImageLoader.Get(name))
        except RuntimeError:
            pass

    # A replacement copy waits for this one: called before anything the two would share.
    @classmethod
    def WaitForReplacedProcess(cls) -> None:
        cls.replacedProcessWaitMs = WaitForReplacedProcess()

    # If the exit is still running 2 s later, every thread's stack goes to the log: a hang shows where it is.
    # With kill the process also ends then: a restart must not wait on a hung GUI or an open report while the
    # new copy waits on this one. faulthandler's watchdog is native, so it fires even with the GIL stuck.
    @classmethod
    def _ArmExitWatchdog(cls, kill: bool = False) -> None:
        if cls._exitWatchdogFile is not None:
            return
        try:
            cls._exitWatchdogFile = open(FileHelper.GetLogFileLocation(), "a", encoding="utf-8")  # noqa: SIM115
        except OSError:
            return
        faulthandler.dump_traceback_later(EXIT_WATCHDOG_S, file=cls._exitWatchdogFile, exit=kill)

    # Runs after the other exit handlers (registered later, run first). Ends with TerminateProcess: Python's own
    # shutdown once hung for 4 s with macro threads still inside native code, and os._exit crashes in PySide's DLL detach.
    @classmethod
    def _OnExit(cls) -> None:
        cls._ArmExitWatchdog()
        timed = bool(cls.reloadRequestedAt) and (cls.perf is not None) and cls.perf.enabled
        if timed:
            Logger.Log(f"[PERF] reload: {round((time.time() * 1000) - cls.reloadRequestedAt, 1)} ms from the key to exit", LogLevel.DEBUG)
        GuiBridge.Quit()
        if timed:
            Logger.Log(f"[PERF] reload: {round((time.time() * 1000) - cls.reloadRequestedAt, 1)} ms from the key to the GUI closed", LogLevel.DEBUG)
        threads = ", ".join(f"{thread.name}{' (daemon)' if thread.daemon else ''}"
                            for thread in threading.enumerate() if thread is not threading.current_thread())
        Logger.Log(f"Exit: threads still running: {threads or 'none'}", LogLevel.DEBUG)
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.flush()
        api.TerminateProcess(api.GetCurrentProcess(), cls.exitCode)

    @staticmethod
    def _ReadLogLevel() -> None:
        level = IniRead(CONF_FILE, FileHelperModule.Ini.Config.Section.GENERAL, "log_level", LogLevel.INFO)
        LoggerModule.LOG_LEVEL = IniValidator.ValidateLogLevel(level)
        LoggerModule.LOG_WAIT = levelNum[LoggerModule.LOG_LEVEL] <= levelNum[LogLevel.VERBOSE]

    # Creates the app folders and the manifest Ultra-Automaton reads. A manifest run ends here.
    @classmethod
    def _ExportManifest(cls) -> None:
        from automaton_commons.utils.launch import LaunchFlow

        try:
            FileHelper.GenerateFolderStructure()
            RemoteApi.canVerifyOverworld = bool(LaunchFlow.LauncherSuites.InGameScreen())
            Manifest.Export(LaunchOption, MacroMenu, Lock)
        except Exception as e:
            Logger.LogException(e)
            ReportCore.ShowError(e, Locale.Get("app.write_failed.heading"))
        cls.perf.Lap("folders and manifest")
        if Manifest.IsExportRun():
            cls.ExitApp()

    # What the manager's agent may start through the remote pipe, and how a run is watched.
    @staticmethod
    def _ConfigureRemoteRuns() -> None:
        from automaton_commons.utils.launch.LaunchFlow import LaunchFlow

        RemoteRuns.Configure(
            launch=LaunchFlow.RunRemote, launchOnAccount=LaunchFlow.RunRemoteOnAccount,
            macro=LaunchFlow.RunRemoteMacro, modes=lambda: LaunchOption.RemoteKeys(), macros=MacroMenu.ManifestJson, userMacro=MacroStack.Active,
            progress=lambda: (MacroStack.Label(), MacroStack.StepText()),
            stopMacros=AppBootstrap._StopEverything,
        )

    # Rerun the app with administrator rights if required.
    @classmethod
    def _EnsureAdmin(cls) -> None:
        if not IsAdmin():
            Logger.Log("Not elevated, relaunching as administrator", LogLevel.INFO)
            argv = sys.orig_argv if getattr(sys, "frozen", False) else sys.orig_argv[1:]
            # the elevated copy must become the single instance, not find this one and take itself for a second launch
            if cls._instanceServer is not None:
                cls.RunOnQt(cls._instanceServer.close)
            if not RelaunchAsAdmin(argv):
                GuiBridge.Alert(Locale.Get("app.admin_launch_failed.message").replace("{1}", "the elevation was declined"),
                                Locale.Get("app.admin_launch_failed.title"))
                cls.ExitApp()
            Sleep(1000)
            # #SingleInstance Force closed this instance once the elevated one started
            cls.ExitApp()
        cls.perf.Lap("admin check")

    # The GUI runs in-process now, so there are no GUI files or venv to set up.
    @classmethod
    def _SetupPython(cls) -> None:
        afterPythonSetup = cls.cfg.get("afterPythonSetup", "")
        if afterPythonSetup != "":
            afterPythonSetup()
        cls.perf.Lap("GUI files and venv")

    @classmethod
    def _StartGuiHost(cls) -> None:
        GuiBridge.LogFn = lambda text, verbose: Logger.Log(text, LogLevel.VERBOSE if verbose else LogLevel.DEBUG)
        # Unsolicited notifications the config menu fires back: a saved settings window applies its
        # values in place; the Locks actions go to Lock.handle and the Data menu's to DataActions.
        # Reload is deferred a tick so the GUI action that sent it returns first.
        GuiBridge.OnNotify["settings_saved"] = lambda data: SetTimer(cls.ApplySettings, -1)
        GuiBridge.OnNotify["lock_action"] = lambda data: Lock.Handle(
            GuiBridge.JsonStr(data, "action"), GuiBridge.JsonStr(data, "which"),
            GuiBridge.JsonStr(data, "account"), GuiBridge.JsonStr(data, "value"))
        GuiBridge.OnNotify["data_action"] = lambda data: SetTimer(lambda: DataActions.Handle(
            GuiBridge.JsonStr(data, "action"), GuiBridge.JsonStr(data, "path"),
            GuiBridge.JsonStr(data, "backup_first") == "1", cls.Restart), -1)
        GuiBridge.OnNotify[CHECK_NOTIFY] = lambda data: AppUpdater.CheckByHand()
        cls.perf.Lap("GuiBridge.Spawn")

    # Creates a console to log messages and moves it to the second monitor if it exists.
    # Only in dev mode with the console switched on (Dev settings).
    @classmethod
    def _PrepareConsoleAndImages(cls) -> None:
        cls._ApplyConsole()
        cls.perf.Lap("dev console")
        # ImageLoader reads the game's .img folder directly: no image cache to generate or preload.
        cls.perf.Lap("images")

    # Opens or moves the console as the Dev settings say, and closes the one it opened once they turn it off.
    @classmethod
    def _ApplyConsole(cls) -> None:
        if not DevMode.ShowConsole():
            if cls._console:
                CloseConsole()
                cls._console = 0
            return
        cls._console = SetupConsole()
        cls.PlaceConsole()

    # On a monitor the game is not on; nothing when there is no console.
    @classmethod
    @BatchIniReads()
    def PlaceConsole(cls) -> None:
        if not cls._console:
            return
        leftGap = int(IniRead(CONF_FILE, FileHelperModule.Ini.Config.Section.DEV, "console_left_gap", 8))
        columns = int(IniRead(CONF_FILE, FileHelperModule.Ini.Config.Section.DEV, "console_colums", 144))
        PlaceConsole(cls._console, leftGap, columns)

    # Runs fn now and again after every settings save, so what it reads from the settings applies at once.
    @classmethod
    def ApplyOnSave(cls, fn: Callable[[], None]) -> None:
        cls._onSave.append(fn)
        fn()

    # A saved settings window: the AHK app reloaded here; this applies the new values in place.
    @classmethod
    @BatchIniReads()
    def ApplySettings(cls) -> None:
        SettingsCache.Invalidate()
        cls._ReadLogLevel()
        cls._ApplyConsole()
        ClearHotkeys()
        for fn in cls._onSave:
            fn()
        Logger.Log("Settings saved and applied", LogLevel.INFO)

    @classmethod
    def _StartLog(cls) -> None:
        Logger.LogRotate()
        Logger.Log("=================================== Welcome to " + FileHelperModule.App.name + " v" + AppVersion.Get()
                   + " ===================================", LogLevel.INFO)
        PrintScreenReport()
        SystemReport.RegisterWithGui()
        SystemReport.PrintSystemReport()
        AssertSupportedResolution()
        cls.perf.Lap("log rotate, screen and system report")

    @classmethod
    def _UpdateSettings(cls) -> None:
        files = {"conf": CONF_FILE, "accounts": FileHelper.GetAccountFileLocation()}
        if cls.cfg.get("savFile", False):
            files["sav"] = FileHelper.GetSavFileLocation()
        IniUpdater.Update(files)
        cls.perf.Lap("IniUpdater")
        Lock.Update()
        cls.perf.Lap("Lock.Update")
        # the settings files may have just been created or updated
        cls._ReadLogLevel()

    @classmethod
    def _StartTimers(cls) -> None:
        modsId = cls.cfg.get("modsId", "")
        if modsId != "":
            ModsToggle.Configure(modsId)
        afterMods = cls.cfg.get("afterMods", "")
        if afterMods != "":
            afterMods()
        cls.ApplyOnSave(StatusOverlay.ApplySettings)
        cls.RunOnQt(StatusOverlay.Start)
        BasicAutoCore.POSTED_CLICKS = bool(cls.cfg.get("postedClicks", False))
        cls.ApplyOnSave(BasicAutoCore.Start)
        # contextAction False: a game with no contextual action at all, not even its key and on/off toggle
        if not cls.cfg.get("contextAction", True):
            Logger.Log("Contextual action disabled for this game", LogLevel.DEBUG)
        elif cls.cfg.get("unsupportedContext", False):
            cls.ApplyOnSave(BasicAutoCore.StartUnsupportedContext)
        else:
            cls.ApplyOnSave(BasicAutoCore.StartContextToggle)
        GameWatcher.Start(cls._OnGameClosed)
        SetTimer(cls.SuspendOnGameInactive, 250)
        ReloadKeyFocus.Start()
        SetTimer(cls.CheckInputHook, 1000)
        BackupRunner.Start()
        afterTimers = cls.cfg.get("afterTimers", "")
        if afterTimers != "":
            afterTimers()
        cls.perf.Lap("timers and overlay")


AppBootstrap.firstStatementMs = PerfTimer.ProcessAgeMs()
