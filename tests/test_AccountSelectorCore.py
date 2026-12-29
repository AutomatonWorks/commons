import pytest

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.menus import AccountSelectorCore as SelectorModule
from automaton_commons.gui.menus import MacroMenuCore
from automaton_commons.gui.menus.AccountSelectorCore import AccountSelectorCore, MaskMail
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.utils.config import IniValidator as IniValidatorModule
from automaton_commons.utils.config.IniFile import IniApply
from automaton_commons.utils.launch import LauncherCore
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LastUsed import LastUsed
from automaton_commons.utils.storage.FileHelper import FileHelper

SAVED = {
    0: {"mail": "nirvash@example.com", "AccountName": "Nirvash", "Server": "america"},
    3: {"mail": "zleda.second@example.com", "AccountName": ""},
}


def test_LongNamesKeepBothEnds():
    assert MaskMail("zleda.second@example.com") == "zle******ond@example.com"


def test_ShortNamesKeepOnlyTheirStart():
    assert MaskMail("nirvash@example.com") == "nir****@example.com"


def test_NamesWithNothingToHideStayAsTheyAre():
    assert MaskMail("abc@example.com") == "abc@example.com"


class _ResetRules:
    DEFAULT_REGION = "europe"
    REGION_UTC_OFFSETS = {"america": -5, "europe": 1, "asia": 8}


def _Setup(monkeypatch, details=None) -> None:
    def Read(key, default="", account=""):
        return SAVED.get(account, {}).get(key, default)

    monkeypatch.setattr(AccountSettings, "Read", staticmethod(Read))
    monkeypatch.setattr(AccountSettings, "DefinedSlots", staticmethod(lambda: list(SAVED)))
    monkeypatch.setattr(AccountSettings, "GetActive", staticmethod(lambda: 3))
    monkeypatch.setattr(Locale, "Get", staticmethod(lambda key: "account {n}" if (key == "login.account_n") else key))
    monkeypatch.setattr(IniValidatorModule, "ResetRules", _ResetRules)
    monkeypatch.setattr(LastUsed, "StartCounting", classmethod(lambda cls: None))
    monkeypatch.setattr(LastUsed, "Texts", classmethod(lambda cls, slot: (f"ago {slot}", f"at {slot}")))
    monkeypatch.setattr(LastUsed, "SlotInGame", staticmethod(lambda: None))
    monkeypatch.setattr(SelectorModule, "AccountDetails", details)


def test_ListsOnlySavedAccountsAndMarksTheActiveOne(monkeypatch):
    _Setup(monkeypatch)
    accounts = AccountSelectorCore.Accounts()
    assert [account["slot"] for account in accounts] == [0, 3]
    assert [account["current"] for account in accounts] == [False, True]
    assert accounts[0]["name"] == "Nirvash"
    assert accounts[1]["name"] == "account 3"
    assert accounts[1]["mail"] == "zle******ond@example.com"
    assert [account["server"] for account in accounts] == ["account_selector.server.america",
                                                           "account_selector.server.europe"]
    assert (accounts[1]["lastUsed"], accounts[1]["lastUsedAt"]) == ("ago 3", "at 3")
    assert accounts[0]["details"] is None


@pytest.mark.parametrize(("slotInGame", "seen", "locked"), [
    (3, True, [False, True]), (3, False, [False, False]), (None, True, [False, False])])
def test_TheActiveAccountIsLockedOnlyWhileItsUidIsOnScreen(monkeypatch, slotInGame, seen, locked):
    _Setup(monkeypatch)
    monkeypatch.setattr(LastUsed, "SlotInGame", staticmethod(lambda: slotInGame))
    monkeypatch.setattr(AccountLaunch, "IsSeenInGame", staticmethod(lambda account: seen and (account == "3")))
    assert [account["locked"] for account in AccountSelectorCore.Accounts()] == locked


def test_AFailedLookAtTheScreenStillOpensTheSelector(monkeypatch):
    def Fail(account):
        raise OSError("no capture")

    _Setup(monkeypatch)
    monkeypatch.setattr(LastUsed, "SlotInGame", staticmethod(lambda: 3))
    monkeypatch.setattr(AccountLaunch, "IsSeenInGame", staticmethod(Fail))
    monkeypatch.setattr(SelectorModule.Logger, "Log", lambda *_: None)
    assert not any(account["locked"] for account in AccountSelectorCore.Accounts())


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


def test_TheSwitcherGetsTheSettingsDataAndTheAccountsAgainWhenItAsks(monkeypatch):
    _Setup(monkeypatch)
    asked, sent = [], []
    monkeypatch.setattr(MacroMenuCore, "configBlock", lambda: {"conf_file": "x.conf"})
    monkeypatch.setattr(GuiBridge, "OnNotify", {})
    monkeypatch.setattr(GuiBridge, "IsConnected", staticmethod(lambda: True))
    monkeypatch.setattr(GuiBridge, "WaitingOnWindow", staticmethod(lambda: False))
    monkeypatch.setattr(GuiBridge, "RequestWhileShown", staticmethod(lambda kind, data: asked.append((kind, data)) or ""))
    monkeypatch.setattr(GuiBridge, "Send", staticmethod(lambda kind, data: sent.append((kind, data))))
    AccountSelectorCore.Show()
    assert asked == [("show_accounts", {**AccountSelectorCore.Payload(), "config": {"conf_file": "x.conf"}})]
    GuiBridge.OnNotify["macro_accounts"]({})
    assert sent == [("macro_accounts", AccountSelectorCore.Payload())]


def test_AccountsPastTheTenthNumberAreListed(host):
    accountsFile = FileHelper.GetAccountFileLocation()
    IniApply(accountsFile, {("Account12", "mail"): "b@example.com", ("Account2", "mail"): "a@example.com",
                            ("Account5", "mail"): "", ("Account100", "mail"): "c@example.com", ("NextAccount", "id"): "13"})
    assert AccountSettings.DefinedSlots() == [2, 12]
