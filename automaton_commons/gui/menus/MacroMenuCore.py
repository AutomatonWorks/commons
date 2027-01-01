"""MacroMenuCore: the macro launcher's data + dispatch. sections() is per game (@host):
  [{title, cols, rows?, items: [{id, run, menuRun?, label?, gui?, stagePicker?, visible?}]}]
  id          what Ultra and remoteMacro match on, never shown when a label is set
  menuRun     replaces run when the user picked the macro in this menu (remote runs keep run)
  rows        buttons per row, otherwise cols per row
  balance     true to split the shown buttons into as few rows of at most cols as possible, evened out
              (5 buttons at cols 4 -> 3 + 2); replaces rows
  visible     function returning false to leave the button out of the menu (its row shrinks), still in the manifest
  portraits   function returning image paths the menu button shows in a row instead of its label
  tooltip     function returning the hover text of the menu button
  gui         true when the macro opens an interactive GUI, so it can't run unattended
  stagePicker "combat" | "interactive" when Ultra has its own stage picker for it
  lock        the lock id the macro checks before it starts (the manager warns before running it, see RemoteLocks);
              only combination macros carry one
  lockSetting the account setting that turns that check on, when the macro only checks its lock while it is on
  notWorking  true when the macro is not finished yet, its menu button is red and only there in dev mode
"""

from __future__ import annotations

import math
import threading

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.screen.window.GameDisplay import GameDisplay
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

# @host: the game's config_block(), assigned by the game's main.
configBlock = None


def _BalancedRows(count: int, maxPerRow: int) -> list[int]:
    if count == 0:
        return []
    rowCount = math.ceil(count / maxPerRow)
    base, extra = divmod(count, rowCount)
    return ([base + 1] * extra) + ([base] * (rowCount - extra))


class MacroMenuCore:

    _showing = False
    # Home can fire again from another thread while the menu is open.
    _showingLock = threading.Lock()

    # true to show the account / preset stage / skip picker row above the sections
    PresetRow = False
    # false to leave the Account switcher button out of that row, for a game whose login cannot switch accounts
    AccountSwitcher = True

    @classmethod
    def Sections(cls) -> list[dict]:
        raise NotImplementedError

    @staticmethod
    def _Label(item: dict) -> str:
        return item["label"] if ("label" in item) else item["id"]

    # The "macros" list of the manifest Ultra-Automaton reads.
    @classmethod
    def ManifestJson(cls) -> list[dict]:
        macros = []
        for section in cls.Sections():
            for item in section["items"]:
                macros.append({
                    "id": item["id"], "label": cls._Label(item), "section": section["title"],
                    "needs_gui": bool(item.get("gui", False)), "stage_picker": item.get("stagePicker"),
                })
        return macros

    @classmethod
    def RunById(cls, id_: str) -> None:
        cls._Start(id_)

    @classmethod
    def LabelOf(cls, id_: str) -> str:
        item = cls._Find(id_)
        return cls._Label(item) if (item is not None) else id_

    # Open the macro menu (blocking) and run whatever the user picks.
    # A macro_chosen reply runs the macro right away, account_chosen switches to that account; any other = dismissed.
    @classmethod
    def Show(cls) -> None:
        if not GuiBridge.IsConnected():
            Logger.Log("GUI host not connected; cannot open the macro menu.", LogLevel.WARN)
            return
        # Guard against re-opening the menu while it is already on screen (Home
        # can fire again during the blocking request). Released before dispatch
        # so the macro itself does not lock out a fresh Home press. A press while
        # it, or a picker the running macro waits on, is open brings that window
        # back in front of the game instead.
        with cls._showingLock:
            alreadyShowing = cls._showing or GuiBridge.WaitingOnWindow()
            if not alreadyShowing:
                cls._showing = True
        if alreadyShowing:
            GuiBridge.ActivateHostWindow()
            return
        try:
            if "macro_refresh" not in GuiBridge.OnNotify:
                GuiBridge.OnNotify["macro_refresh"] = lambda data: GuiBridge.Send(
                    "macro_sections", {"sections": cls._SectionsJson(), "config": configBlock()})
            if "macro_accounts" not in GuiBridge.OnNotify:
                GuiBridge.OnNotify["macro_accounts"] = lambda data: cls._AccountSelector().SendAccounts()
            GuiBridge.OnNotify.setdefault("game_window", GameDisplay.OnMenuRequest)
            payload = {**cls._Payload(), "game_window": GameDisplay.StartWatch()}
            reply = GuiBridge.RequestWhileShown("show_macro", payload)
        finally:
            GameDisplay.StopWatch()
            cls._showing = False

        kind = GuiBridge.JsonStr(reply, "type")
        if kind == "account_chosen":
            cls._AccountSelector().SwitchTo(GuiBridge.JsonNum(reply, "slot"))
            return
        if kind != "macro_chosen":
            return
        id_ = GuiBridge.JsonStr(reply, "id")
        Logger.Log("Macro chosen: " + id_, LogLevel.DEBUG)
        cls._Start(id_, True)

    # ---- internals ------------------------------------------------------------

    @staticmethod
    def _AccountSelector():
        # AccountSelectorCore reaches the menu through LauncherCore
        from automaton_commons.gui.menus.AccountSelectorCore import AccountSelectorCore
        return AccountSelectorCore

    @classmethod
    def _Payload(cls) -> dict:
        return {"sections": cls._SectionsJson(), "preset_row": bool(cls.PresetRow),
                "account_switcher": bool(cls.AccountSwitcher), "config": configBlock()}

    @classmethod
    def _ItemJson(cls, item: dict) -> dict:
        entry = {"id": item["id"], "label": cls._Label(item)}
        if "portraits" in item:
            entry["portraits"] = item["portraits"]()
        if "tooltip" in item:
            entry["tooltip"] = item["tooltip"]()
        if item.get("notWorking", False):
            entry["notWorking"] = 1
        return entry

    @classmethod
    def _SectionsJson(cls) -> list[dict]:
        sections = []
        for section in cls.Sections():
            items = []
            rows = list(section.get("rows", []))
            rowIndex = 0
            rowSlot = 0
            for item in section["items"]:
                rowSlot += 1
                while (len(rows) > rowIndex) and (rowSlot > section["rows"][rowIndex]):
                    rowIndex += 1
                    rowSlot = 1
                isVisible = item.get("visible", lambda: True)
                isHiddenUnfinished = item.get("notWorking", False) and (not DevMode.IsEnabled())
                if isHiddenUnfinished or (not isVisible()):
                    if len(rows) > rowIndex:
                        rows[rowIndex] -= 1
                    continue
                items.append(cls._ItemJson(item))
            if section.get("balance", False):
                rows = _BalancedRows(len(items), section["cols"])
            sections.append({"title": section["title"], "columns": section["cols"],
                             "rows": [count for count in rows if count > 0], "items": items})
        return sections

    @classmethod
    def _Find(cls, id_: str) -> dict | None:
        for section in cls.Sections():
            for item in section["items"]:
                if item["id"].lower() == id_.lower():
                    return item
        return None

    @classmethod
    def _Start(cls, id_: str, fromMenu: bool = False) -> None:
        ActivateGame()
        item = cls._Find(id_)
        if item is None:
            raise RuntimeError("This macro isn't implemented yet: " + id_)
        action = item["menuRun"] if (fromMenu and ("menuRun" in item)) else item["run"]
        StatusOverlay.RunMacro(cls._Label(item), action)
