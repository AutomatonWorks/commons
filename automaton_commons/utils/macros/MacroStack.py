"""MacroStack: the macros running right now, outermost first, with the current step and lock text.
StatusOverlay forwards its RunMacro / step / SetLock here and draws what this holds.

  RunMacro(label, fn)     runs fn as the active macro; a nested call shows up as the step.
  step(text)               current step under the macro name.
  SetLock(text)           lock text, cleared when the outermost macro ends.
  running()                true while a macro runs; Active() also while its thread starts or winds down.
  GameResizing            held while GameDisplay resizes the game; a macro started meanwhile waits for it.
  label() / StartTick()   the outermost macro's label and start tick.
  StepText() / lock_text() what step and SetLock last set.

The outermost macro runs on the macro thread: a call from any other thread (hotkeys, the GUI)
starts it there and returns at once, and is refused while another macro runs. Nested calls come
from the macro thread itself and run in place, as in the AHK version.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.i18n.Locale import Locale
from automaton_commons.screen.navigation.ScreenNav import ScreenNavError
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.diagnostics.PerfTimer import PerfTimer
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.login.LastUsed import LastUsed
from automaton_commons.utils.reporting.ReportCore import ReportCore
from yorha import ClearMacroTimers, ClearStop, IsMacroThread, MacroStopped, MarkMacroThread, Sleep, TickCount

# @host: the game's report class, assigned by the game's main before any macro runs.
GlobalReport = None


@dataclass(slots=True)
class _Entry:
    label: str
    start: int
    outerStep: str


class MacroStack:
    RESIZE_POLL_MS = 50

    GameResizing = threading.Lock()
    _macros: list[_Entry] = []
    _step = ""
    _lockText = ""
    _thread: threading.Thread | None = None
    _startLock = threading.Lock()

    @classmethod
    def RunMacro(cls, label: str, fn: Callable[[], object]):
        if IsMacroThread():
            return cls._RunOnMacroThread(label, fn)
        with cls._startLock:
            refused = cls.Active()
            if not refused:
                cls._thread = threading.Thread(target=cls._MacroThread, args=(label, fn, PerfTimer.Counter()), name="macro", daemon=True)
                cls._thread.start()
        if refused:
            Logger.Log(f"{label} not started: {cls.Label()} is still running", LogLevel.INFO)
            # The running macro may be stuck on a picker the user clicked away from, behind the game.
            if GuiBridge.WaitingOnWindow():
                GuiBridge.ActivateHostWindow()
        return None

    @classmethod
    def _MacroThread(cls, label: str, fn: Callable[[], object], queuedAt: int) -> None:
        MarkMacroThread()
        # A stop stays raised until the next macro starts, so a combat loop still running on the
        # macro-timers thread meets it at its next wait instead of carrying on after the stop.
        ClearStop()
        ClearMacroTimers()
        try:
            cls._WaitForResize(label)
            cls._RunOnMacroThread(label, fn, queuedAt)
        except MacroStopped:
            Logger.Log(f"{label} stopped", LogLevel.INFO)
            GlobalReport.RecordStopped()
        except Exception as error:
            Logger.Log(f"{label} failed: {error!r}", LogLevel.ERROR)
            Logger.LogException(error)
            ReportCore.ShowError(error, Locale.Get("macro.error.heading").replace("{macro}", label))

    # Only looks at the lock: this thread already counts as Active, so no further change starts.
    @classmethod
    def _WaitForResize(cls, label: str) -> None:
        if cls.GameResizing.locked():
            Logger.Log(f"{label} waits until the game window is resized", LogLevel.DEBUG)
        while cls.GameResizing.locked():
            Sleep(cls.RESIZE_POLL_MS)

    @classmethod
    def _RunOnMacroThread(cls, label: str, fn: Callable[[], object], queuedAt: int = 0):
        outerStep = cls._step
        outermost = len(cls._macros) == 0
        # the account it starts on: a macro that switches accounts records the new one itself
        usedSlot = None
        if outermost:
            SettingsCache.Invalidate()
            usedSlot = LastUsed.KnownSlot()
            # a macro that shows no report leaves its items behind, maybe another account's
            GlobalReport.Clear()
        else:
            cls._step = label
        cls._macros.append(_Entry(label, TickCount(), outerStep))
        try:
            if outermost:
                perf = PerfTimer(f"{label} start")
                if queuedAt:
                    perf.Note("key to macro thread", PerfTimer.ToMs(PerfTimer.Counter() - queuedAt))
                ModsToggle.Begin()
                perf.Lap("ModsToggle.begin")
                perf.Done()
            return fn()
        except ScreenNavError as navErr:
            if not outermost:
                raise
            Logger.Log(str(navErr), LogLevel.ERROR)
            GlobalReport.AddError(navErr)
            GlobalReport.EndReport()
        finally:
            entry = cls._macros.pop()
            if len(cls._macros) == 0:
                cls._step = ""
                cls._lockText = ""
                OverlayNotice.Dismiss()
                ModsToggle.End()
                if usedSlot is not None:
                    LastUsed.Stamp(usedSlot)
            else:
                cls._step = entry.outerStep
        return None

    @classmethod
    def Step(cls, text: str) -> None:
        cls._step = text

    @classmethod
    def SetLock(cls, text: str) -> None:
        cls._lockText = text

    # Waits for the macro thread to end (after a stop); False when it is still running at the timeout.
    @classmethod
    def WaitUntilStopped(cls, timeoutMs: int) -> bool:
        thread = cls._thread
        if thread is None:
            return True
        thread.join(timeoutMs / 1000)
        return not thread.is_alive()

    @classmethod
    def Running(cls) -> bool:
        return len(cls._macros) > 0

    # Running, or its thread is still starting up or winding down: no other macro may start yet.
    @classmethod
    def Active(cls) -> bool:
        return cls.Running() or ((cls._thread is not None) and cls._thread.is_alive())

    @classmethod
    def Label(cls) -> str:
        macros = cls._macros
        return macros[0].label if (len(macros) > 0) else ""

    @classmethod
    def StartTick(cls) -> int:
        return cls._macros[0].start

    @classmethod
    def StepText(cls) -> str:
        return cls._step

    @classmethod
    def LockText(cls) -> str:
        return cls._lockText
