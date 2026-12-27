import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.screen.resolution.ResolutionWatch import ResolutionWatch
from automaton_commons.screen.window import GameDisplay as Module
from automaton_commons.screen.window.GameDisplay import WS_CAPTION, WS_POPUP, GameDisplay
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay
from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap
from automaton_commons.utils.macros.MacroStack import MacroStack

ULTRAWIDE = (0, 0, 3440, 1440)
FHD = (3440, 351, 5360, 1431)
MONITORS = {1: ULTRAWIDE, 2: FHD}
SIDE = 3
TITLE = 26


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
    assert GameDisplay.State() == {"running": False, "busy": False}
    assert GameDisplay.Change({"resolution": "1920x1080"})
    assert game.outer == ULTRAWIDE
