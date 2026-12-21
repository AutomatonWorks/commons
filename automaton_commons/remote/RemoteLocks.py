"""RemoteLocks: one account's locks, read only, for the manager: its stage picker (the coffee is claimed once
Dailies is held) and its warning before a launch mode or macro whose lock is set ("run anyway" then runs with
ignoreLocks). The running app's pipe and the one-shot CLI both answer it.

  {"v": 1, "op": "locks", "account": "0"}  -> {"ok": true, "locks": [...], "modes": [...], "macros": [...]}
  refusals: unknown_account, bad_request

locks    LockCore.StateJson: {"id", "held", "ignored", "blocks", "unlocksAt": epoch seconds | null, "count", "countMax"}
modes    the launch modes the game ties to a lock (the BUTTONS entry's "lock"): {"key", "lock", "blocks"}
macros   the macros the game ties to a lock (the menu item's "lock"): {"id", "lock", "blocks"}
         An entry with a "lockSetting" only checks its lock while that account setting is on (Outposts'
         OutpostLockWeekly), so off it never blocks.
"""

from __future__ import annotations

from automaton_commons.remote.RemoteProtocol import CheckRequest, Refused
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.utils.login.AccountSettings import AccountSettings

REQUEST_FIELDS = {
    "locks": ({"v", "op", "account"}, set()),
}


# The game's Lock, LaunchOption and MacroMenu, which its main assigns to AppBootstrap before the CLI or the pipe
# ever answer.
def _HostClasses():
    from automaton_commons.utils.lifecycle import AppBootstrap
    return AppBootstrap.Lock, AppBootstrap.LaunchOption, AppBootstrap.MacroMenu


def Handle(request) -> dict:
    try:
        CheckRequest(request, REQUEST_FIELDS)
        account = request["account"]
        RemoteSettings.AccountSection(account)
        lockClass, launchOption, macroMenu = _HostClasses()
        locks = lockClass.StateJson(account)
        blocking = {state["id"] for state in locks if state["blocks"]}
        modes = [{"key": key, **_Tie(button, blocking, account)}
                 for key, button in launchOption.BUTTONS.items() if "lock" in button]
        macros = [{"id": item["id"], **_Tie(item, blocking, account)}
                  for section in macroMenu.Sections() for item in section["items"] if "lock" in item]
        return {"ok": True, "locks": locks, "modes": modes, "macros": macros}
    except Refused as refused:
        return {"ok": False, "error": refused.error, "detail": refused.detail}


def _Tie(entry: dict, blocking: set[str], account: str) -> dict:
    checked = ("lockSetting" not in entry) or (str(AccountSettings.Read(entry["lockSetting"], 0, account)) == "1")
    return {"lock": entry["lock"], "blocks": checked and (entry["lock"] in blocking)}
