import os

import pytest

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.hotkeys import ReloadKeyFocus as ReloadKeyFocusModule
from automaton_commons.utils.hotkeys.ReloadKeyFocus import ReloadKeyFocus
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import ClearHotkeys, Hotkey
from yorha.keyboard.Hotkeys import _matcher

GAME_PID = 4242
OTHER_PID = 777
# a combo: Windows does not take it as a system hotkey, so it stays on the hook and the test reads its state
RELOAD_KEY = "~Tab & 9"


@pytest.fixture
def reloadKey(monkeypatch):
    monkeypatch.setattr(IniValidator, "registeredKeys", {"ReloadHK": RELOAD_KEY})
    monkeypatch.setattr(FileHelper, "GetGamePID", classmethod(lambda cls: GAME_PID))
    Hotkey(RELOAD_KEY, lambda *_: None, "Panic")
    yield
    ClearHotkeys()


def _InFront(monkeypatch, pid: int) -> None:
    monkeypatch.setattr(ReloadKeyFocusModule, "WinActive", lambda title: title == f"ahk_pid {pid}")


def _Enabled() -> bool:
    return RELOAD_KEY.lower() in _matcher.enabled


@pytest.mark.parametrize("pid", [GAME_PID, os.getpid()], ids=["game", "app"])
def test_ReloadKeyWorksWithTheGameOrTheAppInFront(monkeypatch, reloadKey, pid):
    _InFront(monkeypatch, OTHER_PID)
    ReloadKeyFocus.Update()
    _InFront(monkeypatch, pid)
    ReloadKeyFocus.Update()
    assert _Enabled()


def test_ReloadKeyIsOffWithAnotherWindowInFront(monkeypatch, reloadKey):
    _InFront(monkeypatch, OTHER_PID)
    ReloadKeyFocus.Update()
    assert not _Enabled()
