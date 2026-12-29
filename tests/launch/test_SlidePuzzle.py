from unittest.mock import Mock

import numpy as np
import pytest

from automaton_commons.utils.login import SlidePuzzle as puzzle

RNG = np.random.default_rng(1)
PATTERN = RNG.integers(0, 200, (360, 540, 3), dtype=np.uint8)
SOLVABLE = PATTERN.copy()
SOLVABLE[100:200, 300:400] = SOLVABLE[100:200, 20:120]
FLAT = np.full((360, 540, 3), 85, dtype=np.uint8)


class FakePopup:
    """Shows one picture per refresh; a drag passes it."""

    def __init__(self, *pictures):
        self.pictures = list(pictures)
        self.polls = self.refreshes = 0
        self.dragged = False
        self.kept = []
        self.steps = []

    def Grab(self, *area):
        if area == puzzle.DEFAULT_GEOMETRY.accentStrip:
            return np.full((3, 40, 3), puzzle.ACCENT_GREEN if self.dragged else puzzle.ACCENT_BLUE, dtype=np.uint8)
        picture = self.pictures[self.refreshes]
        return picture(self.polls) if callable(picture) else picture

    def Drag(self, x0, y0, x1, y1, seconds):
        if (x0, y0) == puzzle.DEFAULT_GEOMETRY.refreshIcon:
            self.refreshes += 1
        else:
            self.dragged = True

    def Wait(self, seconds):
        self.polls += 1

    def Solve(self):
        return puzzle.SolveSlidePuzzle(self.Grab, self.Drag, wait=self.Wait,
                                       keepWeakMatch=lambda art, score: self.kept.append(score),
                                       note=self.steps.append)


def test_AWeakMatchGetsAFreshPuzzle():
    popup = FakePopup(PATTERN, SOLVABLE)

    assert popup.Solve().state == "passed"
    assert popup.refreshes == 1
    assert len(popup.kept) == 1
    assert [step.split(",")[0] for step in popup.steps] == [
        "attempt 1", "measured", "attempt 2", "measured", "dragged", "verdict: passed"]


@pytest.mark.parametrize("picture", [PATTERN, FLAT])
def test_WeakMatchesEndAfterThreeAttemptsWithoutADrag(picture):
    popup = FakePopup(picture, picture, picture)

    assert popup.Solve().state == "unknown"
    assert not popup.dragged
    assert popup.refreshes == 2
    assert len(popup.kept) == 3


@pytest.mark.parametrize(("distance", "errors"), [
    (200, {*range(-5, -1), *range(2, 6)}), (396, {*range(-5, -1)})])
def test_TheDragEndsNearTheGapButNeverOnIt(distance, errors):
    start = puzzle.DEFAULT_GEOMETRY.thumbTravel[0]
    rng = np.random.default_rng(1)

    spots = {puzzle._LandingSpot(distance, puzzle.DEFAULT_GEOMETRY, rng) - (start + distance) for _ in range(300)}

    assert spots == errors


# strip top, thumb centre and picture corner measured on captures; 2560x1080 is the 3440x1440 popup x0.75
@pytest.mark.parametrize(("screen", "stripTop", "thumb", "picture"), [
    ((3440, 1440), 374, (1522, 900), (1450, 482)),
    ((2560, 1080), 281, (1132, 675), (1078, 362)),
    ((2560, 1440), 463, (1132, 855), (1078, 542)),
    ((1920, 1200), 407, (849, 701), (808, 466)),
])
def test_TheGeometryFollowsThePopupOnEveryScreenShape(screen, stripTop, thumb, picture):
    geometry = puzzle.DEFAULT_GEOMETRY.ForScreen(*screen)

    stripY, stripHeight = geometry.accentStrip[1], geometry.accentStrip[3]
    assert stripTop <= stripY
    assert (stripY + stripHeight) <= (stripTop + 6)
    assert (geometry.thumbTravel[0], geometry.trackY) == pytest.approx(thumb, abs=2)
    assert geometry.puzzleRect[:2] == pytest.approx(picture, abs=2)


def test_APictureStillLoadingIsWaitedFor():
    popup = FakePopup(lambda polls: FLAT if polls < 20 else SOLVABLE)

    assert popup.Solve().state == "passed"
    assert popup.refreshes == 0
    assert not popup.kept


def test_TheWeakPictureIsSavedInTheLogArchive(monkeypatch, tmp_path):
    from PySide6.QtGui import QImage

    from automaton_commons.utils.diagnostics.Logger import Logger
    from automaton_commons.utils.storage.FileHelper import FileHelper

    monkeypatch.setattr(FileHelper, "GetLogZipLocation", classmethod(lambda cls, nr: str(tmp_path / "Game_log-1.zip")))
    monkeypatch.setattr(Logger, "Log", lambda *_: None)
    art = np.zeros((2, 3, 3), dtype=np.uint8)
    art[1, 2] = (10, 20, 30)

    puzzle._KeepWeakMatch(art, 0.838)

    saved, = tmp_path.glob("slide_puzzle_*_0.838.png")
    assert QImage(str(saved)).pixelColor(2, 1).getRgb()[:3] == (10, 20, 30)


def test_WaitsForPopupAndStableArtwork(monkeypatch):
    geometry = puzzle.DEFAULT_GEOMETRY
    clock = [0]
    dragged = []

    def Wait(seconds):
        clock[0] += 1

    def Grab(*area):
        if area == geometry.accentStrip:
            color = puzzle.ACCENT_GREEN if dragged else puzzle.ACCENT_BLUE
            if clock[0] < 3:
                color = (0, 0, 0)
            return np.full((3, 40, 3), color, dtype=np.uint8)
        return PATTERN + np.uint8(min(clock[0], 5))

    def Measure(art):
        assert clock[0] >= 7
        assert np.array_equal(art, PATTERN + 5)
        return puzzle.SlidePuzzleResult(30, 230, 200, 1522, 1522, 0.95, "unknown")

    monkeypatch.setattr(puzzle, "MeasureSlidePuzzle", Measure)
    result = puzzle.SolveSlidePuzzle(Grab, lambda *args: dragged.append(args), wait=Wait)

    assert result.state == "passed"
    assert len(dragged) == 1
    assert 2 <= abs(result.thumbTo - 1722) <= 5


def test_EveryDragTakesARandomTimeWithinItsRange():
    seconds = []
    rng = np.random.default_rng(1)
    for _ in range(200):
        puzzle._HumanDrag(lambda *args: seconds.append(args[4]), 900, 1522, 1722, rng)

    assert min(seconds) >= 0.5
    assert max(seconds) <= 1.5
    assert (max(seconds) - min(seconds)) > 0.8


def test_FindsTheGapThatRepeatsThePiece():
    art = np.random.default_rng(1).integers(0, 255, (360, 540, 3), dtype=np.uint8)
    art[100:200, 300:400] = art[100:200, 20:120]

    result = puzzle.MeasureSlidePuzzle(art)

    assert result.deltaImage == 280
    assert result.score > 0.99


def test_AFlatPictureMatchesNothing():
    assert puzzle.MeasureSlidePuzzle(np.full((360, 540, 3), 85, dtype=np.uint8)).score == 0.0


def test_UnrecognizedPopupDoesNotDrag():
    grab = Mock(return_value=np.zeros((3, 40, 3), dtype=np.uint8))
    drag = Mock()
    wait = Mock()

    result = puzzle.SolveSlidePuzzle(grab, drag, wait=wait)

    assert result.state == "unknown"
    drag.assert_not_called()
    assert wait.call_count == puzzle.READY_POLLS


def test_FailedVerificationDoesNotReportSuccess(monkeypatch):
    dragged = []

    def Grab(*area):
        if area == puzzle.DEFAULT_GEOMETRY.accentStrip:
            color = puzzle.ACCENT_RED if dragged else puzzle.ACCENT_BLUE
            return np.full((3, 40, 3), color, dtype=np.uint8)
        return PATTERN

    monkeypatch.setattr(puzzle, "MeasureSlidePuzzle", Mock(return_value=
                       puzzle.SlidePuzzleResult(30, 230, 200, 1522, 1522, 0.95, "unknown")))
    result = puzzle.SolveSlidePuzzle(Grab, lambda *args: dragged.append(args), attempts=1, wait=Mock())

    assert result.state == "failed"
    assert len(dragged) == 1
