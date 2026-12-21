import pytest

from automaton_commons.utils.macros import BasicAutoCore as module
from automaton_commons.utils.macros.BasicAutoCore import BasicAutoCore


@pytest.fixture
def clicks(monkeypatch):
    sent = []
    monkeypatch.setattr(module, "MouseClick", lambda button: sent.append(("injected", button)))
    monkeypatch.setattr(module, "MouseGetPos", lambda: (120, 340))
    monkeypatch.setattr(module, "ControlClick",
                        lambda target, winTitle, winText, button, count, options:
                        sent.append(("posted", target, winTitle, button, count, options)))
    monkeypatch.setattr(BasicAutoCore, "POSTED_CLICKS", False)
    return sent


def test_ClickHereInjectsByDefault(clicks):
    BasicAutoCore.ClickHere()
    assert clicks == [("injected", "left")]


def test_ClickHerePostsToTheActiveWindowAtTheCursorWhenTheGameAsksForIt(clicks):
    BasicAutoCore.POSTED_CLICKS = True
    BasicAutoCore.ClickHere()
    assert clicks == [("posted", "X120 Y340", "A", "left", 1, "NA Pos")]


def test_HoldClickPostsWhileTheKeyIsHeld(clicks, monkeypatch):
    BasicAutoCore.POSTED_CLICKS = True
    held = iter([True, True, False])
    monkeypatch.setattr(module, "ThisHotkey", lambda: "*XButton1")
    monkeypatch.setattr(module, "GetKeyState", lambda key, mode: next(held))
    monkeypatch.setattr(module, "Sleep", lambda ms: None)
    BasicAutoCore.HoldClick()
    assert [click[0] for click in clicks] == ["posted", "posted"]
