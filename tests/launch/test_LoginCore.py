from unittest.mock import Mock

import pytest

from automaton_commons.utils.login import LoginCore as login
from yorha.vision import PixelGroup


@pytest.mark.parametrize("first", ["puzzle", "eula"])
def test_switch_resumes_after_agreement(monkeypatch, first):
    monkeypatch.setattr(login.LastUsed, "Record", Mock())
    screens = ["form", first, "eula", "title", "world"] if first == "puzzle" else ["form", first, "title", "world"]
    sleeps = []

    def pixel(name):
        return Mock(Wait=lambda *_: screens[0] == name)

    class Game(login.LoginCore):
        LoginBox = Mock(return_value=pixel("form"))
        PuzzlePopup = Mock(return_value=pixel("puzzle"))
        EulaPopup = Mock(return_value=pixel("eula"))
        InGameScreen = Mock(return_value=pixel("world"))
        SwitchLabel = Mock(return_value="switch")
        SolveLoginPuzzle = Mock(return_value=False)
        ExitIfGameClosed = Mock()
        IsInGame = Mock(return_value=False)

        @staticmethod
        def ClickStartGame():
            assert screens.pop(0) == "form"
            sleeps.clear()

        @staticmethod
        def ClickEulaAccept():
            assert screens.pop(0) == "eula"

        @staticmethod
        def AdvanceLogin():
            assert screens.pop(0) == "title"

    def solve(*_):
        assert screens.pop(0) == "puzzle"
        assert not sleeps
        return False

    for name in ("StatusOverlay", "Logger", "OverlayNotice", "AccountSettings", "FileHelper",
                 "FileHelperModule", "SendKey", "SendText", "_SetNumLockState", "Locale", "Secrets"):
        monkeypatch.setattr(login, name, Mock())
    login.FileHelperModule.Ini.Accounts.Section.ACCOUNT = "account"
    monkeypatch.setattr(login, "IniRead", Mock(return_value="saved"))
    monkeypatch.setattr(login, "Sleep", sleeps.append)
    monkeypatch.setattr(login.HumanWait, "ForPopup", solve)
    monkeypatch.setattr(PixelGroup, "Checkpoint", Mock())
    monkeypatch.setattr(PixelGroup, "TickCount", Mock(side_effect=range(0, 100000, 3000)))

    Game.SwitchAccount(1)

    assert screens == ["world"]
    assert not sleeps


@pytest.mark.parametrize("target,typed", [("4", "4"), ("0", "0"), (None, 2)])
def test_TheLoginFormGetsTheTargetedSlotOrElseTheActiveAccount(monkeypatch, target, typed):
    class Game(login.LoginCore):
        LoginBox = Mock(return_value=Mock(Wait=Mock(return_value=True)))
        InGameScreen = Mock()
        WaitLoginProgress = Mock(return_value="")
        ExitIfGameClosed = Mock()
        LogIntoAccount = Mock(return_value=False)

    monkeypatch.setattr(login, "Checkpoint", Mock())
    monkeypatch.setattr(login, "AccountSettings", Mock(GetActive=Mock(return_value=2)))
    monkeypatch.setattr(login.LoginCore, "loginSlot", target)

    assert not Game._ContinueLogin(False)

    Game.LogIntoAccount.assert_called_once_with(typed)


def test_ABlockedLoginIsTriedOnceAndHaltsTheQueue(monkeypatch):
    clicks = []
    halted = []

    class Game(login.LoginCore):
        LoginBox = Mock(return_value=Mock(Wait=lambda *_: True))
        WaitLoginProgress = Mock(return_value="")
        IsLoginLimited = Mock(return_value=True)

        @staticmethod
        def ClickStartGame():
            clicks.append("start")

    for name in ("StatusOverlay", "Logger", "OverlayNotice", "FileHelper", "FileHelperModule", "SendKey", "SendText",
                 "Locale", "Secrets", "Sleep", "Checkpoint"):
        monkeypatch.setattr(login, name, Mock())
    login.FileHelperModule.Ini.Accounts.Section.ACCOUNT = "account"
    monkeypatch.setattr(login, "IniRead", Mock(return_value="saved"))
    monkeypatch.setattr(login.RemoteRuns, "MarkHalted", halted.append)

    with pytest.raises(login.LoginLimited):
        Game.LogIntoAccount(1)

    assert clicks == ["start"]
    assert halted == ["login_limit"]
