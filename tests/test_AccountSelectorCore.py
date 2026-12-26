from automaton_commons.gui.menus import AccountSelectorCore as SelectorModule
from automaton_commons.gui.menus.AccountSelectorCore import AccountSelectorCore, MaskMail
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.launch import LauncherCore
from automaton_commons.utils.login.AccountSettings import AccountSettings

SAVED = {
    0: {"mail": "nirvash@example.com", "AccountName": "Nirvash"},
    3: {"mail": "zleda.second@example.com", "AccountName": ""},
}


def test_LongNamesKeepBothEnds():
    assert MaskMail("zleda.second@example.com") == "zle******ond@example.com"


def test_ShortNamesKeepOnlyTheirStart():
    assert MaskMail("nirvash@example.com") == "nir****@example.com"


def test_NamesWithNothingToHideStayAsTheyAre():
    assert MaskMail("abc@example.com") == "abc@example.com"


def _Setup(monkeypatch, details=None) -> None:
    def Read(key, default="", account=""):
        return SAVED.get(account, {}).get(key, default)

    monkeypatch.setattr(AccountSettings, "Read", staticmethod(Read))
    monkeypatch.setattr(AccountSettings, "GetActive", staticmethod(lambda: 3))
    monkeypatch.setattr(Locale, "Get", staticmethod(lambda key: "account {n}" if (key == "login.account_n") else key))
    monkeypatch.setattr(AccountSelectorCore, "_KeyLabel", staticmethod(lambda slot: f"Num {slot}"))
    monkeypatch.setattr(SelectorModule, "AccountDetails", details)


def test_ListsOnlySavedAccountsAndMarksTheActiveOne(monkeypatch):
    _Setup(monkeypatch)
    accounts = AccountSelectorCore.Accounts()
    assert [account["slot"] for account in accounts] == [0, 3]
    assert [account["current"] for account in accounts] == [False, True]
    assert accounts[0]["name"] == "Nirvash"
    assert accounts[1]["name"] == "account 3"
    assert accounts[1]["mail"] == "zle******ond@example.com"
    assert accounts[0]["details"] is None


def test_APickedAccountIsSwitchedToWithTheGameInFront(monkeypatch):
    steps = []

    class Login:
        SwitchLabel = staticmethod(str)
        SwitchToAccount = staticmethod(steps.append)

    monkeypatch.setattr(LauncherCore, "LoginManager", Login)
    monkeypatch.setattr(SelectorModule, "ActivateGame", lambda: steps.append("activate"))
    monkeypatch.setattr(StatusOverlay, "RunMacro", lambda label, action: action())
    AccountSelectorCore.SwitchTo(3)
    assert steps == ["activate", 3]


def test_GameDetailsAreAddedPerAccount(monkeypatch):
    _Setup(monkeypatch, details=lambda slot: {"lines": [["Slot", str(slot)]]})
    accounts = AccountSelectorCore.Accounts()
    assert accounts[1]["details"] == {"lines": [["Slot", "3"]]}
