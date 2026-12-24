"""What ending the process used to do for a reload, without ending it: the macro and its timers stop, open windows close,
keys still held go up and a manual pause ends. The models and windows stay loaded."""

from __future__ import annotations

import threading
from collections.abc import Callable

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.remote import Uninterruptible
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.diagnostics.PerfTimer import PerfTimer
from automaton_commons.utils.macros.MacroStack import MacroStack
from yorha import ClearMacroTimers, ReleaseHeldInputs, RequestStop

# how long it waits for the macro to reach its next wait and end
STOP_TIMEOUT_MS = 3000


def Start(endManualPause: Callable[[], None]) -> None:
    """Returns at once: the caller may be a hotkey or the manager's pipe."""
    threading.Thread(target=_Stop, args=(endManualPause,), name="emergency-stop", daemon=True).start()


def _Stop(endManualPause: Callable[[], None]) -> None:
    started = PerfTimer.Counter()
    Logger.Log("Reload: stopping every macro", LogLevel.INFO)
    RequestStop()
    # a macro the manager holds before its next fight waits outside every stop point
    Uninterruptible.Release()
    ClearMacroTimers()
    GuiBridge.Send("close_windows")
    stopped = MacroStack.WaitUntilStopped(STOP_TIMEOUT_MS)
    released = ReleaseHeldInputs()
    endManualPause()
    StatusOverlay.FlashReloaded()
    elapsed = PerfTimer.ToMs(PerfTimer.Counter() - started)
    if stopped:
        Logger.Log(f"Reload: stopped in {elapsed} ms, {released} held keys released", LogLevel.INFO)
    else:
        Logger.Log(f"Reload: {MacroStack.Label()} still running after {STOP_TIMEOUT_MS} ms, {released} held keys released",
                   LogLevel.WARN)
