import threading

import pytest

from automaton_commons.screen.window import GameFocus
from automaton_commons.screen.window import GameWake as module
from automaton_commons.screen.window.GameWake import GameWake
from yorha import MarkMacroThread, TargetError

GAME = 1234
OTHER = 99


class FakeDesktop:
    def __init__(self) -> None:
        self.now = 1000.0
        self.game = GAME
        self.front = GAME
        self.activated: list = []
        self.hasTaskbar = True

    def Activate(self, target) -> None:
        if (target == module.TASKBAR) and (not self.hasTaskbar):
            raise TargetError("no taskbar")
        self.activated.append(target)
        self.front = target

    def Away(self, seconds: float) -> None:
        self.front = OTHER
        GameWake.Check()
        self.now += seconds
        GameWake.Check()
        self.front = self.game


@pytest.fixture
def desktop(monkeypatch):
    fake = FakeDesktop()
    monkeypatch.setattr(module, "_GameWinTitle", lambda: "ahk_pid 1")
    monkeypatch.setattr(module, "WinExist", lambda _title: fake.game)
    monkeypatch.setattr(module, "WinActive", lambda window: window if (fake.front == window) else 0)
    monkeypatch.setattr(module, "WinActivate", fake.Activate)
    monkeypatch.setattr(module, "SetTimerOnOwnThread", lambda *_args: None)
    monkeypatch.setattr(module.time, "monotonic", lambda: fake.now)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    for name, value in (("_started", False), ("_window", 0), ("_lastInFront", None)):
        monkeypatch.setattr(GameWake, name, value)
    return fake


def test_AGameLongInTheBackgroundIsLeftOnceAndBroughtBack(desktop):
    GameWake.Start()
    GameWake.Check()
    desktop.Away(module.LONG_AWAY_S)
    GameWake.Check()
    GameWake.Check()
    assert desktop.activated == [module.TASKBAR, GAME]


def test_AShortBreakChangesNothing(desktop):
    GameWake.Start()
    GameWake.Check()
    desktop.Away(module.LONG_AWAY_S - 1)
    GameWake.Check()
    assert desktop.activated == []


def test_AGameFoundInTheBackgroundCountsAsLongAway(desktop):
    GameWake.Start()
    desktop.Away(1)
    GameWake.Check()
    assert desktop.activated == [module.TASKBAR, GAME]


def test_AGameThatStaysInFrontOrJustOpenedIsLeftAlone(desktop):
    GameWake.Start()
    GameWake.Check()
    for _ in range(3):
        desktop.now += 0.1
        GameWake.Check()
    desktop.game = desktop.front = 5678
    GameWake.Check()
    assert desktop.activated == []


def test_NothingIsActivatedWhileTheUserIsInAnotherWindow(desktop):
    GameWake.Start()
    GameWake.Check()
    desktop.Away(500)
    desktop.front = OTHER
    GameWake.Check()
    assert desktop.activated == []


def test_TheGameStaysInFrontWithoutATaskbar(desktop):
    desktop.hasTaskbar = False
    GameWake.Start()
    GameWake.Check()
    desktop.Away(module.LONG_AWAY_S)
    GameWake.Check()
    assert desktop.front == GAME


def test_AGameThatDoesNotStartItIsNeverTouched(desktop):
    GameWake.Check()
    desktop.Away(500)
    GameWake.Check()
    assert desktop.activated == []


def test_AMacroWakesTheGameBeforeItsInput(desktop, monkeypatch):
    monkeypatch.setattr(GameFocus, "_GameWinTitle", lambda: "ahk_pid 1")
    monkeypatch.setattr(GameFocus, "WinActive", lambda _title: desktop.front == GAME)
    monkeypatch.setattr(GameFocus, "WinActivate", lambda _title: desktop.Activate(GAME))
    monkeypatch.setattr(GameFocus, "WinWaitActive", lambda *_args: GAME)
    monkeypatch.setattr(GameFocus, "TimeIdlePhysical", lambda: GameFocus.USER_IDLE_MS)
    GameWake.Start()
    GameWake.Check()
    desktop.Away(module.LONG_AWAY_S)
    desktop.front = OTHER

    def Run() -> None:
        MarkMacroThread()
        GameFocus.KeepGameInFront()

    thread = threading.Thread(target=Run)
    thread.start()
    thread.join()
    assert desktop.activated == [GAME, module.TASKBAR, GAME]


def test_ADeafGameIsWokenOnDemandHoweverShortItsAbsence(host, desktop):
    GameWake.Start()
    GameWake.Check()
    assert GameWake.Wake()
    assert desktop.activated == [module.TASKBAR, GAME]


def test_WakingNeverPullsTheGameOverTheUsersWindow(desktop):
    GameWake.Start()
    desktop.front = OTHER
    assert not GameWake.Wake()
    assert desktop.activated == []


def test_AGameThatDoesNotStartItIsNotWokenOnDemand(desktop):
    assert not GameWake.Wake()
    assert desktop.activated == []
