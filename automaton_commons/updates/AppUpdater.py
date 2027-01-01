"""The automaton exe's own update: a newer release is looked up once per hand-started launch, announced with a tray
toast and a strip in the launch and macro menus (automaton_gui.screens.UpdateNotice), and installed on an
Update click: download, swap the exe (ExeSwap), restart into it.

Unattended runs never see any of it. LaunchFlow.Decide calls CheckOnLaunch only after every remote branch returned
(the manager's --remote-launch / --remote-macro, Ultra's remoteLaunch / remoteMacro keys), and CheckOnLaunch refuses a
command-line run on its own too. Nothing installs without the click, and the install is refused while a macro or a
manager run is active, both on the click and again right before the swap. Only the built exe updates itself.

Help > Check for updates (the update_check notification) looks again at any time and answers with one line the GUI
shows in a notice (update_check_result); a newer release also shows the strip and gives the notice an Update button."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.updates import ExeSwap, Published, Versions
from automaton_commons.updates.Published import Release
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.updates.AppVersion import AppVersion

IDLE = "idle"
DOWNLOADING = "downloading"
FAILED = "failed"

# GuiBridge messages: the strip's state to the GUI, its Update click back
STATUS_MESSAGE = "update_status"
INSTALL_NOTIFY = "update_install"
# About's Check for updates click, and the line it answers with
CHECK_NOTIFY = "update_check"
CHECK_RESULT_MESSAGE = "update_check_result"


def RunningExe() -> Path | None:
    return Path(sys.executable) if getattr(sys, "frozen", False) else None


def _AppBootstrap():
    from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap
    return AppBootstrap


class AppUpdater:
    _lock = threading.Lock()
    _checked = False
    _release: Release | None = None
    _state = IDLE
    _error = ""

    @classmethod
    def CheckOnLaunch(cls) -> None:
        """Starts the lookup on a worker thread; once per process."""
        exePath = RunningExe()
        if cls._checked or (exePath is None) or RemoteRuns.StartedForARun():
            return
        cls._checked = True
        ExeSwap.RemoveOld(exePath)
        GuiBridge.OnNotify[INSTALL_NOTIFY] = lambda data: cls.Install()
        threading.Thread(target=cls._CheckOnLaunch, name="update-check", daemon=True).start()

    @classmethod
    def _CheckOnLaunch(cls) -> None:
        try:
            release = cls._NewerRelease()
        except (OSError, ValueError) as error:
            Logger.Log(f"Could not check for a newer version: {error}", LogLevel.DEBUG)
            return
        if release is not None:
            cls._Found(release)
            cls._ToastTray(release.version)

    @classmethod
    def CheckByHand(cls) -> None:
        """Help > Check for updates: looks on a worker thread and answers with CHECK_RESULT_MESSAGE."""
        if RunningExe() is None:
            cls._SendCheckResult(Locale.Get("update.from_source"))
            return
        GuiBridge.OnNotify[INSTALL_NOTIFY] = lambda data: cls.Install()
        threading.Thread(target=cls._CheckByHand, name="update-check", daemon=True).start()

    @classmethod
    def _CheckByHand(cls) -> None:
        updateButton = ""
        try:
            release = cls._NewerRelease()
        except (OSError, ValueError) as error:
            text = Locale.Get("update.check_failed").replace("{error}", str(error))
        else:
            if release is None:
                text, version = Locale.Get("update.up_to_date"), AppVersion.Get()
            else:
                cls._Found(release)
                text, version = Locale.Get("update.available"), release.version
                with cls._lock:
                    downloading = (cls._state == DOWNLOADING)
                if not downloading:
                    updateButton = Locale.Get("update.button")
            text = text.replace("{app}", FileHelperModule.App.name).replace("{version}", version)
        cls._SendCheckResult(text, updateButton)

    @staticmethod
    def _SendCheckResult(text: str, updateButton: str = "") -> None:
        # the strings give the notice's OK button its label
        GuiBridge.Send(CHECK_RESULT_MESSAGE, {"text": text, "update_button": updateButton,
                                              "strings": GuiBridge.Strings()})

    @staticmethod
    def _NewerRelease() -> Release | None:
        """Blocking (network); raises OSError or ValueError when the lookup fails."""
        app = FileHelperModule.App
        release = Published.LatestRelease(app.releaseRepo, f"{app.name}.exe")
        if (release is None) or not Versions.IsNewer(release.version, AppVersion.Get()):
            return None
        return release

    @classmethod
    def _Found(cls, release: Release) -> None:
        Logger.Log(f"{FileHelperModule.App.name} {release.version} is available (running {AppVersion.Get()})",
                   LogLevel.INFO)
        with cls._lock:
            cls._release = release
        cls._Publish()

    @classmethod
    def Install(cls) -> None:
        """An Update click: starts the download unless something is running."""
        with cls._lock:
            release = cls._release
            if (release is None) or (cls._state == DOWNLOADING):
                return
        if cls._Busy():
            cls._Fail(Locale.Get("update.error.busy"))
            return
        with cls._lock:
            cls._state, cls._error = DOWNLOADING, ""
        cls._Publish()
        threading.Thread(target=cls._Install, args=(release, RunningExe()), name="update-install",
                         daemon=True).start()

    @classmethod
    def _Install(cls, release: Release, exePath: Path) -> None:
        downloaded = ExeSwap.DownloadPath(exePath)
        Logger.Log(f"Downloading {FileHelperModule.App.name} {release.version}", LogLevel.INFO)
        try:
            ExeSwap.Download(release, downloaded)
        except (OSError, ValueError) as error:
            cls._Fail(Locale.Get("update.error.download").replace("{error}", str(error)))
            return
        # a run may have started while it downloaded
        if cls._Busy():
            downloaded.unlink(missing_ok=True)
            cls._Fail(Locale.Get("update.error.busy"))
            return
        try:
            ExeSwap.Swap(exePath, downloaded)
        except OSError as error:
            downloaded.unlink(missing_ok=True)
            cls._Fail(Locale.Get("update.error.replace").replace("{error}", str(error)))
            return
        Logger.Log(f"Updated to {release.version}: restarting", LogLevel.INFO)
        _AppBootstrap().Restart()

    @staticmethod
    def _Busy() -> bool:
        return MacroStack.Active() or RemoteRuns.IsRemoteRun()

    @classmethod
    def _Fail(cls, error: str) -> None:
        Logger.Log(f"Update failed: {error}", LogLevel.WARN)
        with cls._lock:
            cls._state, cls._error = FAILED, error
        cls._Publish()

    @classmethod
    def Status(cls) -> dict | None:
        """What the strip shows: its text, the button's label and whether it is enabled, the release page."""
        with cls._lock:
            release, state, error = cls._release, cls._state, cls._error
        if release is None:
            return None
        app = FileHelperModule.App.name
        if state == DOWNLOADING:
            text = Locale.Get("update.downloading")
        elif state == FAILED:
            text = Locale.Get("update.failed").replace("{error}", error)
        else:
            text = Locale.Get("update.available")
        return {
            "text": text.replace("{app}", app).replace("{version}", release.version),
            "button": Locale.Get("update.retry" if (state == FAILED) else "update.button"),
            "enabled": state != DOWNLOADING,
            "notes": Locale.Get("update.whats_new"),
            "notes_url": release.pageUrl,
        }

    @classmethod
    def _Publish(cls) -> None:
        GuiBridge.Send(STATUS_MESSAGE, {"status": cls.Status()})

    @staticmethod
    def _ToastTray(version: str) -> None:
        tray = _AppBootstrap().tray
        if tray is None:
            return
        tray.messageRequested.emit(FileHelperModule.App.name, Locale.Get("update.tray").replace("{version}", version))
