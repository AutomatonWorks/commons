from unittest.mock import Mock

import numpy as np

from automaton_commons.utils.login import SlidePuzzle as puzzle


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
        value = min(clock[0], 5)
        return np.full((360, 540, 3), value, dtype=np.uint8)

    def Measure(art):
        assert clock[0] >= 7
        assert np.all(art == 5)
        return puzzle.SlidePuzzleResult(30, 230, 200, 1522, 1522, 0.95, "unknown")

    monkeypatch.setattr(puzzle, "MeasureSlidePuzzle", Measure)
    result = puzzle.SolveSlidePuzzle(Grab, lambda *args: dragged.append(args), wait=Wait)

    assert result.state == "passed"
    assert len(dragged) == 1
    assert result.thumbTo == 1722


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
        return np.zeros((360, 540, 3), dtype=np.uint8)

    monkeypatch.setattr(puzzle, "MeasureSlidePuzzle", Mock(return_value=
                       puzzle.SlidePuzzleResult(30, 230, 200, 1522, 1522, 0.95, "unknown")))
    result = puzzle.SolveSlidePuzzle(Grab, lambda *args: dragged.append(args), attempts=1, wait=Mock())

    assert result.state == "failed"
    assert len(dragged) == 1
