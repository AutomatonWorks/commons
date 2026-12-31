"""Lock system

Every lock a game has is declared in its Lock class (DEFINITIONS). The state of all of them,
for every account, lives in one Locks.json next to the lock folder. Only this class writes it,
and every write goes through a temp file so a reader never sees half of it.
"""

from __future__ import annotations

import json
import os
import re
import threading
from collections import Counter

from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.macros.DryRun import DryRun
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import ANow, DateAdd, FormatTime, ParseTimestamp

# Locks.json is read and written from the macro thread and from the GUI's lock_action notifications.
_fileLock = threading.RLock()


def _ServerTime():
    from automaton_commons.LibCommon import ServerTime
    return ServerTime


# What a lock is. `reset` decides when a lock taken now frees itself:
#   LockDef.DAILY / LockDef.WEEKLY: at the account's next server reset.
#   LockDef.COOLDOWN: after {"hours": N}.
# options (all optional): {"hours": N}, {"quota": N, "quotaPeriod": LockDef.WEEKLY}, {"internal": True}, {"group": "Name"}, {"parent": "OtherLock"},
# {"devIgnorable": False} for a lock that [Dev] ignore_locks does not open.
# With a quota every lock taken counts +1; the lock that reaches N holds until the quota period
# resets, and the count goes back to 0 then. `internal` tucks the lock away in the menu, `group` puts it
# under a submenu of that name, `parent` hangs it in the submenu of another lock of the same group.
class LockDef:
    DAILY = "daily"
    WEEKLY = "weekly"
    COOLDOWN = "cooldown"

    def __init__(self, id_: str, reset: str = DAILY, options: dict | None = None) -> None:
        self.id = id_
        self.reset = reset
        options = options or {}
        self.cooldownHours = options.get("hours", 0)
        self.quotaMax = options.get("quota", 0)
        self.quotaPeriod = options.get("quotaPeriod", LockDef.WEEKLY)
        self.internal = options.get("internal", False)
        self.group = options.get("group", "")
        self.parent = options.get("parent", "")
        self.devIgnorable = options.get("devIgnorable", True)

    def HasQuota(self) -> bool:
        return self.quotaMax > 0

    def NextUnlock(self, lockedAt: str, account="") -> str:
        if self.reset == LockDef.COOLDOWN:
            return DateAdd(lockedAt, self.cooldownHours, "Hours")
        return LockDef._NextReset(self.reset, lockedAt, account)

    def PeriodEnd(self, stamp: str, account="") -> str:
        return LockDef._NextReset(self.quotaPeriod, stamp, account)

    @staticmethod
    def _NextReset(kind: str, stamp: str, account) -> str:
        if kind == LockDef.WEEKLY:
            return _ServerTime().NextWeeklyReset(stamp, account)
        return _ServerTime().NextReset(stamp, account)

    def ToJson(self) -> dict:
        quota = {"max": self.quotaMax, "period": self.quotaPeriod} if self.HasQuota() else None
        return {"id": self.id, "reset": self.reset, "cooldown_hours": self.cooldownHours, "quota": quota,
                "internal": bool(self.internal), "group": self.group, "parent": self.parent}


class LockCore:
    # Goes up only for a change that needs a migration; add the step to update().
    VERSION = 2
    NODE_KEYS = ["locked_at", "unlocks_at", "count", "count_resets_at", "ignore_enabled", "definition", "history"]
    HISTORY_LIMIT = 10

    # The game's Lock class lists its LockDefs here.
    DEFINITIONS: list[LockDef] = []

    @classmethod
    def Def_(cls, id_: str) -> LockDef:
        for lockDef in cls.DEFINITIONS:
            if lockDef.id == id_:
                return lockDef
        raise ValueError("Unknown lock: " + str(id_))

    # [{"id", "reset", "cooldown_hours", "quota", "internal"}], for the config menu payload and the manifest.
    @classmethod
    def CatalogJson(cls, onlyAvailable: bool = False) -> list[dict]:
        out = []
        for lockDef in cls.DEFINITIONS:
            if onlyAvailable and (not cls.IsAvailable(lockDef.id)):
                continue
            out.append(lockDef.ToJson())
        return out

    # A game overrides this to hide a lock from the config menu while it makes no sense for the active account.
    @classmethod
    def IsAvailable(cls, id_: str) -> bool:
        return True

    # Bring an existing Locks.json in line with this build, before anything reads it: run the migrations of
    # older versions, then make every lock match its LockDef (definition refreshed, missing keys added,
    # unknown keys dropped, locks the game no longer declares removed).
    @classmethod
    def Update(cls) -> None:
        with _fileLock:
            file = FileHelper.GetLocksFileLocation()
            if not os.path.exists(file):
                return
            root = cls._Load()
            version = root.get("version", 1)
            if version > cls.VERSION:
                Logger.Log(f"Locks.json is version {version}, newer than this build ({cls.VERSION}), left as it is", LogLevel.WARN)
                return
            before = cls._Dump(root)
            if version < 2:
                cls._MigrateTo2(root)
            for account, locks in root["accounts"].items():
                for id_ in list(locks.keys()):
                    if not cls._IsDeclared(id_):
                        del locks[id_]
                        continue
                    node = locks[id_]
                    cls._Describe(node, cls.Def_(id_))
                    for key in list(node.keys()):
                        if key not in cls.NODE_KEYS:
                            del node[key]
                    for key, empty in {"locked_at": "", "unlocks_at": "", "count": 0, "count_resets_at": ""}.items():
                        node.setdefault(key, empty)
                    node.setdefault("history", [])
                    cls._PruneHistory(node, account)
            root["version"] = cls.VERSION
            if cls._Dump(root) != before:
                cls._Save(root)
                Logger.Log(f"Locks.json updated to version {cls.VERSION}", LogLevel.INFO)

    @staticmethod
    def _MigrateTo2(root: dict) -> None:
        for locks in root["accounts"].values():
            for node in locks.values():
                if "ignored" in node:
                    node["ignore_enabled"] = node["ignored"]
                    del node["ignored"]

    @classmethod
    def _IsDeclared(cls, id_: str) -> bool:
        for lockDef in cls.DEFINITIONS:
            if lockDef.id == id_:
                return True
        return False

    # Take the lock (and count it, when it has a quota). `by` is "run", "menu" or "manager".
    # `account` is an account id, "" is the active one.
    @classmethod
    def UpdateLock(cls, id_: str, by: str = "run", account="") -> None:
        Logger.Log("|+|+| UpdateLock " + id_, LogLevel.DEBUG)
        if DryRun.Skip(f"lock {id_}"):
            return

        lockDef = cls.Def_(id_)
        with _fileLock:
            root = cls._Load()
            node = cls._Node(root, id_, account, True)
            now = ANow()
            node["locked_at"] = now
            if lockDef.HasQuota():
                periodOpen = (node["count_resets_at"] != "") and (now < node["count_resets_at"])
                count = min((node["count"] if periodOpen else 0) + 1, lockDef.quotaMax)
                if not periodOpen:
                    node["count_resets_at"] = lockDef.PeriodEnd(now, account)
                node["count"] = count
                node["unlocks_at"] = node["count_resets_at"] if (count >= lockDef.quotaMax) else lockDef.NextUnlock(now, account)
            else:
                node["unlocks_at"] = lockDef.NextUnlock(now, account)
            cls._Log(node, "lock", by, account)
            cls._Save(root)
        Logger.Log(f"|+|+| {id_} locked until " + FormatTime(node["unlocks_at"], "yyyy-MM-dd HH:mm:ss"), LogLevel.DEBUG)

    @classmethod
    def ReleaseLock(cls, id_: str, by: str = "run", account="") -> None:
        Logger.Log("|+|+| Releasing " + id_, LogLevel.DEBUG)

        cls.Def_(id_)
        with _fileLock:
            root = cls._Load()
            node = cls._Node(root, id_, account)
            if node and cls._IsHeld(node, ANow()):
                cls._Release(node, by, account)
                cls._Save(root)

    @classmethod
    def ReleaseAllLocks(cls, by: str = "run", account="") -> None:
        Logger.Log("|+|+| Releasing all locks", LogLevel.DEBUG)

        with _fileLock:
            root = cls._Load()
            changed = False
            for lockDef in cls.DEFINITIONS:
                node = cls._Node(root, lockDef.id, account)
                if node and cls._IsHeld(node, ANow()):
                    cls._Release(node, by, account)
                    changed = True
            if changed:
                cls._Save(root)

    # An ignored lock never blocks, but keeps counting.
    @classmethod
    def SetIgnored(cls, id_: str, ignored: bool, by: str = "menu", account="") -> None:
        cls.Def_(id_)
        with _fileLock:
            root = cls._Load()
            node = cls._Node(root, id_, account, True)
            node["ignore_enabled"] = 1 if ignored else 0
            cls._Log(node, "ignore" if ignored else "unignore", by, account)
            cls._Save(root)

    # Sets the counter of a quota lock by hand (0 to its max). Reaching the max holds the lock until the quota
    # period resets; going below it frees a lock that was only held by the quota.
    @classmethod
    def SetCount(cls, id_: str, value, by: str = "menu", account="") -> None:
        lockDef = cls.Def_(id_)
        if not lockDef.HasQuota():
            raise ValueError(f"Lock {id_} has no counter")
        with _fileLock:
            root = cls._Load()
            node = cls._Node(root, id_, account, True)
            now = ANow()
            oldPeriodEnd = node["count_resets_at"]
            heldByQuota = cls._IsHeld(node, now) and (node["unlocks_at"] == oldPeriodEnd)
            count = max(0, min(int(value), lockDef.quotaMax))
            node["count"] = count
            if count == 0:
                node["count_resets_at"] = ""
            elif (oldPeriodEnd == "") or (now >= oldPeriodEnd):
                node["count_resets_at"] = lockDef.PeriodEnd(now, account)
            if count >= lockDef.quotaMax:
                if not cls._IsHeld(node, now):
                    node["locked_at"] = now
                node["unlocks_at"] = node["count_resets_at"]
            elif heldByQuota:
                node["locked_at"] = ""
                node["unlocks_at"] = ""
            cls._Log(node, "set_count", by, account)
            cls._Save(root)

    # One entry point for the actions the config menu sends (GuiBridge "lock_action").
    @classmethod
    def Handle(cls, action: str, which: str, account, value="") -> None:
        match action:
            case "lock":
                cls.UpdateLock(which, "menu", account)
            case "release":
                cls.ReleaseLock(which, "menu", account)
            case "release_all":
                cls.ReleaseAllLocks("menu", account)
            case "ignore":
                cls.SetIgnored(which, True, "menu", account)
            case "unignore":
                cls.SetIgnored(which, False, "menu", account)
            case "set_count":
                cls.SetCount(which, value, "menu", account)
            case _:
                raise ValueError("Unknown lock action: " + str(action))

    # How many times a quota lock has been taken in its current quota period.
    @classmethod
    def count(cls, id_: str) -> int:
        cls.Def_(id_)
        with _fileLock:
            node = cls._Node(cls._Load(), id_, "")
        return cls._CurrentCount(node, ANow())

    @staticmethod
    def _CurrentCount(node: dict | None, now: str) -> int:
        if (not node) or (node["count_resets_at"] == "") or (now >= node["count_resets_at"]):
            return 0
        return node["count"]

    # Every lock of one account (an account id) for the manager's "locks" op. `blocks` is what IsUnlocked answers
    # outside a run that ignores the locks.
    @classmethod
    def StateJson(cls, account: str) -> list[dict]:
        now = ANow()
        locksIgnored = cls._DevIgnoresLocks()
        with _fileLock:
            root = cls._Load()
        states = []
        for lockDef in cls.DEFINITIONS:
            node = cls._Node(root, lockDef.id, account)
            held = (node is not None) and cls._IsHeld(node, now)
            ignored = (node is not None) and bool(node["ignore_enabled"])
            states.append({
                "id": lockDef.id, "held": held, "ignored": ignored,
                "blocks": held and (not ignored) and (not (locksIgnored and lockDef.devIgnorable)),
                "unlocksAt": ParseTimestamp(node["unlocks_at"]).timestamp() if held else None,
                "count": cls._CurrentCount(node, now), "countMax": lockDef.quotaMax,
            })
        return states

    @staticmethod
    def _DevIgnoresLocks() -> bool:
        ignoreLocks = SettingsCache.Read(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.DEV, "ignore_locks", 0)
        return str(ignoreLocks) == "1"

    # Whether the lock is free, and why it counts as free when that is not the clock's doing ("" otherwise).
    @classmethod
    def _Answer(cls, id_: str) -> tuple[bool, str]:
        if cls._DevIgnoresLocks() and cls.Def_(id_).devIgnorable:
            return True, "ignore_locks=1"
        if DryRun.active:
            return True, "dry run walks every path"
        if RemoteRuns.IgnoresLocks():
            return True, "the manager's run ignores the locks"

        cls.Def_(id_)
        with _fileLock:
            node = cls._Node(cls._Load(), id_, "")
        if not node:
            return True, ""
        if node["ignore_enabled"]:
            return True, "the lock is ignored"
        return not cls._IsHeld(node, ANow()), ""

    @classmethod
    def IsUnlocked(cls, id_: str) -> bool:
        Logger.Log("|+|+| IsUnlocked: " + id_, LogLevel.VERBOSE)
        unlocked, reason = cls._Answer(id_)
        if reason != "":
            Logger.Log(f"|+|+| {reason}, treating {id_} as unlocked", LogLevel.DEBUG)
        return unlocked

    @classmethod
    def LockedOf(cls, ids, summary: str = "") -> list[str]:
        """The locked ones of `ids`: each check logs at VERYVERBOSE, and one VERBOSE line when `summary` names the group."""
        locked = []
        reasons = Counter()
        for id_ in ids:
            unlocked, reason = cls._Answer(id_)
            state = "unlocked" if unlocked else "locked"
            Logger.Log(f"|+|+| {id_}: {state}{f' ({reason})' if (reason != '') else ''}", LogLevel.VERYVERBOSE)
            if reason != "":
                reasons[reason] += 1
            if not unlocked:
                locked.append(id_)
        if summary != "":
            names = f" ({', '.join(locked)})" if (len(locked) > 0) else ""
            ignored = "".join(f", {count} treated as unlocked: {reason}" for reason, count in reasons.items())
            Logger.Log(f"|+|+| {summary}: {len(locked)} of {len(ids)} locked{names}{ignored}", LogLevel.VERBOSE)
        return locked

    @classmethod
    def IsLocked(cls, id_: str) -> bool:
        return not cls.IsUnlocked(id_)

    # Locked as far as the clock goes, ignored or not.
    @staticmethod
    def _IsHeld(node: dict, now: str) -> bool:
        return (node["unlocks_at"] != "") and (now < node["unlocks_at"])

    @classmethod
    def _Release(cls, node: dict, by: str, account) -> None:
        node["locked_at"] = ""
        node["unlocks_at"] = ""
        cls._Log(node, "release", by, account)

    @classmethod
    def _Log(cls, node: dict, action: str, by: str, account) -> None:
        history = node["history"]
        history.append({"action": action, "at": ANow(), "by": by, "count": node["count"]})
        while len(history) > cls.HISTORY_LIMIT:
            history.pop(0)
        cls._PruneHistory(node, account)

    # The history only keeps the current server week: what happened before the last weekly reset goes.
    @staticmethod
    def _PruneHistory(node: dict, account) -> None:
        cutoff = DateAdd(_ServerTime().NextWeeklyReset(ANow(), account), -7, "Days")
        history = node["history"]
        while (len(history) > 0) and (history[0]["at"] < cutoff):
            history.pop(0)

    @classmethod
    def _Load(cls) -> dict:
        file = FileHelper.GetLocksFileLocation()
        if not os.path.exists(file):
            return {"version": cls.VERSION, "accounts": {}}
        with open(file, encoding="utf-8-sig") as handle:
            return cls._WithNumbers(json.load(handle))

    # Jxon read JSON true and false as 1 and 0; the code compares the flags as numbers.
    @staticmethod
    def _WithNumbers(value):
        if isinstance(value, bool):
            return 1 if value else 0
        if isinstance(value, dict):
            return {key: LockCore._WithNumbers(item) for key, item in value.items()}
        if isinstance(value, list):
            return [LockCore._WithNumbers(item) for item in value]
        return value

    # Jxon_Dump: keys in AHK Map order (sorted).
    @staticmethod
    def _Dump(root: dict, indent: int | None = None) -> str:
        return json.dumps(root, indent=indent, sort_keys=True, ensure_ascii=False)

    @classmethod
    def _Save(cls, root: dict) -> None:
        FileHelper.GenerateFolderStructure()
        file = FileHelper.GetLocksFileLocation()
        tmp = file + ".tmp"
        if os.path.exists(tmp):
            os.remove(tmp)
        with open(tmp, "w", encoding="utf-8", newline="") as handle:
            handle.write(cls._WithBooleans(cls._Dump(root, 2)))
        os.replace(tmp, file)

    # The flags are kept as 1 and 0 and written as JSON true and false.
    @staticmethod
    def _WithBooleans(text: str) -> str:
        text = re.sub(r'("(?:ignore_enabled|count_enabled|internal)": )1\b', r"\1true", text)
        return re.sub(r'("(?:ignore_enabled|count_enabled|internal)": )0\b', r"\1false", text)

    # Every node carries the definition of its lock, refreshed from the game's LockDef each time it is touched.
    @staticmethod
    def _Describe(node: dict, lockDef: LockDef) -> None:
        node["definition"] = {
            "reset": lockDef.reset,
            "cooldown_hours": lockDef.cooldownHours,
            "count_enabled": 1 if lockDef.HasQuota() else 0,
            "count_max": lockDef.quotaMax,
            "count_period": lockDef.quotaPeriod if lockDef.HasQuota() else "",
            "internal": 1 if lockDef.internal else 0,
            "group": lockDef.group,
            "parent": lockDef.parent,
        }
        node.setdefault("ignore_enabled", 0)

    # The state of one lock for one account, None when it has none and `create` is false.
    @classmethod
    def _Node(cls, root: dict, id_: str, account, create: bool = False) -> dict | None:
        accounts = root["accounts"]
        if account == "":
            account = AccountSettings.GetActive()
        key = str(account)
        if key not in accounts:
            if not create:
                return None
            accounts[key] = {}
        locks = accounts[key]
        if id_ not in locks:
            if not create:
                return None
            locks[id_] = {"count": 0, "count_resets_at": "", "history": [], "locked_at": "", "unlocks_at": ""}
        cls._Describe(locks[id_], cls.Def_(id_))
        return locks[id_]
