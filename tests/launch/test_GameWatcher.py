import subprocess
import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("GameWatcher waits on Windows process handles", allow_module_level=True)

from automaton_commons.screen.window import GameFocus
from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.lifecycle import GameWatcher as GameWatcherModule
from automaton_commons.utils.lifecycle.GameWatcher import GameWatcher
from automaton_commons.utils.macros.MacroStack import MacroStack

CLOSE_WAIT_S = 2


@pytest.fixture
def watcher(monkeypatch):
    game = {"pid": 0}
    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, message, level: None))
    monkeypatch.setattr(GameWatcherModule.FileHelper, "GetGamePID", classmethod(lambda cls: game["pid"]))
    monkeypatch.setattr(GameWatcher, "_closed", threading.Event())
    monkeypatch.setattr(GameWatcher, "_thread", None)
    return game


@pytest.fixture
def fakeGame():
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield process
    process.kill()
    process.wait()


def test_OnClosedRunsWhenTheGameExits(watcher, fakeGame):
    closed = threading.Event()
    GameWatcher.Start(closed.set)
    watcher["pid"] = fakeGame.pid
    assert not closed.wait(0.6)
    fakeGame.kill()
    assert closed.wait(CLOSE_WAIT_S)
    assert GameWatcher.GameClosed()


def test_NoGameYetKeepsTheAppRunning(watcher):
    closed = threading.Event()
    GameWatcher.Start(closed.set)
    assert not closed.wait(0.6)
    assert not GameWatcher.GameClosed()


def test_AMacroStopsAtItsNextInputOnceTheGameClosed(host, watcher, fakeGame, monkeypatch):
    inputsAfterClose = []
    # no real window: focusing it is not what is under test
    monkeypatch.setattr(GameFocus, "_GameWinTitle", lambda: "")
    closed = threading.Event()
    GameWatcher.Start(closed.set)
    watcher["pid"] = fakeGame.pid
    fakeGame.kill()
    assert closed.wait(CLOSE_WAIT_S)

    def Login():
        GameFocus.KeepGameInFront()
        inputsAfterClose.append("click")

    MacroStack.RunMacro("Login", Login)
    assert MacroStack.WaitUntilStopped(3000)
    assert inputsAfterClose == []
