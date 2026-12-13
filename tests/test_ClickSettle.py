import pytest

from automaton_commons import LibCommon


class FakeInput:
    """A virtual clock plus a cursor; `arrivesAfterMs` is when a glide started by MouseMove lands."""

    def __init__(self, cursor=(0, 0), arrivesAfterMs: int | None = 0, recenters: int = 0) -> None:
        self.now = 0
        self.cursor = cursor
        self.arrivesAfterMs = arrivesAfterMs
        self.recenters = recenters
        self.pendingTarget = None
        self.moveStartedAt = 0
        self.events = []

    def Sleep(self, ms) -> None:
        self.now += ms

    def TickCount(self) -> int:
        return self.now

    def MouseMove(self, x, y, speed=None) -> None:
        self.events.append(("move", x, y, speed))
        if speed == 0:
            if self.recenters > 0:
                self.recenters -= 1
                return
            self.cursor = (x, y)
            return
        self.pendingTarget = (x, y)
        self.moveStartedAt = self.now

    def MouseGetPos(self):
        arrived = (self.arrivesAfterMs is not None) and ((self.now - self.moveStartedAt) >= self.arrivesAfterMs)
        if self.pendingTarget and arrived:
            self.cursor = self.pendingTarget
            self.pendingTarget = None
        return self.cursor

    def MouseClick(self, *args) -> None:
        self.events.append(("click", self.cursor, self.now, args))


@pytest.fixture
def fake(monkeypatch):
    def Install(**kwargs) -> FakeInput:
        fakeInput = FakeInput(**kwargs)
        monkeypatch.setattr(LibCommon, "Sleep", fakeInput.Sleep)
        monkeypatch.setattr(LibCommon, "TickCount", fakeInput.TickCount)
        monkeypatch.setattr(LibCommon, "MouseMove", fakeInput.MouseMove)
        monkeypatch.setattr(LibCommon, "MouseGetPos", fakeInput.MouseGetPos)
        monkeypatch.setattr(LibCommon, "MouseClick", fakeInput.MouseClick)
        monkeypatch.setattr(LibCommon, "KeepGameInFront", lambda: None)
        monkeypatch.setattr(LibCommon.Logger, "Log", lambda message, level=None: fakeInput.events.append(("log", message)))
        return fakeInput

    return Install


def Clicks(fakeInput: FakeInput) -> list:
    return [event for event in fakeInput.events if event[0] == "click"]


def test_ClickPressesInPlaceOnlyOnceTheCursorIsOnTarget(fake):
    fakeInput = fake(cursor=(5, 5), arrivesAfterMs=60)
    LibCommon.Click([300, 400])
    (click,) = Clicks(fakeInput)
    assert click[1] == (300, 400)
    assert click[3] == ("left",)


def test_ClickWaitsAFrameOrTwoAfterTheCursorLands(fake):
    fakeInput = fake(cursor=(5, 5), arrivesAfterMs=0)
    LibCommon.Click([300, 400])
    (click,) = Clicks(fakeInput)
    assert click[2] >= LibCommon.CLICK_SETTLE_MS


def test_ClickReissuesAnInstantMoveWhenTheGameRecentersTheCursor(fake):
    fakeInput = fake(cursor=(960, 540), arrivesAfterMs=None, recenters=2)
    LibCommon.Click([300, 400])
    instantMoves = [event for event in fakeInput.events if (event[0] == "move") and (event[3] == 0)]
    assert len(instantMoves) == 3
    (click,) = Clicks(fakeInput)
    assert click[1] == (300, 400)


def test_ClickStillPressesAfterTheTimeoutWhenTheCursorNeverArrives(fake):
    fakeInput = fake(cursor=(960, 540), arrivesAfterMs=None, recenters=10**6)
    LibCommon.Click([300, 400])
    (click,) = Clicks(fakeInput)
    assert click[1] == (960, 540)
    assert click[2] >= LibCommon.CLICK_ARRIVE_TIMEOUT_MS
    assert any(event[0] == "log" for event in fakeInput.events)


def test_ClickKeepsTheGlideSpeedForTheFirstMove(fake):
    fakeInput = fake(arrivesAfterMs=0)
    LibCommon.Click([10, 20], speed=7)
    assert fakeInput.events[0] == ("move", 10, 20, 7)
