import pytest

from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.macros.DryRun import DryRun, DryRunEnd


class FakeButton:
    def __init__(self, color: str, onScreen: bool) -> None:
        self.name = "Fake.BUTTON"
        self.color = color
        self.onScreen = onScreen

    def Get(self):
        return self

    def GetCoords(self):
        return [10, 20]

    def Wait(self, timeout=50, variation=0, log=True):
        return self.onScreen


@pytest.fixture(autouse=True)
def dryRunOff(monkeypatch):
    # the log file needs a registered game
    monkeypatch.setattr(Logger, "Log", lambda *args, **kwargs: None)
    yield
    DryRun.active = False
    DryRun.onSkip = None
    DryRun.Clear()


def test_OffLetsTheActionHappen():
    assert not DryRun.Skip("claim all", FakeButton("0xFFFFFF", False))
    assert DryRun.Clear() == []


def test_OnSkipsAndRecordsWhereItWouldHaveClicked():
    DryRun.active = True
    assert DryRun.Skip("claim all", FakeButton("0xFFFFFF", True))
    assert DryRun.Clear() == [{"what": "claim all", "button": "Fake.BUTTON", "coords": [10, 20], "seen": True}]


def test_OnRaisesWhenTheButtonIsNotOnScreen():
    DryRun.active = True
    with pytest.raises(RuntimeError, match="Fake.BUTTON is not on screen"):
        DryRun.Skip("claim all", FakeButton("0xFFFFFF", False))


def test_ADefWithoutColourCannotBeCheckedSoOnlyItsSpotIsRecorded():
    DryRun.active = True
    assert DryRun.Skip("deploy", FakeButton("", False))
    assert DryRun.Clear()[0]["seen"] is None


def test_CoordinatesAndNoButtonAreRecordedAsTheyCome():
    DryRun.active = True
    seen = []
    DryRun.onSkip = seen.append
    DryRun.Skip("click the reset", [300, 400])
    DryRun.Skip("lock Dailies")
    assert [record["coords"] for record in seen] == [[300, 400], None]


def test_EndGetsPastAMacrosCatchAll():
    DryRun.active = True

    def Macro():
        try:
            DryRun.End("deploy the team")
        except Exception:
            pytest.fail("a catch-all swallowed the dry run's end")

    with pytest.raises(DryRunEnd, match="deploy the team"):
        Macro()


def test_EndDoesNothingWhenOff():
    DryRun.End("deploy the team")
    assert DryRun.Clear() == []
