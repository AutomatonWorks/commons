import pytest

from automaton_commons import LibCommon
from automaton_commons.screen import ScreenNav


class FakeScreen:
    """A screen that opens on the Nth key press; `Wait` reports whether it is open."""

    def __init__(self, opensOnPress: int | None) -> None:
        self.opensOnPress = opensOnPress
        self.presses = []
        self.waits = []
        self.name = "Fake.SCREEN"

    def SendKey(self, key, howLong=None) -> None:
        self.presses.append(key)

    def Wait(self, timeout, variation=0, log=True):
        self.waits.append((timeout, variation))
        return (self.opensOnPress is not None) and (len(self.presses) >= self.opensOnPress)


@pytest.fixture
def screen(monkeypatch):
    def Install(opensOnPress):
        fakeScreen = FakeScreen(opensOnPress)
        monkeypatch.setattr(LibCommon, "SendKey", fakeScreen.SendKey)
        monkeypatch.setattr(LibCommon.Logger, "Log", lambda message, level=None: None)
        monkeypatch.setattr(ScreenNav, "Sleep", lambda ms: None)
        return fakeScreen

    return Install


def test_AScreenThatOpensRightAwayTakesOnePress(screen):
    fakeScreen = screen(1)
    assert LibCommon.SendKeyUntil("F6", fakeScreen)
    assert fakeScreen.presses == ["F6"]


def test_ADroppedKeyIsPressedAgain(screen):
    fakeScreen = screen(2)
    assert LibCommon.SendKeyUntil("F6", fakeScreen, 3000, 3)
    assert fakeScreen.presses == ["F6", "F6"]


def test_AScreenThatNeverOpensGivesUpAfterTheAttempts(screen):
    fakeScreen = screen(None)
    assert not LibCommon.SendKeyUntil("F6", fakeScreen, 1500, 4, 10)
    assert fakeScreen.presses == ["F6"] * 4
    assert fakeScreen.waits == [(1500, 10)] * 4


class FakeFrom:
    name = "Fake.FROM"

    def Wait(self, timeout, variation=0, log=True):
        return True


def test_OpenByKeyPressesAgainWhenTheFirstKeyIsDropped(screen):
    fakeScreen = screen(2)
    assert ScreenNav.OpenByKey("F6", fakeScreen, FakeFrom(), 3000)
    assert fakeScreen.presses == ["F6", "F6"]


def test_OpenByKeyDoesNotPressWhenTheScreenIsAlreadyOpen(screen):
    fakeScreen = screen(0)
    assert ScreenNav.OpenByKey("F6", fakeScreen, FakeFrom())
    assert fakeScreen.presses == []


def test_OpenByKeyRaisesOnceEveryAttemptIsSpent(screen):
    fakeScreen = screen(None)
    with pytest.raises(ScreenNav.ScreenNavError):
        ScreenNav.OpenByKey("F6", fakeScreen, FakeFrom(), 3000, attempts=2)
    assert fakeScreen.presses == ["F6", "F6"]
