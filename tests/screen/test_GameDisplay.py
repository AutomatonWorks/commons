import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.screen.resolution.ResolutionWatch import ResolutionWatch
from automaton_commons.screen.window import GameDisplay as Module
from automaton_commons.screen.window.GameDisplay import WS_CAPTION, WS_POPUP, GameDisplay
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay
from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap
from automaton_commons.utils.macros import MacroStack as MacroStackModule
from automaton_commons.utils.macros.MacroStack import MacroStack
from yorha import ClearStop, RequestStop

ULTRAWIDE = (0, 0, 3440, 1440)
FHD = (3440, 351, 5360, 1431)
MONITORS = {1: ULTRAWIDE, 2: FHD}
SIDE = 3
TITLE = 26
REAL_ACTIVE = MacroStack.__dict__["Active"]


class FakeGame:
    """A window that answers like Win32: its outer rect is kept, the client area follows from the frame."""

    def __init__(self) -> None:
        self.style = WS_POPUP
        self.outer = ULTRAWIDE
        self.fullscreen = False
        self.stuck = False
        self.sent = []
        self.now = 0

    def Sleep(self, ms) -> None:
        self.now += ms

    def _Frame(self) -> tuple[int, int]:
        return (SIDE, TITLE) if ((self.style & WS_CAPTION) == WS_CAPTION) else (0, 0)

    def Client(self, _hwnd) -> tuple[int, int, int, int]:
        side, title = self._Frame()
        x, y, w, h = self.outer
        return x + side, y + title, w - (2 * side), h - title - side if title else h

    def Move(self, x, y, w, h, _hwnd) -> None:
        if not (self.fullscreen or self.stuck):
            self.outer = (x, y, w, h)

    def SetStyle(self, style, _hwnd) -> None:
        if not self.fullscreen:
            self.style = style

    def Send(self, keys) -> None:
        self.sent.append(keys)
        self.fullscreen = False
        self.style = WS_CAPTION
        self.outer = (100, 100, 1286, 749)


@pytest.fixture
def game(monkeypatch):
    fake = FakeGame()
    monkeypatch.setattr(Module.Logger, "Log", classmethod(lambda cls, message, level=None: None))
    monkeypatch.setattr(Module, "GameWindow", lambda: 7)
    monkeypatch.setattr(Module, "IsGameMinimized", lambda: False)
    monkeypatch.setattr(Module, "MonitorGet", MONITORS.get)
    monkeypatch.setattr(Module, "MonitorGetCount", lambda: len(MONITORS))
    monkeypatch.setattr(Module, "WinGetClientPos", fake.Client)
    monkeypatch.setattr(Module, "WinGetPos", lambda _hwnd: fake.outer)
    monkeypatch.setattr(Module, "WinGetStyle", lambda _hwnd: fake.style)
    monkeypatch.setattr(Module, "WinSetStyle", fake.SetStyle)
    monkeypatch.setattr(Module, "WinMove", fake.Move)
    monkeypatch.setattr(Module, "WinActivate", lambda _hwnd: None)
    monkeypatch.setattr(Module, "WinWaitActive", lambda _hwnd, _seconds: True)
    monkeypatch.setattr(Module, "Send", fake.Send)
    monkeypatch.setattr(Module, "Sleep", fake.Sleep)
    monkeypatch.setattr(Module, "TickCount", lambda: fake.now)
    monkeypatch.setattr(AppBootstrap, "PlaceConsole", classmethod(lambda cls: None))
    monkeypatch.setattr(GuiBridge, "ActivateHostWindow", classmethod(lambda cls: None))
    monkeypatch.setattr(MacroStack, "Active", classmethod(lambda cls: False))
    monkeypatch.setattr(LaunchDisplay, "MonitorAt", classmethod(lambda cls, path: {"uw": 1, "fhd": 2}.get(path, 0)))
    monkeypatch.setattr(LaunchDisplay, "MonitorPath", classmethod(lambda cls, index: {1: "uw", 2: "fhd"}[index]))
    monkeypatch.setattr(LaunchDisplay, "CancelPlaceWindow", classmethod(lambda cls: None))
    return fake


def test_ASmallerSizeIsCenteredOnTheMonitor(game):
    assert GameDisplay.Change({"resolution": "1920x1080"})
    assert game.Client(7) == (760, 180, 1920, 1080)
    assert GameDisplay.State() == {"running": True, "busy": False, "monitor": "uw", "resolution": "1920x1080",
                                   "borderless": True, "fillsMonitor": False}


def test_AnotherMonitorGetsTheLargestSizeThatFits(game):
    assert GameDisplay.Change({"monitor": "fhd"})
    assert game.Client(7) == (3440, 351, 1920, 1080)
    assert GameDisplay.Change({"monitor": "uw"})
    assert game.Client(7) == ULTRAWIDE


def test_OnAnotherMonitorTheGameComesForwardAndTheMenuFollows(game, monkeypatch):
    fronted = []
    monkeypatch.setattr(Module, "WinActivate", lambda _hwnd: fronted.append(("game", game.outer)))
    monkeypatch.setattr(GuiBridge, "Send", classmethod(lambda cls, type_, data=None: fronted.append(type_)))
    monkeypatch.setattr(AppBootstrap, "PlaceConsole", classmethod(lambda cls: fronted.append(("console", game.now))))
    GameDisplay.Change({"monitor": "fhd"})
    # all of it before the wait that checks the size
    assert fronted == [("game", (3440, 351, 1920, 1080)), "game_moved", ("console", 0)]
    assert game.now >= GameDisplay.HOLD_MS


def test_TheMonitorItIsOnKeepsItsSize(game):
    GameDisplay.Change({"resolution": "1920x1080"})
    assert GameDisplay.Change({"monitor": "uw"})
    assert game.Client(7) == (760, 180, 1920, 1080)


def test_TheTitleBarKeepsThePictureAtItsSize(game):
    GameDisplay.Change({"resolution": "1920x1080"})
    assert GameDisplay.Change({"borderless": False})
    assert game.Client(7) == (760, 180, 1920, 1080)
    assert GameDisplay.State()["borderless"] is False
    assert GameDisplay.Change({"borderless": True})
    assert game.outer == (760, 180, 1920, 1080)


def test_ASizeAsHighAsTheMonitorHasNoTitleBar(game):
    GameDisplay.Change({"resolution": "1920x1080"})
    GameDisplay.Change({"borderless": False})
    assert GameDisplay.Change({"resolution": "2560x1440"})
    state = GameDisplay.State()
    assert (state["borderless"], state["fillsMonitor"]) == (True, True)
    assert game.outer == (440, 0, 2560, 1440)


def test_AFullscreenGameLeavesFullscreenFirst(game):
    game.fullscreen = True
    assert GameDisplay.Change({"resolution": "1920x1080"})
    assert game.sent == ["!{Enter}"]
    assert game.outer == (760, 180, 1920, 1080)
    assert game.now < 2500


def test_AWindowedGameNeverGetsAltEnter(game):
    GameDisplay.Change({"resolution": "2560x1080"})
    assert game.sent == []


def test_AMacroKeepsItsSize(game, monkeypatch):
    monkeypatch.setattr(MacroStack, "Active", classmethod(lambda cls: True))
    GameDisplay.Change({"resolution": "1920x1080"})
    assert game.outer == ULTRAWIDE
    assert GameDisplay.State()["busy"] is True


# The macro starts from inside the change, like a click in the menu during it.
def _StartDuringChange(game, monkeypatch, whileHeld=lambda: None):
    ran = []
    monkeypatch.setattr(MacroStack, "Active", REAL_ACTIVE)
    monkeypatch.setattr(MacroStack, "_thread", None)
    monkeypatch.setattr(MacroStack, "_RunOnMacroThread", classmethod(lambda cls, label, fn, queuedAt=0: fn()))

    def Sleep(ms) -> None:
        if MacroStack._thread is None:
            MacroStack.RunMacro("Macro", lambda: ran.append(game.outer))
            whileHeld()
            MacroStack._thread.join(0.2)
            assert ran == []
        game.Sleep(ms)

    monkeypatch.setattr(Module, "Sleep", Sleep)
    game.fullscreen = True
    assert GameDisplay.Change({"resolution": "1920x1080"})
    assert MacroStack.WaitUntilStopped(5000)
    return ran


def test_AMacroStartedDuringTheChangeWaitsForIt(game, monkeypatch):
    assert _StartDuringChange(game, monkeypatch) == [(760, 180, 1920, 1080)]
    assert not MacroStack.GameResizing.locked()


def test_AStopEndsAMacroThatWaitsForTheChange(game, monkeypatch):
    waiting = threading.Event()

    def Stop() -> None:
        # the macro thread clears an older stop first
        assert waiting.wait(5)
        RequestStop()

    monkeypatch.setattr(MacroStackModule.Logger, "Log", classmethod(
        lambda cls, message, level=None: waiting.set() if ("waits until" in message) else None))
    try:
        assert _StartDuringChange(game, monkeypatch, Stop) == []
    finally:
        ClearStop()


def test_AMinimizedGameIsNamed(game, monkeypatch):
    monkeypatch.setattr(Module, "IsGameMinimized", lambda: True)
    assert GameDisplay.State() == {"running": False, "busy": False, "minimized": True}


def test_TheOpenMenuHearsWhenTheGameIsMinimizedAndRestored(game, monkeypatch):
    timers = []
    sent = []
    monkeypatch.setattr(Module, "SetTimer", lambda fn, ms: timers.append((fn, ms)))
    monkeypatch.setattr(GuiBridge, "Send", classmethod(lambda cls, type_, data=None: sent.append(data)))
    shown = GameDisplay.StartWatch()
    GameDisplay._Watch()
    assert sent == []
    monkeypatch.setattr(Module, "IsGameMinimized", lambda: True)
    GameDisplay._Watch()
    GameDisplay._Watch()
    assert [state["minimized"] for state in sent] == [True]
    monkeypatch.setattr(Module, "IsGameMinimized", lambda: False)
    GameDisplay._Watch()
    assert sent[1:] == [shown]
    GameDisplay.StopWatch()
    assert [ms for _fn, ms in timers] == [GameDisplay.WATCH_MS, 0]


def test_TheWatchIsQuietDuringAChange(game, monkeypatch):
    sent = []
    monkeypatch.setattr(GuiBridge, "Send", classmethod(lambda cls, type_, data=None: sent.append(data)))
    monkeypatch.setattr(GameDisplay, "_sent", {})
    with MacroStack.GameResizing:
        GameDisplay._Watch()
    assert sent == []


def test_OddSizesOnTheWayAreNotReported(game, monkeypatch):
    paused = []
    monkeypatch.setattr(Module, "WinMove", lambda *_args: paused.append(ResolutionWatch.Paused))
    GameDisplay.Change({"resolution": "1920x1080"})
    assert set(paused) == {True}
    assert ResolutionWatch.Paused is False


def test_AGameThatRefusesIsReportedAfterItsState(game, monkeypatch):
    game.stuck = True
    told = []
    monkeypatch.setattr(Module.Locale, "Get", classmethod(lambda cls, key: key))
    monkeypatch.setattr(GuiBridge, "Send", classmethod(lambda cls, type_, data=None: told.append((type_, data["resolution"]))))
    monkeypatch.setattr(GuiBridge, "Alert", classmethod(lambda cls, message, title="": told.append("alert")))
    GameDisplay.OnMenuRequest({"resolution": "1920x1080"})
    assert told[0][0] == "game_window"
    assert told[1:] == ["alert"]


def test_WithoutAGameNothingIsOffered(game, monkeypatch):
    monkeypatch.setattr(Module, "GameWindow", lambda: 0)
    assert GameDisplay.State() == {"running": False, "busy": False, "minimized": False}
    assert GameDisplay.Change({"resolution": "1920x1080"})
    assert game.outer == ULTRAWIDE
