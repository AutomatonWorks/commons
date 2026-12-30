"""RemoteSettings: the account settings the manager reads and writes, through the pipe of the running app
(RemotePipe) or a one-shot run of the exe (RemoteCli), both through RemoteApi. Requests and replies are JSON
objects, checked by RemoteProtocol.

  {"v": 1, "op": "accounts"}                                  -> {"ok": true, "accounts": [{"id": "0", "name": "Main"}],
                                                                 "active": "0"}   (the account macros run on)
                                                                 "uid" on an account that has one, for display and
                                                                 matching only: read and write never carry it
  {"v": 1, "op": "schema"}                                    -> {"ok": true, "schema": RemoteSchema.ManifestJson()}
  {"v": 1, "op": "read", "account": "0"}                      -> {"ok": true, "values": {...}, "pending": false}
                                                                 "counts" when the game keeps some (LastCounts): what
                                                                 it last read in game, never written from here
  {"v": 1, "op": "write", "account": "0", "values": {...}, "source": "..."}  -> {"ok": true, "applied": "now"}
  any refusal                                                 -> {"ok": false, "error": <code>, "detail": "..."}

A write is all or nothing. While a macro runs it is held and written when the macro ends ("applied":
"next_run"), so a run never changes settings halfway through. Every change goes to the log.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable

from automaton_commons.remote import RemoteSchema
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteFields import InvalidValue
from automaton_commons.remote.RemoteLockLimits import CheckOrder, ReleaseChanged
from automaton_commons.remote.RemoteProtocol import CheckFlag, CheckRequest, Refused
from automaton_commons.utils.config.IniFile import IniApply, IniReadSection, IniReadSectionNames
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LastCounts import LastCounts
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.runtime import Game
from automaton_gui.runtime.I18n import T
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads

REQUEST_FIELDS = {
    "accounts": ({"v", "op"}, {"includeFirst"}),
    "schema": ({"v", "op"}, set()),
    "read": ({"v", "op", "account"}, set()),
    "write": ({"v", "op", "account", "values"}, {"source"}),
}
ACCOUNT_ID = re.compile(r"0|[1-9][0-9]?")
SOURCE_MAX = 64
FLUSH_POLL_S = 0.5
FLUSH_TRIES = 20


class RemoteSettings:
    # true while a macro runs: the running app sets it, a one-shot run never waits
    isBusy: Callable[[], bool] = staticmethod(lambda: False)
    # account section -> {key: value} held until the running macro ends
    _pending: dict[str, dict[str, str]] = {}
    _lock = threading.RLock()
    _flusher: threading.Thread | None = None

    @classmethod
    @BatchIniReads()
    def Handle(cls, request) -> dict:
        try:
            op = CheckRequest(request, REQUEST_FIELDS)
            if op == "accounts":
                includeFirst = CheckFlag(request, "includeFirst")
                accounts = cls._Accounts()
                reply = {"ok": True, "accounts": accounts, "active": str(AccountSettings.GetActive())}
                if includeFirst and accounts:
                    reply["first"] = cls._Read(cls.AccountSection(accounts[0]["id"]))
                return reply
            if op == "schema":
                return {"ok": True, "schema": RemoteSchema.ManifestJson()}
            section = cls.AccountSection(request["account"])
            if op == "read":
                return cls._Read(section)
            return cls._Write(section, request["values"], request.get("source", ""))
        except Refused as refused:
            return {"ok": False, "error": refused.error, "detail": refused.detail}

    @classmethod
    def FlushPending(cls) -> None:
        # Under the lock, so a later write of the same key never lands first; what fails to be written stays held.
        with cls._lock:
            pending = cls._pending
            if not pending:
                return
            cls._ReleaseLocks(pending)
            IniApply(FileHelper.GetAccountFileLocation(),
                     {(section, key): value for section, values in pending.items() for key, value in values.items()})
            cls._pending = {}
        Logger.Log(f"Remote settings: held changes written for {', '.join(pending)}", LogLevel.INFO)

    @classmethod
    def Reset(cls) -> None:
        with cls._lock:
            cls._pending = {}

    @classmethod
    def _Accounts(cls) -> list[dict]:
        accountsFile = FileHelper.GetAccountFileLocation()
        prefix = FileHelperModule.Ini.Accounts.Section.ACCOUNT
        accounts = []
        for section in IniReadSectionNames(accountsFile):
            number = section[len(prefix):]
            if (section[:len(prefix)].casefold() != prefix.casefold()) or (not ACCOUNT_ID.fullmatch(number)):
                continue
            values = cls._Values(section)
            name = values.get(Game.Module().ACCOUNT_NAME_KEY.casefold(), "").strip()
            uid = values.get("uid", "").strip()
            fallback = T(RemoteSchema.Strings(), "remote_settings.account_number", "Account {number}", number=number)
            entry = {"id": number, "name": name or fallback}
            # digits only, so nothing else typed into the field leaves the PC
            if uid.isascii() and uid.isdecimal():
                entry["uid"] = uid
            if AccountLaunch.adapter is not None:
                entry["canLogin"] = AccountLaunch.Ready(number)
            accounts.append(entry)
        return accounts

    # The accounts file's section of an account id the manager sent; unknown_account when there is none.
    @staticmethod
    def AccountSection(account) -> str:
        if (not isinstance(account, str)) or (not ACCOUNT_ID.fullmatch(account)):
            raise Refused("unknown_account", "")
        wanted = (FileHelperModule.Ini.Accounts.Section.ACCOUNT + account).casefold()
        for section in IniReadSectionNames(FileHelper.GetAccountFileLocation()):
            if section.casefold() == wanted:
                return section
        raise Refused("unknown_account", account)

    @classmethod
    def _Values(cls, section: str) -> dict[str, str]:
        values = {key.casefold(): value for key, value in IniReadSection(FileHelper.GetAccountFileLocation(), section).items()}
        with cls._lock:
            for key, value in cls._pending.get(section, {}).items():
                values[key.casefold()] = value
        return values

    @classmethod
    def _Read(cls, section: str) -> dict:
        values = cls._Values(section)
        current = {key: f.Current(values) for key, f in RemoteSchema.Build().Fields().items()}
        with cls._lock:
            pending = section in cls._pending
        reply = {"ok": True, "values": current, "pending": pending}
        counts = LastCounts.Of(section[len(FileHelperModule.Ini.Accounts.Section.ACCOUNT):])
        if counts:
            reply["counts"] = counts
        return reply

    @classmethod
    def _Write(cls, section: str, changes, source) -> dict:
        if (not isinstance(changes, dict)) or (not changes):
            raise Refused("bad_request", "values")
        if (not isinstance(source, str)) or (len(source) > SOURCE_MAX) or (not source.isprintable()):
            raise Refused("bad_request", "source")
        schema = RemoteSchema.Build()
        fields = schema.Fields()
        updates: dict[str, str] = {}
        for key, value in changes.items():
            if key not in fields:
                raise Refused("unknown_key", key)
            try:
                updates.update(fields[key].Updates(value))
            except InvalidValue:
                raise Refused("invalid_value", key) from None
        before = cls._Values(section)
        cls._CheckTeams(schema.teamRules, before, updates)
        try:
            CheckOrder(fields, before | {key.casefold(): value for key, value in updates.items()}, updates)
        except InvalidValue as crossed:
            raise Refused("invalid_value", str(crossed)) from None
        applied = cls._Apply(section, updates)
        for key, value in updates.items():
            Logger.Log(f"Remote settings ({source or 'manager'}): {section} {key}: {before.get(key.casefold(), '')!r} -> "
                       f"{value!r}, {'now' if applied == 'now' else 'after the running macro'}", LogLevel.INFO)
        return {"ok": True, "applied": applied}

    # Like Team settings' Save: with any team enabled, the default team must be one of them.
    @staticmethod
    def _CheckTeams(rules, before: dict[str, str], updates: dict[str, str]) -> None:
        if rules is None:
            return
        teamKeys = {rules.defaultKey.casefold(), *(key.casefold() for key in rules.enabledKeys.values())}
        merged = dict(before)
        merged.update({key.casefold(): value for key, value in updates.items()})
        if not (teamKeys & {key.casefold() for key in updates}):
            return
        enabled = [teamID for teamID, key in rules.enabledKeys.items() if merged.get(key.casefold(), "0") == "1"]
        default = merged.get(rules.defaultKey.casefold(), "0")
        if enabled and (default not in [str(teamID) for teamID in enabled]):
            raise Refused("default_team_disabled", rules.defaultKey)

    @classmethod
    def _Apply(cls, section: str, updates: dict[str, str]) -> str:
        with cls._lock:
            if cls.isBusy():
                cls._pending.setdefault(section, {}).update(updates)
                cls._StartFlusher()
                return "next_run"
            cls.FlushPending()
            cls._ReleaseLocks({section: updates})
            IniApply(FileHelper.GetAccountFileLocation(), {(section, key): value for key, value in updates.items()})
        return "now"

    # Before the write: a write that fails is tried again, and would find no change the second time.
    @staticmethod
    def _ReleaseLocks(changes: dict[str, dict[str, str]]) -> None:
        if not RemoteSchema.LockLimits:
            return
        fields = RemoteSchema.Build().Fields()
        for section, updates in changes.items():
            saved = IniReadSection(FileHelper.GetAccountFileLocation(), section)
            ReleaseChanged(fields, {key.casefold(): value for key, value in saved.items()}, updates,
                           section[len(FileHelperModule.Ini.Accounts.Section.ACCOUNT):])

    @classmethod
    def _StartFlusher(cls) -> None:
        if (cls._flusher is not None) and cls._flusher.is_alive():
            return
        cls._flusher = threading.Thread(target=cls._FlushWhenIdle, name="remote-settings-flush", daemon=True)
        cls._flusher.start()

    @classmethod
    def _FlushWhenIdle(cls) -> None:
        problem = None
        for _ in range(FLUSH_TRIES):
            while cls.isBusy():
                time.sleep(FLUSH_POLL_S)
            try:
                cls.FlushPending()
                return
            except OSError as error:
                problem = error
                time.sleep(FLUSH_POLL_S)
        Logger.Log(f"Remote settings: held changes not written, kept for the next write or the exit: {problem}", LogLevel.ERROR)


