"""TrayMenu: the tray icon and its right click menu (AHK's A_TrayMenu, built by gui/TrayMenu.ahk2)."""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.diagnostics.PerfTimer import PerfTimer
from automaton_commons.utils.screen.ImageLoader import ImageLoader
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import IsPaused, SetPaused, Suspend, Suspended

TOAST_MS = 10_000

# AppBootstrap imports this module to install the tray
def _AppBootstrap():
    from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap
    return AppBootstrap


class TrayIcon(QObject):
    """The tray icon (it lived in AHK's A_TrayMenu): a double click opens the macro menu and the right
    click menu lists the same Configuration / Locks / Theme / Help menus the macro window has, built
    fresh on every opening by automaton_gui's TrayMenuHost, then the standard app items."""

    iconRequested = Signal(str)
    # title, text: a toast from the tray icon, from any thread
    messageRequested = Signal(str, str)

    def __init__(self, openMacros: Callable[[], None], configFn: Callable[[], dict]) -> None:
        super().__init__()
        self._openMacrosCallback = openMacros
        self._configFn = configFn
        self._host = None
        self._retiredHosts: list = []
        self._icon = QSystemTrayIcon(QIcon(ImageLoader.Get("game.ico")))
        self._icon.setToolTip(FileHelperModule.App.name)
        self._menu = QMenu()
        self._menu.aboutToShow.connect(self._OnMenuOpening)
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._OnActivated)
        self.iconRequested.connect(lambda path: self._icon.setIcon(QIcon(path)))
        self.messageRequested.connect(lambda title, text: self._icon.showMessage(title, text, self._icon.icon(), TOAST_MS))
        self._Rebuild([])
        self._icon.show()

    def _OnActivated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._OpenMacros()

    def _OnMenuOpening(self) -> None:
        perf = PerfTimer("tray menu")
        actions = self._FetchItems()
        perf.Lap("fetch")
        self._Rebuild(actions)
        perf.Lap("rebuild")
        perf.Done()

    def _FetchItems(self) -> list:
        from automaton_gui.runtime.Payloads import ConfigFromPayload
        from automaton_gui.screens.TrayMenu import TrayMenuHost

        perf = PerfTimer("tray menu fetch")
        try:
            config = ConfigFromPayload({"config": self._configFn()}, GuiBridge.OnGuiMessage)
        except Exception as e:
            Logger.Log("Could not build the tray menu: " + repr(e), LogLevel.ERROR)
            return []
        perf.Lap("ConfigBlock")
        self._RetireHost()
        self._host = TrayMenuHost(config)
        perf.Lap("build host")
        perf.Done()
        return self._host.menuBar().actions()

    # A previous host that still has an editor open stays alive, the editor is its child.
    def _RetireHost(self) -> None:
        if self._host is not None:
            self._retiredHosts.append(self._host)
        stillOpen = []
        for retired in self._retiredHosts:
            if retired.HasOpenEditors():
                stillOpen.append(retired)
            else:
                retired.deleteLater()
        self._retiredHosts = stillOpen

    def _Rebuild(self, actions: list) -> None:
        menu = self._menu
        menu.clear()
        if self._GameExists():
            macroMenu = menu.addAction(Locale.Get("gui.tray.macro_menu"), lambda: self._OpenMacros())
            menu.setDefaultAction(macroMenu)
        for action in actions:
            _DisableEmptyMenus(action)
            menu.addAction(action)
        menu.addSeparator()
        menu.addAction(Locale.Get("gui.tray.reload"), lambda: _OffQt(_AppBootstrap().Reload))
        menu.addSeparator()
        suspendAction = menu.addAction(Locale.Get("gui.tray.suspend_hotkeys"), lambda: Suspend(None))
        suspendAction.setCheckable(True)
        suspendAction.setChecked(Suspended())
        pauseAction = menu.addAction(Locale.Get("gui.tray.pause"), lambda: SetPaused(not IsPaused()))
        pauseAction.setCheckable(True)
        pauseAction.setChecked(IsPaused())
        # a bot that owns the input locked the hotkeys: only its stop key and the status bar controls undo that
        hotkeysLocked = bool(_AppBootstrap().lockedKeys)
        suspendAction.setEnabled(not hotkeysLocked)
        pauseAction.setEnabled(not hotkeysLocked)
        menu.addAction(Locale.Get("gui.tray.exit"), lambda: _AppBootstrap().ExitApp())

    @staticmethod
    def _GameExists() -> bool:
        return FileHelper.GetGamePID() != 0

    def _OpenMacros(self) -> None:
        if self._GameExists():
            # the macro menu blocks until the user picks, so it gets its own thread
            _OffQt(self._openMacrosCallback)


def _DisableEmptyMenus(action) -> None:
    submenu = action.menu()
    if submenu is None:
        return
    children = submenu.actions()
    if len(children) == 0:
        action.setEnabled(False)
    for child in children:
        _DisableEmptyMenus(child)


def _OffQt(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, name="tray-action", daemon=True).start()
