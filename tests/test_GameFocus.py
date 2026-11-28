import threading

from automaton_commons.screen import GameFocus
from yorha import MarkMacroThread

GAME = "ahk_pid 1234"


def _Fake(monkeypatch, title: str, active: bool) -> list[str]:
    activated: list[str] = []
    monkeypatch.setattr(GameFocus, "_GameWinTitle", lambda: title)
    monkeypatch.setattr(GameFocus, "WinActive", lambda _title: active)
    monkeypatch.setattr(GameFocus, "WinActivate", activated.append)
    monkeypatch.setattr(GameFocus, "WinWaitActive", lambda _title, _timeout: 1)
    return activated


def _OnMacroThread(fn) -> None:
    def Run() -> None:
        MarkMacroThread()
        fn()

    thread = threading.Thread(target=Run)
    thread.start()
    thread.join()


def test_MacroBringsTheGameBackWhenAnotherWindowIsActive(monkeypatch):
    activated = _Fake(monkeypatch, GAME, active=False)
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert activated == [GAME]


def test_MacroLeavesTheGameAloneWhenItIsActive(monkeypatch):
    activated = _Fake(monkeypatch, GAME, active=True)
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert activated == []


def test_OtherThreadsNeverStealFocus(monkeypatch):
    activated = _Fake(monkeypatch, GAME, active=False)
    GameFocus.KeepGameInFront()
    assert activated == []


def test_NothingToActivateWithoutAGame(monkeypatch):
    activated = _Fake(monkeypatch, "", active=False)
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert activated == []
