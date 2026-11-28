from yorha import Hotkey, Suspend, Suspended
from yorha.Hotkeys import _matcher

from automaton_commons.utils.AppBootstrap import AppBootstrap
from automaton_commons.utils.IniValidator import IniValidator


def _Exempt(key: str) -> bool:
    return key.lower() in _matcher.exempt


def _Setup(monkeypatch) -> None:
    monkeypatch.setattr(IniValidator, "registeredKeys", {"ReloadHK": "~Insert", "PauseHK": "~Pause"})
    monkeypatch.setattr(AppBootstrap, "manualPause", False)
    Hotkey("~Pause", lambda *_: None, "S")
    Suspend(False)


def test_LockLeavesOnlyTheStopAndReloadKeys(monkeypatch):
    _Setup(monkeypatch)
    AppBootstrap.LockHotkeysTo(["F8"])
    try:
        assert Suspended()
        assert _Exempt("F8")
        assert _Exempt("~Insert")
        assert not _Exempt("~Pause")
    finally:
        AppBootstrap.UnlockHotkeys()


def test_UnlockRestoresThePauseKeyAndResumesHotkeys(monkeypatch):
    _Setup(monkeypatch)
    AppBootstrap.LockHotkeysTo(["F8"])
    AppBootstrap.UnlockHotkeys()
    assert not Suspended()
    assert not _Exempt("F8")
    assert not _Exempt("~Insert")
    assert _Exempt("~Pause")
    assert AppBootstrap.lockedKeys == []


def test_PauseKeyCannotUndoTheLock(monkeypatch):
    _Setup(monkeypatch)
    AppBootstrap.LockHotkeysTo(["F8"])
    try:
        AppBootstrap.ToggleManualPause()
        assert not AppBootstrap.manualPause
        assert Suspended()
    finally:
        AppBootstrap.UnlockHotkeys()


def test_GameFocusTimerLeavesTheLockAlone(monkeypatch):
    _Setup(monkeypatch)
    AppBootstrap.LockHotkeysTo(["F8"])
    try:
        Suspend(True)
        AppBootstrap.SuspendOnGameInactive()
        assert Suspended()
    finally:
        AppBootstrap.UnlockHotkeys()
