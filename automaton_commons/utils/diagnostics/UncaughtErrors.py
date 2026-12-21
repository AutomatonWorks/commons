"""Errors nothing caught go to the log and to the report screen (ReportCore.ShowError), never to a plain message box:
from any thread, from the Qt event loop, and from the ahk threads (hotkey dispatcher, timers), which report theirs
through `logging`. Only real errors (Exception) count: MacroStopped, SystemExit and the like are stops."""

from __future__ import annotations

import logging
import sys
import threading

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

# the loggers whose records carrying an exception are errors nothing caught
BRIDGED_LOGGERS = ("automaton_commons", "yorha")


class _LogBridge(logging.Handler):
    """Errors the ahk threads report through `logging` go to the app log; one carrying an exception also opens
    the report screen."""

    def emit(self, record: logging.LogRecord) -> None:
        Logger.Log(self.format(record), LogLevel.ERROR)
        error = record.exc_info[1] if record.exc_info else None
        if isinstance(error, Exception):
            ShowUncaught(error)


def ShowUncaught(error: Exception) -> None:
    from automaton_commons.i18n.Locale import Locale
    from automaton_commons.utils.reporting.ReportCore import ReportCore

    ReportCore.ShowError(error, Locale.Get("app.error.heading"))


def _OnThreadError(args: threading.ExceptHookArgs) -> None:
    if not isinstance(args.exc_value, Exception):
        return
    Logger.LogException(args.exc_value)
    ShowUncaught(args.exc_value)


def _OnError(excType, value, tb) -> None:
    if not isinstance(value, Exception):
        sys.__excepthook__(excType, value, tb)
        return
    Logger.LogException(value)
    ShowUncaught(value)


def Install() -> None:
    bridge = _LogBridge(logging.WARNING)
    for name in BRIDGED_LOGGERS:
        logging.getLogger(name).addHandler(bridge)
    threading.excepthook = _OnThreadError
    sys.excepthook = _OnError
