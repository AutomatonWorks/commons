import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.menus import MacroMenuCore as MacroMenuCoreModule
from automaton_commons.gui.menus.AccountSelectorCore import AccountSelectorCore
from automaton_commons.gui.menus.MacroMenuCore import MacroMenuCore
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.screen.window.GameDisplay import GameDisplay
from automaton_commons.utils.diagnostics.DevMode import DevMode


def _Menu(shown: int, total: int):
    class Menu(MacroMenuCore):
        @classmethod
        def Sections(cls) -> list[dict]:
            items = [
                {"id": f"team{n}", "run": lambda: None, "visible": (lambda n=n: n < shown)}
                for n in range(total)
            ]
            return [{"title": "Combat team", "cols": 4, "balance": True, "items": items}]

    return Menu


@pytest.mark.parametrize(("shown", "rows"), [
    (0, []), (1, [1]), (3, [3]), (4, [4]), (5, [3, 2]), (6, [3, 3]), (7, [4, 3]), (9, [3, 3, 3]),
])
def test_BalancedSectionEvensOutItsShownButtons(shown, rows):
    section = _Menu(shown, 9)._SectionsJson()[0]
    assert section["rows"] == rows
    assert len(section["items"]) == shown


@pytest.mark.parametrize(("dev", "shown", "rows"), [
    (True, [("mail", False), ("farm", True), ("all", True)], [2, 1]), (False, [("mail", False)], [1])])
def test_UnfinishedMacrosAreMarkedAndOnlyThereInDevMode(monkeypatch, dev, shown, rows):
    class Menu(MacroMenuCore):
        @classmethod
        def Sections(cls) -> list[dict]:
            return [{"title": "Combo", "cols": 2, "rows": [2, 1], "items": [
                {"id": "mail", "run": lambda: None}, {"id": "farm", "run": lambda: None, "notWorking": True},
                {"id": "all", "run": lambda: None, "notWorking": True}]}]

    monkeypatch.setattr(DevMode, "IsEnabled", staticmethod(lambda: dev))
    section = Menu._SectionsJson()[0]
    assert [(item["id"], "notWorking" in item) for item in section["items"]] == shown
    assert section["rows"] == rows


def test_AGameCanLeaveTheAccountSwitcherOut(monkeypatch):
    monkeypatch.setattr(MacroMenuCoreModule, "configBlock", dict)
    menu = _Menu(1, 1)
    assert menu._Payload()["account_switcher"] is True
    menu.AccountSwitcher = False
    assert menu._Payload()["account_switcher"] is False


def _ShowReplying(monkeypatch, reply) -> list[int]:
    switched = []
    monkeypatch.setattr(GameDisplay, "State", classmethod(lambda cls: {"running": False, "busy": False}))
    monkeypatch.setattr(MacroMenuCoreModule, "configBlock", dict)
    monkeypatch.setattr(GuiBridge, "OnNotify", {})
    monkeypatch.setattr(GuiBridge, "IsConnected", classmethod(lambda cls: True))
    monkeypatch.setattr(GuiBridge, "RequestWhileShown", classmethod(lambda cls, type_, data=None: reply))
    monkeypatch.setattr(AccountSelectorCore, "SwitchTo", classmethod(lambda cls, slot: switched.append(slot)))
    _Menu(1, 1).Show()
    return switched


def test_AnAccountPickedOverTheMenuIsSwitchedTo(monkeypatch):
    assert _ShowReplying(monkeypatch, {"type": "account_chosen", "slot": 0}) == [0]


def test_ClosingTheMenuSwitchesNothing(monkeypatch):
    assert _ShowReplying(monkeypatch, {"type": "gui_closed", "which": "macro"}) == []


def _RecordStart(monkeypatch) -> list[str]:
    steps = []
    monkeypatch.setattr(MacroMenuCoreModule, "ActivateGame", lambda: steps.append("activate"))
    monkeypatch.setattr(StatusOverlay, "RunMacro", lambda label, action: steps.append(label))
    return steps


def test_AMacroPickedInTheMenuStartsWithTheGameInFront(monkeypatch):
    steps = _RecordStart(monkeypatch)
    _ShowReplying(monkeypatch, {"type": "macro_chosen", "id": "team0"})
    assert steps == ["activate", "team0"]


def test_TheOpenMenuGetsTheAccountsItAsksFor(monkeypatch):
    sent = []
    _ShowReplying(monkeypatch, "")
    monkeypatch.setattr(AccountSelectorCore, "Payload", classmethod(lambda cls: {"accounts": []}))
    monkeypatch.setattr(GuiBridge, "Send", classmethod(lambda cls, type_, data=None: sent.append((type_, data))))
    GuiBridge.OnNotify["macro_accounts"]({})
    assert sent == [("macro_accounts", {"accounts": []})]


def test_PortraitsAndTooltipReachThePayload():
    class Menu(MacroMenuCore):
        @classmethod
        def Sections(cls) -> list[dict]:
            return [{"title": "Combat team", "cols": 4, "items": [
                {"id": "a_b", "label": "A-B", "run": lambda: None, "portraits": lambda: ["a.png", "b.png"],
                 "tooltip": lambda: "A - B"},
            ]}]

    item = Menu._SectionsJson()[0]["items"][0]
    assert item["portraits"] == ["a.png", "b.png"]
    assert item["tooltip"] == "A - B"
