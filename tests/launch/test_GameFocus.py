import threading

from automaton_commons.i18n.Locale import Locale
from automaton_commons.screen.input import GameInput
from automaton_commons.screen.window import GameFocus
from automaton_commons.utils.macros.MacroStack import MacroStack
from yorha import MacroStopped, MarkMacroThread, TargetError

GAME = "ahk_pid 1234"


def _Fake(monkeypatch, title: str, active: bool, idleMs: int = GameFocus.USER_IDLE_MS) -> list[str]:
    activated: list[str] = []
    monkeypatch.setattr(GameFocus, "_GameWinTitle", lambda: title)
    monkeypatch.setattr(GameFocus, "WinActive", lambda _title: active)
    monkeypatch.setattr(GameFocus, "WinActivate", activated.append)
    monkeypatch.setattr(GameFocus, "WinWaitActive", lambda _title, _timeout: 1)
    monkeypatch.setattr(GameFocus, "TimeIdlePhysical", lambda: idleMs)
    monkeypatch.setattr(GameFocus, "Sleep", lambda _ms: None)
    monkeypatch.setattr(GameFocus, "Checkpoint", lambda: None)
    monkeypatch.setattr(Locale, "Get", staticmethod(lambda key: key))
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


def _ErrorOnMacroThread(fn) -> BaseException | None:
    caught: list[BaseException] = []

    def Run() -> None:
        try:
            fn()
        except BaseException as error:
            caught.append(error)

    _OnMacroThread(Run)
    return caught[0] if caught else None


def test_NoTextIsTypedWhenTheGameDoesNotComeToTheFront(monkeypatch):
    activated = _Fake(monkeypatch, GAME, active=False)
    monkeypatch.setattr(GameFocus, "WinWaitActive", lambda _title, _timeout: 0)
    typed: list[str] = []
    monkeypatch.setattr(GameInput.yorha, "SendText", typed.append)
    assert isinstance(_ErrorOnMacroThread(lambda: GameInput.SendText("password")), RuntimeError)
    assert activated == [GAME] * GameFocus.ACTIVATE_ATTEMPTS
    assert typed == []


def test_NoTextIsTypedWhenTheGameClosesWhileActivating(monkeypatch):
    _Fake(monkeypatch, GAME, active=False)

    def Gone(_title):
        monkeypatch.setattr(GameFocus.GameWatcher, "GameClosed", classmethod(lambda cls: True))
        raise TargetError("gone")

    monkeypatch.setattr(GameFocus, "WinActivate", Gone)
    typed: list[str] = []
    monkeypatch.setattr(GameInput.yorha, "SendText", typed.append)
    assert isinstance(_ErrorOnMacroThread(lambda: GameInput.SendText("password")), MacroStopped)
    assert typed == []


def test_MacroLeavesTheGameAloneWhenItIsActive(monkeypatch):
    activated = _Fake(monkeypatch, GAME, active=True)
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert activated == []


def test_OtherThreadsNeverStealFocus(monkeypatch):
    activated = _Fake(monkeypatch, GAME, active=False)
    GameFocus.KeepGameInFront()
    assert activated == []


def test_BusyUserKeepsTheirWindowUntilTheyStop(monkeypatch):
    idle = iter([0, 400, 1200, GameFocus.USER_IDLE_MS])
    activated = _Fake(monkeypatch, GAME, active=False)
    seen: list[int] = []

    def NextIdle() -> int:
        seen.append(next(idle))
        return seen[-1]

    steps: list[str] = []
    monkeypatch.setattr(GameFocus, "TimeIdlePhysical", NextIdle)
    monkeypatch.setattr(MacroStack, "StepText", classmethod(lambda cls: "Collecting mail"))
    monkeypatch.setattr(MacroStack, "Step", classmethod(lambda cls, text: steps.append(text)))
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert seen == [0, 400, 1200, GameFocus.USER_IDLE_MS]
    assert activated == [GAME]
    assert steps == ["focus.step.waiting_for_user", "Collecting mail"]


def test_UserBringingTheGameBackThemselvesNeedsNoActivation(monkeypatch):
    activeAnswers = iter([False, True])
    activated = _Fake(monkeypatch, GAME, active=False, idleMs=0)
    monkeypatch.setattr(GameFocus, "WinActive", lambda _title: next(activeAnswers))
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert activated == []


def test_NothingToActivateWithoutAGame(monkeypatch):
    activated = _Fake(monkeypatch, "", active=False)
    _OnMacroThread(GameFocus.KeepGameInFront)
    assert activated == []
