from unittest.mock import Mock

import numpy as np
import pytest

import yorha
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


def test_EveryDragTakesARandomTimeWithinItsRange():
    seconds = []
    rng = np.random.default_rng(1)
    for _ in range(200):
        puzzle._HumanDrag(lambda *args: seconds.append(args[4]), 900, 1522, 1722, rng)

    assert min(seconds) >= 0.5
    assert max(seconds) <= 1.5
    assert (max(seconds) - min(seconds)) > 0.8


@pytest.mark.parametrize("seconds", [0.5, 1.5])
def test_TheDragEasesInAndOutAndReleasesOnTime(monkeypatch, seconds):
    clock = [0.0]
    moves = []
    buttons = []
    monkeypatch.setattr(puzzle.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(yorha, "Sleep", lambda ms: clock.__setitem__(0, clock[0] + (ms / 1000)))
    monkeypatch.setattr(yorha, "MouseMove", lambda x, y, speed: moves.append(x))
    monkeypatch.setattr(yorha, "MouseClick", lambda button, downOrUp: buttons.append((downOrUp, clock[0])))

    puzzle._DragMouse(1500, 900, 1900, 900, seconds)

    steps = np.diff(moves)
    middle = len(steps) // 2
    assert (moves[0], moves[-1]) == (1500, 1900)
    assert np.all(steps >= 0)
    assert steps[middle] > (3 * max(steps[2], steps[-3]))
    assert [kind for kind, _ in buttons] == ["D", "U"]
    assert buttons[1][1] == pytest.approx(seconds, abs=0.01)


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
