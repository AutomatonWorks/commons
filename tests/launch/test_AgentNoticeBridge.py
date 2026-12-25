import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui.GuiBridge import GuiBridge


class _AnsweringHost:
    def __init__(self, timedOut: int) -> None:
        self.timedOut = timedOut
        self.message = None

    def Handle(self, message, reply) -> None:
        self.message = message
        reply("agent_notice_result", {"timed_out": self.timedOut})


@pytest.mark.parametrize(("timedOut", "expected"), [(1, True), (0, False)])
def test_AgentNoticeTellsWhetherItTimedOut(monkeypatch, timedOut, expected):
    host = _AnsweringHost(timedOut)
    monkeypatch.setattr(GuiBridge, "_host", host)
    monkeypatch.setattr(GuiBridge, "_Post", classmethod(lambda cls, fn: fn()))
    monkeypatch.setattr(GuiBridge, "_GameHwnd", staticmethod(lambda: 0))
    monkeypatch.setattr(GuiBridge, "Strings", staticmethod(lambda: {"common.ok": "OK"}))
    suggestions = [{"name": "Two", "image": "two.png"}]
    selected = [{"name": "One", "image": "one.png", "muted": True}]

    assert GuiBridge.AgentNotice("T", "H", "M", "one.png", "S", suggestions, 500, False, selected) is expected
    assert host.message.type == "show_agent_notice"
    assert host.message.data == {
        "game_hwnd": 0, "title": "T", "heading": "H", "message": "M", "image": "one.png", "image_muted": False,
        "selected": selected,
        "suggestions_title": "S", "suggestions": suggestions, "timeout_ms": 500, "strings": {"common.ok": "OK"},
    }


def test_AgentNoticeWithoutAHostDidNotTimeOut(monkeypatch):
    monkeypatch.setattr(GuiBridge, "_host", None)
    monkeypatch.setattr(GuiBridge, "Strings", staticmethod(dict))
    assert GuiBridge.AgentNotice("T", "H", "M") is False
