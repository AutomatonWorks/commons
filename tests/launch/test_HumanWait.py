from unittest.mock import Mock

import pytest

from automaton_commons.utils.login import HumanWait as module


@pytest.fixture
def screens(monkeypatch):
    """What the popup looks like, one entry per second; the last one stays."""
    shown = []
    monkeypatch.setattr(module, "OverlayMessage", Mock())
    monkeypatch.setattr(module, "TickCount", lambda: 0)
    monkeypatch.setattr(module, "Sleep", lambda _ms: shown.pop(0))
    monkeypatch.setattr(module.HumanWait, "_GameInFront", staticmethod(lambda: True))
    return shown


def test_ARejectedPuzzleIsStillWaitedFor(screens):
    screens += ["blue", "red", "blue", "green"]
    popup = Mock(Wait=lambda _ms: screens[0] == "blue")

    assert not module.HumanWait.ForPopup(popup, "", lambda: screens[0] == "red")
    assert screens == ["green"]


def test_APopupThatIsGoneEndsTheWait(screens):
    screens += ["blue", "gone"]
    popup = Mock(Wait=lambda _ms: screens[0] == "blue")

    assert not module.HumanWait.ForPopup(popup, "")
    assert screens == ["gone"]
