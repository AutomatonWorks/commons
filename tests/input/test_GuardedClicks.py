from unittest.mock import Mock, call

from automaton_commons import LibCommon
from automaton_commons.screen.capture.LibScreen import AspectRatio, Position
from automaton_commons.screen.input import GameInput
from automaton_commons.types.PixelColorArea import PixelColorArea


def test_RetriesUseGuardedInputAtEachNewMatch(monkeypatch):
    events = Mock()
    monkeypatch.setattr(LibCommon, "KeepGameInFront", events.focus)
    monkeypatch.setattr(GameInput, "KeepGameInFront", events.focus)
    monkeypatch.setattr(GameInput.yorha, "MouseMove", events.move)
    monkeypatch.setattr(GameInput.yorha, "MouseClick", events.click)
    monkeypatch.setattr(LibCommon, "MouseGetPos", Mock(side_effect=[(12, 24), (35, 40)]))
    monkeypatch.setattr(LibCommon, "Sleep", Mock())
    target = PixelColorArea(0xFFFFFF, 10, 20, 80, 90, Position.F, AspectRatio.W, 0, "button")
    monkeypatch.setattr(target, "Wait", Mock(side_effect=[[12, 24], [35, 40]]))
    destination = Mock()
    destination.Wait.side_effect = [False, True]

    assert LibCommon.ClickUntil(target, destination, 25)
    for x, y in [(12, 24), (35, 40)]:
        events.assert_has_calls([
            call.focus(), call.move(x, y, None, ""), call.focus(), call.click("left", None, None, 1, None, "", ""),
        ])
