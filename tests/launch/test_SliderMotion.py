import numpy as np
import pytest

import yorha
from automaton_commons.utils.login import SliderMotion as motion


def _Record(monkeypatch, x1, seconds, seed):
    clock = [0.0]
    moves = []
    buttons = []
    monkeypatch.setattr(motion.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(yorha, "Sleep", lambda ms: clock.__setitem__(0, clock[0] + (ms / 1000)))
    monkeypatch.setattr(yorha, "MouseMove", lambda x, y, speed: moves.append((x, y)))
    monkeypatch.setattr(yorha, "MouseClick", lambda button, downOrUp: buttons.append((downOrUp, clock[0])))
    motion.DragMouse(1500, 900, x1, 900, seconds, np.random.default_rng(seed))
    return np.array(moves), buttons


@pytest.mark.parametrize("seconds", [0.5, 1.5])
@pytest.mark.parametrize("seed", range(5))
def test_TheDragEasesInAndOutAndReleasesOnTimeOnTheTarget(monkeypatch, seconds, seed):
    moves, buttons = _Record(monkeypatch, 1900, seconds, seed)

    xs = moves[:, 0]
    tenth = len(xs) // 10
    middle = len(xs) // 2
    fastest = xs[middle + (tenth // 2)] - xs[middle - (tenth // 2)]
    assert tuple(moves[0]) == (1500, 900)
    assert tuple(moves[-1]) == (1900, 900)
    assert (xs[tenth] - xs[0]) < (fastest / 4)
    assert (xs[-1] - xs[-1 - tenth]) < (fastest / 4)
    assert [kind for kind, _ in buttons] == ["D", "U"]
    assert buttons[1][1] == pytest.approx(seconds, abs=0.01)


@pytest.mark.parametrize("seed", range(5))
def test_TheDragCurvesAndTrembles(monkeypatch, seed):
    moves, _ = _Record(monkeypatch, 1900, 1.0, seed)

    offsets = moves[:, 1] - 900
    highest = np.abs(offsets).max()
    turns = np.count_nonzero(np.diff(np.sign(np.diff(offsets)[np.diff(offsets) != 0])))
    assert 8 <= highest <= 33
    assert turns > 2


def test_NoTwoDragsAreTheSame(monkeypatch):
    first, _ = _Record(monkeypatch, 1900, 1.0, 1)
    second, _ = _Record(monkeypatch, 1900, 1.0, 2)

    assert not np.array_equal(first, second)


def test_AClickStaysOnItsSpot(monkeypatch):
    moves, _ = _Record(monkeypatch, 1500, 0.25, 1)

    assert np.all(moves == (1500, 900))
