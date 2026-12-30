"""A completed queue step waits outside MacroStack, so the player can still run local macros."""

import threading

from automaton_commons.gui.overlay.QueuePause import QueuePause
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.utils.audio.Chime import Chime
from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.launch import LaunchFlow
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.storage.FileHelper import FileHelper


class QueueWait:
    def __init__(self, nextGame: str, nextAccount: str | None) -> None:
        if not LaunchFlow.LauncherSuites.InGameScreen():
            raise Refused("no_overworld_check", "This game cannot verify the overworld")
        self._lock = threading.Lock()
        self._checking = False
        self._verified = False
        self._cancelled = False
        self._current = AccountSettings.DisplayName(AccountSettings.GetActive())
        self._target = (AccountSettings.DisplayName(nextAccount) if nextAccount is not None
                        else nextGame.removesuffix("-Automaton"))
        self._Show()
        Chime.Attention()

    def _Show(self, message: str = "") -> None:
        QueuePause.Show(self._current, self._target, self._Resume, message)

    def _Resume(self) -> None:
        with self._lock:
            if self._cancelled or self._checking or self._verified:
                return
            if MacroStack.Active():
                self._Show()
                return
            self._checking = True
            message = Locale.Get("overlay.queue.checking")
            QueuePause.Show(self._current, self._target, None, message)
            MacroStack.RunMacro(message, self._Check)

    def _Check(self) -> None:
        try:
            if not self._cancelled and FileHelper.GetGamePID():
                ActivateGame()
                if not self._cancelled:
                    self._verified = LaunchFlow.LauncherSuites.BackToGame()
        except Exception as error:
            Logger.LogException(error)

    def Poll(self) -> bool:
        with self._lock:
            # Wait through the macro's cleanup, including a stop or a competing hotkey winning the start lock.
            if self._checking and (not MacroStack.Active()):
                self._checking = False
                if not self._verified:
                    self._Show(Locale.Get("overlay.queue.retry"))
            return self._verified and (not MacroStack.Active())

    def Cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            QueuePause.Dismiss()
