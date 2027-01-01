"""A missed press of the mods key is retried even when another macro starts right after it."""

import sys
import threading
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons import LibCommon
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from yorha import ClearMacroTimers, MarkMacroThread, SetTimer

SETTLE_MS = 100
WAIT_SECONDS = 5


@pytest.fixture
def game(monkeypatch):
    state = SimpleNamespace(mods=1, presses=0, missed=1, settled=threading.Event())

    def Press():
        state.presses += 1
        if state.presses > state.missed:
            state.mods = 1 - state.mods
            state.settled.set()

    monkeypatch.setattr(ModsToggle, "SETTLE_MS", SETTLE_MS)
    monkeypatch.setattr(ModsToggle, "_modsOff", False)
    monkeypatch.setattr(ModsToggle, "_expected", "")
    monkeypatch.setattr(ModsToggle, "_Wanted", lambda: True)
    monkeypatch.setattr(ModsToggle, "_Controllable", lambda: True)
    monkeypatch.setattr(ModsToggle, "_State", lambda: state.mods)
    monkeypatch.setattr(ModsToggle, "_SendToggle", Press)
    monkeypatch.setattr(LibCommon, "ActivateGame", lambda: None)
    yield state
    SetTimer(ModsToggle._Verify, 0)
    SetTimer(ModsToggle._Restore, 0)


def _OnMacroThread(fn):
    def Body():
        MarkMacroThread()
        ClearMacroTimers()
        fn()

    thread = threading.Thread(target=Body)
    thread.start()
    thread.join()


def test_MissedPressIsRetriedWhenAnotherMacroStarts(game):
    def Resume():
        ModsToggle.Begin()
        ModsToggle.End()

    _OnMacroThread(Resume)
    _OnMacroThread(ModsToggle.Begin)
    assert game.settled.wait(WAIT_SECONDS)
    assert (game.mods, game.presses) == (0, 2)


def test_PressThatWorkedIsNotRepeated(game):
    game.missed = 0
    _OnMacroThread(ModsToggle.Begin)
    assert not threading.Event().wait((SETTLE_MS * 3) / 1000)
    assert (game.mods, game.presses) == (0, 1)
