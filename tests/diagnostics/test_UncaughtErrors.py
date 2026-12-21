import logging
import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.diagnostics import UncaughtErrors
from automaton_commons.utils.diagnostics.Logger import Logger
from yorha import MacroStopped


@pytest.fixture
def shown(monkeypatch):
    errors = []
    monkeypatch.setattr(UncaughtErrors, "ShowUncaught", lambda error: errors.append(error))
    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, *args: None))
    monkeypatch.setattr(Logger, "LogException", classmethod(lambda cls, *args: None))
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    for name in UncaughtErrors.BRIDGED_LOGGERS:
        monkeypatch.setattr(logging.getLogger(name), "handlers", [])
    UncaughtErrors.Install()
    return errors


def _RunInThread(fn) -> None:
    thread = threading.Thread(target=fn)
    thread.start()
    thread.join()


def test_AnErrorInAnyThreadIsShown(shown):
    def Fail():
        raise LookupError("menu thread broke")

    _RunInThread(Fail)
    assert [str(error) for error in shown] == ["menu thread broke"]


def test_AStopIsNotAnError(shown):
    def Stop():
        raise MacroStopped

    _RunInThread(Stop)
    assert shown == []


def test_AHotkeyCallbackErrorLoggedByTheAhkThreadsIsShown(shown):
    try:
        raise ValueError("hotkey callback broke")
    except ValueError:
        logging.getLogger("yorha.keyboard.Hotkeys").exception("Hotkey %s callback raised", "F7")
    assert [str(error) for error in shown] == ["hotkey callback broke"]


def test_AWarningWithoutAnExceptionOnlyGoesToTheLog(shown):
    logging.getLogger("automaton_commons.something").warning("just a warning")
    assert shown == []
