from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.utils.login.AccountHotkeys import AccountHotkeys
from automaton_commons.utils.login.AccountSettings import AccountSettings

SAVED_MAILS = {0: "nirvash@example.com"}


class FakeLogin:
    loginShown = True
    boxChecks = 0

    @classmethod
    def LoginBox(cls):
        return "box"

    @classmethod
    def IsShown(cls, popup, delay):
        cls.boxChecks += 1
        return cls.loginShown

    @staticmethod
    def SwitchLabel(num):
        return f"Switch to {num}"

    @staticmethod
    def SwitchAccount(num):
        pass


def _Setup(monkeypatch, loginShown=True) -> list[str]:
    started: list[str] = []
    FakeLogin.loginShown = loginShown
    FakeLogin.boxChecks = 0
    monkeypatch.setattr(AccountSettings, "Read",
                        staticmethod(lambda key, default="", account="": SAVED_MAILS.get(account, default)))
    monkeypatch.setattr(StatusOverlay, "RunMacro", staticmethod(lambda label, fn: started.append(label)))
    return started


def test_SavedAccountSwitchesFromTheLoginPrompt(monkeypatch):
    started = _Setup(monkeypatch)
    AccountHotkeys._Switch(FakeLogin, 0)
    assert started == ["Switch to 0"]


def test_EmptySlotDoesNothing(monkeypatch):
    started = _Setup(monkeypatch)
    AccountHotkeys._Switch(FakeLogin, 2)
    assert started == []
    assert FakeLogin.boxChecks == 0


def test_SavedAccountOutsideTheLoginPromptDoesNothing(monkeypatch):
    started = _Setup(monkeypatch, loginShown=False)
    AccountHotkeys._Switch(FakeLogin, 0)
    assert started == []
