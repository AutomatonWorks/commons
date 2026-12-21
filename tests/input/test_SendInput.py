from automaton_commons.worker import SendInput
from automaton_commons.worker.SendInput import Mouse


def _FakeInput(monkeypatch, focused):
    sent = []
    monkeypatch.setattr(SendInput, "IsForeground", lambda _hwnd: focused["value"])
    monkeypatch.setattr(SendInput, "SendMouseButton", lambda button, buttonUp: sent.append((button, buttonUp)) or True)
    return sent


def test_MouseHoldsAButtonOnceAndReleasesIt(monkeypatch):
    focused = {"value": True}
    sent = _FakeInput(monkeypatch, focused)
    mouse = Mouse(1, lambda _level, _text: None)
    assert mouse.Down()
    assert mouse.Down()
    assert mouse.IsHeld()
    mouse.Up()
    mouse.Up()
    assert sent == [("left", False), ("left", True)]


def test_MousePressesNothingWithoutFocusAndReleasesHeldButtons(monkeypatch):
    focused = {"value": True}
    sent = _FakeInput(monkeypatch, focused)
    mouse = Mouse(1, lambda _level, _text: None)
    mouse.Down("right")
    focused["value"] = False
    assert not mouse.Down()
    assert not mouse.IsHeld("right")
    assert sent == [("right", False), ("right", True)]


def test_MouseWarnsOnceWhenSendInputIsBlocked(monkeypatch):
    monkeypatch.setattr(SendInput, "IsForeground", lambda _hwnd: True)
    monkeypatch.setattr(SendInput, "SendMouseButton", lambda button, buttonUp: False)
    warnings = []
    mouse = Mouse(1, lambda level, text: warnings.append(level))
    assert not mouse.Down()
    assert not mouse.Down()
    assert warnings == ["WARNING"]
