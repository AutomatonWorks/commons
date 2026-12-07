"""RemoteLocks: one account's locks, read only, for the manager: its stage picker (the coffee is claimed once
Dailies is held) and its warning before a macro whose lock is set ("run anyway" then runs with ignoreLocks).
The running app's pipe and the one-shot CLI both answer it.

  {"v": 1, "op": "locks", "account": "0"}  -> {"ok": true, "locks": [...], "macros": [...]}
  refusals: unknown_account, bad_request

locks    LockCore.StateJson: {"id", "held", "ignored", "blocks", "unlocksAt": epoch seconds | null, "count", "countMax"}
macros   the macros the game ties to a lock (the menu item's "lock"): {"id", "lock", "blocks"}. An item with a
         "lockSetting" only checks its lock while that account setting is on (Outposts' OutpostLockWeekly), so off
         it never blocks.
"""

from __future__ import annotations

from automaton_commons.remote.RemoteProtocol import CheckRequest, Refused
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.utils.AccountSettings import AccountSettings

REQUEST_FIELDS = {
    "locks": ({"v", "op", "account"}, set()),
}


# The game's Lock and MacroMenu, which its main assigns to AppBootstrap before the CLI or the pipe ever answer.
def _HostClasses():
    from automaton_commons.utils import AppBootstrap
    return AppBootstrap.Lock, AppBootstrap.MacroMenu


def Handle(request) -> dict:
    try:
        CheckRequest(request, REQUEST_FIELDS)
        account = request["account"]
        RemoteSettings.AccountSection(account)
        lockClass, macroMenu = _HostClasses()
        locks = lockClass.StateJson(account)
        return {"ok": True, "locks": locks, "macros": _Macros(macroMenu, locks, account)}
    except Refused as refused:
        return {"ok": False, "error": refused.error, "detail": refused.detail}


def _Macros(macroMenu, locks: list[dict], account: str) -> list[dict]:
    blocking = {state["id"] for state in locks if state["blocks"]}
    macros = []
    for section in macroMenu.Sections():
        for item in section["items"]:
            if "lock" not in item:
                continue
            checked = ("lockSetting" not in item) or (str(AccountSettings.Read(item["lockSetting"], 0, account)) == "1")
            macros.append({"id": item["id"], "lock": item["lock"], "blocks": checked and (item["lock"] in blocking)})
    return macros
