import random
import threading
import time

import pytest

from automaton_commons.screen.capture.LibScreen import AspectRatio
from automaton_commons.screen.markers import OcrMarker as OcrMarkerModule
from automaton_commons.screen.markers.AllMarkers import AllMarkers
from automaton_commons.screen.markers.OcrMarker import OcrMarker
from automaton_commons.screen.navigation import ItemGrid as ItemGridModule
from automaton_commons.screen.navigation import ScreenKeys as ScreenKeysModule
from automaton_commons.screen.navigation.ItemGrid import ItemGrid
from automaton_commons.screen.navigation.ScreenKeys import ScreenKeys
from automaton_commons.screen.navigation.ScrollShift import ScrollShift


class Marker:
    def __init__(self, on: bool = True) -> None:
        self.on = on
        self.checks = 0

    def IsOnScreen(self) -> bool:
        self.checks += 1
        return self.on


class FakeOcr(OcrMarker):
    def __init__(self) -> None:
        super().__init__(None, "screen.test")
        self.checks = 0

    def IsOnScreen(self) -> bool:
        self.checks += 1
        return True


class Tile:
    def __init__(self, x: int, y: int) -> None:
        self.coords = [x, y]

    def GetCoords(self) -> list[int]:
        return self.coords


def Strip(rows: int, seed: int = 7) -> list[float]:
    generator = random.Random(seed)
    return [generator.uniform(0, 255) for _ in range(rows)]


@pytest.mark.parametrize("direction", [1, -1])
def test_MeasureFindsHowFarTheListMoved(direction):
    content = Strip(300)
    before = content[50:250]
    after = content[(50 + (direction * 17)):(250 + (direction * 17))]
    assert ScrollShift.Measure(before, after, direction) == direction * 17


def test_MeasureOfAStillListIsZero():
    before = Strip(200)
    assert ScrollShift.Measure(before, list(before), 1) == 0


def test_OcrMarkerReadsOffScreenWhenTheScreenCannotBeCaptured(monkeypatch):
    class Area:
        def Get(self):
            return [0, 0, 10, 10]

    def NoCapture(areaDef, scale=1.0, background=False):
        raise OSError("no capture of the active window")

    monkeypatch.setattr(OcrMarkerModule.LibOCR, "FromArea", staticmethod(NoCapture))
    assert OcrMarker(Area(), "screen.test").IsOnScreen() is False


def test_AllMarkersReadsTheOcrOnceWhileThePixelsKeepMatching():
    pixels, ocr = Marker(), FakeOcr()
    markers = AllMarkers(pixels, ocr)
    assert markers.IsOnScreen() and markers.IsOnScreen()
    assert (pixels.checks, ocr.checks) == (2, 1)


def test_AllMarkersReadsTheOcrAgainAfterThePixelsDropped():
    pixels, ocr = Marker(), FakeOcr()
    markers = AllMarkers(pixels, ocr)
    markers.IsOnScreen()
    pixels.on = False
    assert not markers.IsOnScreen()
    pixels.on = True
    assert markers.IsOnScreen()
    assert ocr.checks == 2


def test_AllMarkersWithoutACheapMarkerAlwaysReadsTheOcr():
    ocr = FakeOcr()
    markers = AllMarkers(ocr)
    markers.IsOnScreen()
    markers.IsOnScreen()
    assert ocr.checks == 2


@pytest.fixture
def mouse(host, monkeypatch):
    state = {"pos": (0, 0), "clicks": []}
    monkeypatch.setattr(ItemGridModule, "MouseGetPos", lambda: state["pos"])
    monkeypatch.setattr(ItemGridModule, "MouseClick", lambda button, x, y, count, speed=None: state["clicks"].append((x, y)))
    return state


def Grid() -> ItemGrid:
    # 4 columns x 3 rows, 100 px apart
    return ItemGrid("Test grid", Marker(), Tile(100, 100), Tile(400, 300), 4, 3, {}, ItemGrid.LEARN_WHEEL_NOTCHES)


def SteppedGrid(mouse) -> ItemGrid:
    tiles = Grid()
    tiles.Step(1, 0)
    mouse["clicks"].clear()
    return tiles


@pytest.mark.parametrize(("dx", "dy", "clicked"), [(1, 0, (300, 196)), (-1, 0, (100, 196)), (0, 1, (200, 296)),
                                                   (0, -1, (200, 96))])
def test_StepClicksTheNeighbourTile(mouse, dx, dy, clicked):
    tiles = SteppedGrid(mouse)
    mouse["pos"] = (205, 196)
    tiles.Step(dx, dy)
    assert mouse["clicks"] == [clicked]


def test_StepPastTheLastColumnWrapsToTheNextRow(mouse):
    tiles = SteppedGrid(mouse)
    mouse["pos"] = (400, 100)
    tiles.Step(1, 0)
    assert mouse["clicks"] == [(100, 200)]


@pytest.mark.parametrize(("ultrawide", "clicked"), [(True, (200, 96)), (False, (250, 96))])
def test_GridUsesTheColumnCountOfTheScreenRatio(mouse, monkeypatch, ultrawide, clicked):
    monkeypatch.setattr(ItemGridModule, "IsUltrawide", lambda: ultrawide)
    tiles = ItemGrid("Test grid", Marker(), Tile(100, 100), Tile(400, 300), {AspectRatio.U: 4, AspectRatio.W: 3}, 3,
                     {}, ItemGrid.LEARN_WHEEL_NOTCHES)
    tiles.Step(1, 0)
    mouse["clicks"].clear()
    mouse["pos"] = (100, 96)
    tiles.Step(1, 0)
    assert mouse["clicks"] == [clicked]


def test_FirstStepSelectsTheFirstTileEvenWithTheCursorOverTheGrid(mouse):
    mouse["pos"] = (250, 250)
    Grid().Step(0, 1)
    assert mouse["clicks"] == [(100, 100)]


def test_FirstStepMovesFromTheTileTheGameShowsAsSelected(mouse):
    tiles = ItemGrid("Test grid", Marker(), Tile(100, 100), Tile(400, 300), 4, 3, {}, ItemGrid.LEARN_WHEEL_NOTCHES,
                     lambda layout: (300, 196))
    mouse["pos"] = (900, 900)
    tiles.Step(0, 1)
    assert mouse["clicks"] == [(300, 296)]


def test_FirstStepSelectsTheFirstTileWhenNoTileShowsAsSelected(mouse):
    tiles = ItemGrid("Test grid", Marker(), Tile(100, 100), Tile(400, 300), 4, 3, {}, ItemGrid.LEARN_WHEEL_NOTCHES,
                     lambda layout: None)
    tiles.Step(1, 0)
    assert mouse["clicks"] == [(100, 100)]


def test_LeavingTheScreenMakesTheNextStepStartOnTheFirstTile(mouse):
    tiles = SteppedGrid(mouse)
    tiles.marker.on = False
    tiles.IsOnScreen()
    tiles.marker.on = True
    mouse["pos"] = (300, 200)
    tiles.Step(1, 0)
    assert mouse["clicks"] == [(100, 100)]


def test_StepFromOutsideTheGridSelectsTheFirstTile(mouse):
    mouse["pos"] = (900, 900)
    Grid().Step(0, 1)
    assert mouse["clicks"] == [(100, 100)]


def test_StepContinuesFromTheLastTileAfterAnotherKeyMovedTheCursorOffTheGrid(mouse):
    tiles = SteppedGrid(mouse)
    mouse["pos"] = (100, 100)
    tiles.Step(1, 0)
    mouse["pos"] = (900, 900)
    tiles.Step(1, 0)
    assert mouse["clicks"] == [(200, 100), (300, 100)]


def test_KeysFollowTheQolMovementKeys(host):
    assert sorted(Grid().Keys()) == ["a", "d", "s", "w"]


class KeySet:
    def __init__(self, name: str, keys: list[str]) -> None:
        self.name = name
        self.on = True
        self.pressed = []
        self.threads = set()
        self.block: threading.Event | None = None
        self._keys = keys

    def IsOnScreen(self) -> bool:
        return self.on

    def Keys(self) -> dict:
        return {key: (lambda key=key: self.Press(key)) for key in self._keys}

    def Press(self, key: str) -> None:
        self.threads.add(threading.current_thread().name)
        self.pressed.append(key)
        if self.block is not None:
            self.block.wait(2.0)

    def Hints(self) -> list:
        return [{"set": self.name}]


@pytest.fixture
def keys(host, monkeypatch):
    state = {"bound": {}, "hints": None, "game": True, "controller": False}

    def Hotkey(name, callback=None, options=""):
        if "Off" in options:
            del state["bound"][name]
        else:
            state["bound"][name] = callback

    monkeypatch.setattr(ScreenKeysModule, "Hotkey", Hotkey)
    monkeypatch.setattr(ScreenKeysModule, "_GameWinTitle", lambda: "ahk_exe Game.exe")
    monkeypatch.setattr(ScreenKeysModule, "WinActive", lambda title: 1 if state["game"] else 0)
    monkeypatch.setattr(ScreenKeysModule.KeyHints, "Show", classmethod(lambda cls, hints: state.update(hints=hints)))
    monkeypatch.setattr(ScreenKeysModule.KeyHints, "Hide", classmethod(lambda cls: state.update(hints=None)))
    monkeypatch.setattr(ScreenKeysModule.KeyHints, "Press", classmethod(lambda cls, key: None))
    monkeypatch.setattr(ScreenKeysModule.LastInputDevice, "IsController",
                        classmethod(lambda cls: state["controller"]))
    monkeypatch.setattr(ScreenKeys, "sets", [])
    monkeypatch.setattr(ScreenKeys, "active", {})
    return state


def test_RefreshBindsPassthroughKeysOfTheSetsOnScreen(keys):
    gridSet, other = KeySet("grid", ["w", "s"]), KeySet("other", ["q"])
    other.on = False
    ScreenKeys.Register([gridSet, other])
    ScreenKeys.Refresh()
    assert sorted(keys["bound"]) == ["~s", "~w"]
    assert keys["hints"] == [{"set": "grid"}]


def test_RefreshUnbindsKeysOfASetThatLeftTheScreen(keys):
    gridSet = KeySet("grid", ["w"])
    ScreenKeys.Register([gridSet])
    ScreenKeys.Refresh()
    gridSet.on = False
    ScreenKeys.Refresh()
    assert keys["bound"] == {}
    assert keys["hints"] is None


def test_AControllerPlayerGetsNoHintsButKeepsTheKeys(keys):
    ScreenKeys.Register([KeySet("grid", ["w"])])
    ScreenKeys.Refresh()
    keys["controller"] = True
    ScreenKeys.Refresh()
    assert keys["hints"] is None
    assert list(keys["bound"]) == ["~w"]
    keys["controller"] = False
    ScreenKeys.Refresh()
    assert keys["hints"] == [{"set": "grid"}]


def test_TheMasterSwitchTurnsOffKeysAndHintsWithoutReadingTheScreen(keys, monkeypatch):
    gridSet = KeySet("grid", ["w"])
    ScreenKeys.Register([gridSet])
    ScreenKeys.Refresh()
    monkeypatch.setattr(ScreenKeysModule.QoLKey, "IsEnabled", classmethod(lambda cls: False))
    monkeypatch.setattr(gridSet, "IsOnScreen", lambda: pytest.fail("the screen was read"))
    ScreenKeys.Refresh()
    assert (keys["bound"], keys["hints"]) == ({}, None)


def test_APressQueuedBeforeTheMasterSwitchWentOffDoesNothing(keys, monkeypatch):
    gridSet = KeySet("grid", ["w"])
    monkeypatch.setattr(ScreenKeysModule.QoLKey, "IsEnabled", classmethod(lambda cls: False))
    ScreenKeys._Press(gridSet, lambda: gridSet.Press("w"), "w")
    assert gridSet.pressed == []


def WaitUntil(condition, timeoutS: float = 2.0) -> bool:
    deadline = time.monotonic() + timeoutS
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def test_APressRunsTheActionWhileTheScreenIsOn(keys):
    gridSet = KeySet("grid", ["w"])
    ScreenKeys.Register([gridSet])
    ScreenKeys.Refresh()
    keys["bound"]["~w"]("~w")
    assert WaitUntil(lambda: gridSet.pressed == ["w"])


def test_APressRunsOffTheHotkeyThreadAndExtraPressesAreDropped(keys):
    release = threading.Event()
    gridSet = KeySet("grid", ["w"])
    gridSet.block = release
    ScreenKeys.Register([gridSet])
    ScreenKeys.Refresh()
    keys["bound"]["~w"]("~w")
    assert WaitUntil(lambda: gridSet.pressed == ["w"])
    for _ in range(4):
        keys["bound"]["~w"]("~w")
    release.set()
    assert WaitUntil(lambda: gridSet.pressed == ["w", "w"])
    time.sleep(0.1)
    assert gridSet.pressed == ["w", "w"]
    assert gridSet.threads == {"screen-key-press"}


def test_AStalePressDisablesInsteadOfClicking(keys):
    gridSet = KeySet("grid", ["w"])
    ScreenKeys.Register([gridSet])
    ScreenKeys.Refresh()
    gridSet.on = False
    keys["bound"]["~w"]("~w")
    assert WaitUntil(lambda: keys["bound"] == {})
    assert gridSet.pressed == []


def test_RefreshWithTheGameInactiveDisables(keys):
    ScreenKeys.Register([KeySet("grid", ["w"])])
    ScreenKeys.Refresh()
    keys["game"] = False
    ScreenKeys.Refresh()
    assert keys["bound"] == {}
