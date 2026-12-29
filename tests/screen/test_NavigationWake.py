"""Going back and opening menus in a game that ignores its keys until it is woken up."""

import pytest

from automaton_commons import LibCommon
from automaton_commons.screen.navigation import ScreenNav
from yorha import Navigation


class FakeGame:
    """The world shows once a key reaches it. `slowPresses` is how many keys it needs."""

    def __init__(self, isDeaf: bool, keysNeeded: int = 1) -> None:
        self.isDeaf = isDeaf
        self.keysNeeded = keysNeeded
        self.heard = 0
        self.wakes = 0

    def SendKey(self, *_args) -> None:
        self.heard += not self.isDeaf

    def Wake(self) -> bool:
        self.wakes += 1
        self.isDeaf = False
        return True

    def IsInScreen(self, pixels, *_args) -> bool:
        return (pixels == "world") == (self.heard >= self.keysNeeded)


@pytest.fixture
def play(monkeypatch):
    def Play(**kwargs) -> FakeGame:
        game = FakeGame(**kwargs)
        monkeypatch.setattr(LibCommon, "SendKey", game.SendKey)
        monkeypatch.setattr(ScreenNav.GameWake, "Wake", game.Wake)
        monkeypatch.setattr(Navigation, "IsInScreen", game.IsInScreen)
        monkeypatch.setattr(Navigation, "Sleep", lambda _ms: None)
        return game

    return Play


def test_ADeafGameIsWokenAndTheWayBackGoesOn(play):
    game = play(isDeaf=True)
    assert ScreenNav.BackToScreen("world")
    assert game.wakes == 1


def test_AFewScreensOnTheWayBackAreNotADeafGame(play):
    game = play(isDeaf=False, keysNeeded=ScreenNav.ESC_PRESSES_BEFORE_WAKE)
    assert ScreenNav.BackToScreen("world")
    assert game.wakes == 0


def test_ALongLoadingScreenIsLeftOnlyOnce(play):
    game = play(isDeaf=False, keysNeeded=3 * ScreenNav.ESC_PRESSES_BEFORE_WAKE)
    assert ScreenNav.BackToScreen("world")
    assert game.wakes == 1


def test_AWakeThatCouldNotHappenIsTriedAgain(play, monkeypatch):
    game = play(isDeaf=True)
    outcomes = iter([False, True])

    def WakeOnTheSecondTry() -> bool:
        return next(outcomes) and game.Wake()

    monkeypatch.setattr(ScreenNav.GameWake, "Wake", WakeOnTheSecondTry)
    assert ScreenNav.BackToScreen("world")
    assert game.wakes == 1


def test_AScreenThatShowsUpDuringTheWakeGetsNoMoreKeys(play, monkeypatch):
    game = play(isDeaf=False, keysNeeded=ScreenNav.ESC_PRESSES_BEFORE_WAKE + 1)

    def WakeWhileTheScreenLoads() -> bool:
        game.keysNeeded = game.heard
        return True

    monkeypatch.setattr(ScreenNav.GameWake, "Wake", WakeWhileTheScreenLoads)
    assert ScreenNav.BackToScreen("world")
    assert game.heard == ScreenNav.ESC_PRESSES_BEFORE_WAKE


def test_AMenuKeyThatDidNothingWakesTheGameBeforeTheNextTry(play):
    game = play(isDeaf=True)
    assert ScreenNav.OpenByKey("m", "world", "menu")
    assert game.wakes == 1
