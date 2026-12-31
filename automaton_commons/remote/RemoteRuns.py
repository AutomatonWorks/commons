"""RemoteRuns: the runs the manager starts and watches on the running app, through the remote pipe.

  {"v": 1, "op": "status"}                                -> {"ok": true, "state": "idle" | "running",
                                                              "macro": "...", "step": "...", "run": {...} | null,
                                                              "lastEnd": {...} | null, "busy": "..." | null}
  {"v": 1, "op": "hold"}                                  -> {"ok": true, "busy": "..." | null}
  {"v": 1, "op": "stop", "runId": <id>}                   -> {"ok": true, "stopped": true | false, "busy": "..." | null}
  {"v": 1, "op": "login", "runId": <id>, "allowed": true} -> {"ok": true}
  {"v": 1, "op": "follow", "runId": <id>}                 -> {"ok": true}
  {"v": 1, "op": "hideReport", "runId": <id>}             -> {"ok": true}
  {"v": 1, "op": "queueWait", "runId": <id>, "nextGame": <app>, "nextAccount": <optional slot>} -> {"ok": true, "ready": bool}
  {"v": 1, "op": "report", "runId": <id>}                 -> {"ok": true, "reports": [...]}
  {"v": 1, "op": "launch", "mode": <key>, "runId": <id>}  -> {"ok": true, "runId": <id>}
  {"v": 1, "op": "macro", "id": <id>, "runId": <id>}      -> {"ok": true, "runId": <id>}
  {"v": 1, "op": "macro", "id": <id>, "runId": <id>, "pick": {"typeId": 3, ...}}   (a macro with a stage picker)
  launch optionally takes "account": a local slot id, also --remote-account <id> after the run id on the CLI.
  "waitForUser": true (--remote-wait-for-user) keeps the game open for queueWait, even on a very short run.
  Only modes in account_modes allow it. The launch callback waits for a verified in-game UID.
  launch and macro take "ignoreLocks": true too: every lock reads as open for that run only (the manager's
  "Run anyway"); nothing in Locks.json changes, and a run that caps something still takes its lock.
  a launch with an account takes "confirmLogin": true (--remote-confirm-login): with every account logged out, the
  run waits at the login form ("waitingForLogin" in run) until the login op allows it or not.
  refusals: unknown_mode, unknown_macro, needs_gui, no_pick (detail: the macro), busy (detail: what runs),
            bad_request (detail: the field)

pick     at most 8 keys, each [A-Za-z][A-Za-z0-9]{0,31}, each value a whole number within +-1_000_000 (never a bool).
         The game says what the keys mean; here it is only a shape. It belongs to the run: TakePick hands it over once.
         Only a macro whose manifest entry has a stage_picker takes one, and a macro that needs_gui with a stage_picker
         starts remotely only with one.

run      {"id", "kind": "launch" | "macro", "target", "ignoreLocks", "startedAt", "endedAt": null until it is over}
         A targeted launch adds "account" and "accountVerified": true once the in-game UID matched the slot's.
         "haltedBy" is there only when the manager must not go on with its queue: "user" (the panic button) or
         "login_limit" (the game refuses logins for now).
stop     the manager's Stop: the run ends at once, unless a stretch is open. Then nothing new starts, and the manager
         asks again until busy is null. stopped is false when the open run is not that one.
busy     the uninterruptible stretch still open (Uninterruptible), null between stretches.
hold     past the run time limit: no new stretch starts, the open one ends first; the manager closes the app once busy
         is null. A new run releases it.
follow   the queue goes on with this same game after that run: its end screen is not opened, only reported.
hideReport  that run belongs to a queue, whose reports the manager shows: its report window does not open here.
         One halted here (haltedBy) still opens it: it is the warning.
report   the end reports of that run (ReportCore.RemoteJson), in order: usually one, none for a run that only logs in.
         A run stopped halfway has what it had done until then.
         They do not depend on show_report. Asked for once the run is over; status leaves them out, it is polled.
lastEnd  the last end screen: {"runId": the run it closed or null, "status": "completed" | "error", "action", "at"}.
         It shows only once its end report is done (ReportDone) or nothing runs any more: the game writes the end
         screen before its report, and a manager acting on it at once (sleep, close) cut the report off.

The manager picks the run id, so a run started with the app closed (the --remote-launch / --remote-macro arguments
on the command line) carries one too, and a pick rides there as "--remote-pick typeId=3,stageId=12" after
--remote-macro, and "--remote-ignore-locks" last of all. A run is over when its dispatch returned and no macro runs any more; a run
may write its end screen more than once, so the manager waits for both. Only one run at a time, and none while the
user runs a macro by hand. The launch menu and macros that need someone at the PC never start remotely: the pipe
refuses them, and a command-line run asking for one closes at once as an error.
"""

from __future__ import annotations

import dataclasses
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from automaton_commons.remote import LoginGate, Uninterruptible
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import (
    NAME,
    CheckFlag,
    CheckName,
    CheckPick,
    CheckRequest,
    ParsePick,
    Refused,
)
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

REQUEST_FIELDS = {
    "status": ({"v", "op"}, set()),
    "hold": ({"v", "op"}, set()),
    "stop": ({"v", "op", "runId"}, set()),
    "login": ({"v", "op", "runId", "allowed"}, set()),
    "follow": ({"v", "op", "runId"}, set()),
    "hideReport": ({"v", "op", "runId"}, set()),
    "queueWait": ({"v", "op", "runId", "nextGame"}, {"nextAccount"}),
    "report": ({"v", "op", "runId"}, set()),
    "launch": ({"v", "op", "mode", "runId"}, {"ignoreLocks", "account", "confirmLogin", "waitForUser"}),
    "macro": ({"v", "op", "id", "runId"}, {"pick", "ignoreLocks"}),
}
HALTED_BY_USER = "user"
HALTED_BY_LOGIN_LIMIT = "login_limit"
LAUNCH_ARG = "--remote-launch"
MACRO_ARG = "--remote-macro"
PICK_ARG = "--remote-pick"
ACCOUNT_ARG = "--remote-account"
IGNORE_LOCKS_ARG = "--remote-ignore-locks"
CONFIRM_LOGIN_ARG = "--remote-confirm-login"
WAIT_ARG = "--remote-wait-for-user"
LAUNCH_MENU = "launch_menu"
# the modes that do no task: their report could only be a failed login, which their end status already tells
LOGIN_ONLY_MODES = ("open_game", "log_in")
# the argument counts after the program name: flag + target + run id, and the same + --remote-pick + its value
RUN_ARGS_LENGTH = 3
RUN_WITH_PICK_ARGS_LENGTH = 5


def _Unset(*_args):
    raise RuntimeError("RemoteRuns.Configure was not called")


@dataclass(frozen=True)
class RunStart:
    kind: str
    target: str
    runId: str
    pick: dict | None = None
    ignoreLocks: bool = False
    # why a command-line run may not start (the pipe's checks); it still closes, as an error
    refusal: str = ""
    account: str | None = None
    confirmLogin: bool = False
    waitForUser: bool = False


class RemoteRuns:
    # set by Configure: start a mode / a mode on an account / a macro (blocking, on the calling thread), the known mode keys,
    # the macros as the manifest lists them, whether a macro runs, the (macro label, step) being shown, and what stops
    # every macro (returns at once)
    _launch: Callable[[str], None] = staticmethod(_Unset)
    _launchOnAccount: Callable[[str, str], None] = staticmethod(_Unset)
    _macro: Callable[[str], None] = staticmethod(_Unset)
    _modes: Callable[[], list[str]] = staticmethod(_Unset)
    _macros: Callable[[], list[dict]] = staticmethod(_Unset)
    _userMacro: Callable[[], bool] = staticmethod(_Unset)
    _progress: Callable[[], tuple[str, str]] = staticmethod(_Unset)
    _stopMacros: Callable[[], None] = staticmethod(_Unset)
    _lock = threading.RLock()
    _run: dict | None = None
    # the open run's pick, kept apart from _run: Status hands _run to the manager
    _pick: dict | None = None
    # the run's end reports, kept apart from _run for the same reason
    _reports: list[dict] = []
    # the run the queue follows with another one on this same game (the follow op), "" without one
    _followedRunId = ""
    # the run whose report window stays shut (the hideReport op), "" without one
    _hiddenReportRunId = ""
    _queueWait = None
    # an all accounts run plays another account after this one (AllAccounts)
    accountFollows = False
    # an all accounts run is on, its last account included
    allAccountsRun = False
    _dispatching = False
    _lastEnd: dict | None = None
    # the end screen written but not shown yet: its report is still to come
    _pendingEnd: dict | None = None
    _commandLineTaken = False

    @classmethod
    def Configure(cls, launch, launchOnAccount, macro, modes, macros, userMacro, progress, stopMacros) -> None:
        cls._launch = staticmethod(launch)
        cls._launchOnAccount = staticmethod(launchOnAccount)
        cls._macro = staticmethod(macro)
        cls._modes = staticmethod(modes)
        cls._macros = staticmethod(macros)
        cls._userMacro = staticmethod(userMacro)
        cls._progress = staticmethod(progress)
        cls._stopMacros = staticmethod(stopMacros)

    @classmethod
    def Reset(cls) -> None:
        with cls._lock:
            cls._DismissWait()
            cls._run = None
            cls._pick = None
            cls._reports = []
            cls._followedRunId = ""
            cls._hiddenReportRunId = ""
            cls._dispatching = False
            cls._lastEnd = None
            cls._pendingEnd = None
            cls._commandLineTaken = False
        Uninterruptible.Release()

    @classmethod
    def Handle(cls, request) -> dict:
        try:
            op = CheckRequest(request, REQUEST_FIELDS)
            if op == "status":
                return cls.Status()
            if op == "hold":
                return {"ok": True, "busy": Uninterruptible.Hold()}
            runId = CheckName(request, "runId")
            if op == "stop":
                return cls._Stop(runId)
            if op == "queueWait":
                return cls._WaitForUser(runId, request)
            if op == "report":
                return cls._Reports(runId)
            if op == "login":
                LoginGate.Answer(runId, CheckFlag(request, "allowed"))
                return {"ok": True}
            if op == "follow":
                with cls._lock:
                    cls._followedRunId = runId
                return {"ok": True}
            if op == "hideReport":
                with cls._lock:
                    cls._hiddenReportRunId = runId
                return {"ok": True}
            ignoreLocks = CheckFlag(request, "ignoreLocks")
            if op == "launch":
                mode = cls._KnownMode(CheckName(request, "mode"))
                account = CheckName(request, "account") if "account" in request else None
                start = RunStart("launch", mode, runId, ignoreLocks=ignoreLocks, account=account,
                                 confirmLogin=CheckFlag(request, "confirmLogin"), waitForUser=CheckFlag(request, "waitForUser"))
                if account is None:
                    cls._Start(start, lambda: cls._launch(mode))
                else:
                    AccountLaunch.Check(account, mode)
                    cls._Start(start, lambda: cls._launchOnAccount(account, mode))
            else:
                macroId = CheckName(request, "id")
                pick = CheckPick(request["pick"]) if ("pick" in request) else None
                macroId = cls._RemoteMacro(macroId, pick is not None)
                cls._Start(RunStart("macro", macroId, runId, pick, ignoreLocks), lambda: cls._macro(macroId))
            return {"ok": True, "runId": runId}
        except Refused as refused:
            return {"ok": False, "error": refused.error, "detail": refused.detail}

    @classmethod
    def _WaitForUser(cls, runId: str, request: dict) -> dict:
        from automaton_commons.remote.QueueWait import QueueWait

        CheckName(request, "nextGame")
        if "nextAccount" in request:
            CheckName(request, "nextAccount")
        with cls._lock:
            cls._CloseIfOver()
            if (cls._run is None) or (cls._run["id"] != runId) or cls._RunIsOpen() or ("haltedBy" in cls._run):
                raise Refused("wrong_run", runId)
            if not cls._run.get("waitForUser"):
                raise Refused("not_waiting", runId)
            if cls._queueWait is None:
                cls._queueWait = QueueWait()
            ready = cls._queueWait.Poll()
            if ready:
                cls._DismissWait()
            return {"ok": True, "ready": ready}

    @classmethod
    def _Reports(cls, runId: str) -> dict:
        with cls._lock:
            if (cls._run is None) or (cls._run["id"] != runId):
                raise Refused("wrong_run", runId)
            return {"ok": True, "reports": list(cls._reports)}

    @classmethod
    def _DismissWait(cls) -> None:
        if cls._queueWait is not None:
            cls._queueWait.Cancel()
            cls._queueWait = None
            cls._run.pop("waitForUser", None)

    @classmethod
    def _Stop(cls, runId: str) -> dict:
        with cls._lock:
            cls._CloseIfOver()
            if (cls._queueWait is not None) and (cls._run["id"] == runId):
                cls._DismissWait()
                return {"ok": True, "stopped": True, "busy": None}
            isOpen = cls._RunIsOpen() and (cls._run["id"] == runId)
        busy = Uninterruptible.Busy() if isOpen else None
        if busy is not None:
            Uninterruptible.Hold()
        elif isOpen:
            Logger.Log(f"The manager stopped the remote run {runId}", LogLevel.INFO)
            cls._stopMacros()
        return {"ok": True, "stopped": isOpen, "busy": busy}

    @classmethod
    def Status(cls) -> dict:
        label, step = cls._progress()
        with cls._lock:
            cls._CloseIfOver()
            running = cls._IsActive()
            if not running:
                # a run that ended without its report (an error path) still shows its end screen
                cls._PublishEnd()
            run = None if (cls._run is None) else dict(cls._run)
            if (run is not None) and LoginGate.IsWaiting(run["id"]):
                run["waitingForLogin"] = True
            lastEnd = None if (cls._lastEnd is None) else dict(cls._lastEnd)
        return {"ok": True, "state": "running" if running else "idle", "macro": label, "step": step,
                "run": run, "lastEnd": lastEnd, "busy": Uninterruptible.Busy()}

    # Called whenever the game writes its end screen (FileHelper.WriteEndStatus).
    @classmethod
    def RecordEnd(cls, status: str, action: str) -> None:
        with cls._lock:
            cls._CloseIfOver()
            runId = cls._run["id"] if cls._RunIsOpen() else None
            cls._pendingEnd = {"runId": runId, "status": status, "action": action, "at": time.time()}

    # The open run's end report, for the manager.
    @classmethod
    def RecordReport(cls, report: dict) -> None:
        with cls._lock:
            cls._CloseIfOver()
            if cls._RunIsOpen() and (cls._run["target"] not in LOGIN_ONLY_MODES):
                cls._reports.append(report)

    # Called once the game's end report is done (ReportCore.EndReport): the end screen before it shows now.
    @classmethod
    def ReportDone(cls) -> None:
        with cls._lock:
            cls._PublishEnd()

    @classmethod
    def _PublishEnd(cls) -> None:
        if cls._pendingEnd is not None:
            cls._lastEnd = cls._pendingEnd
            cls._pendingEnd = None

    # The pick the open run came with, once: the game's stage picker takes it, and a later local run never sees it.
    @classmethod
    def TakePick(cls) -> dict | None:
        with cls._lock:
            cls._CloseIfOver()
            pick = cls._pick if cls._RunIsOpen() else None
            cls._pick = None
            return pick

    # The run asked for on the command line, or None; only the first call gets it.
    # The manager's agent starts a closed app with "<exe> --remote-launch <key> <runId>" or "<exe> --remote-macro <id>
    # <runId>", the macro one optionally followed by "--remote-pick typeId=3,stageId=12", either one optionally ending
    # in "--remote-ignore-locks". Anything else after the flag is not a run: the app starts as if launched by hand.
    # A run the pipe would refuse comes back with its refusal set: the caller closes it with RefuseCommandLine.
    @classmethod
    def CommandLineRun(cls) -> RunStart | None:
        with cls._lock:
            if cls._commandLineTaken:
                return None
            cls._commandLineTaken = True
        if not cls.StartedForARun():
            return None
        try:
            start = cls._ParseRunArgs(sys.argv[1:])
        except Refused:
            Logger.Log(f"Ignored a malformed remote run on the command line: {sys.argv[1:]}", LogLevel.WARN)
            return None
        try:
            if start.kind == "launch":
                cls._KnownMode(start.target)
                if start.account is not None:
                    AccountLaunch.Check(start.account, start.target)
            else:
                start = dataclasses.replace(start, target=cls._RemoteMacro(start.target, start.pick is not None))
        except Refused as refused:
            return dataclasses.replace(start, refusal=f"{refused.error}: {refused.detail}")
        return start

    # The app was started for a manager run (well formed or not); unlike CommandLineRun it takes nothing.
    @staticmethod
    def StartedForARun() -> bool:
        return (len(sys.argv) >= 2) and (sys.argv[1].lower() in (LAUNCH_ARG, MACRO_ARG))

    # Closes a command-line run that may not start as an error, so the manager sees it end instead of never begin.
    @classmethod
    def RefuseCommandLine(cls, start: RunStart, reason: str) -> None:
        Logger.Log(f"Remote run {start.runId} ({start.kind} {start.target}) refused: {reason}", LogLevel.WARN)
        cls.RunFromCommandLine(start, lambda: None)

    # The command line without a remote run's flag and its values.
    @staticmethod
    def WithoutRunArgs(args: list[str]) -> list[str]:
        kept = []
        skip = 0
        for arg in args:
            if skip > 0:
                skip -= 1
            elif arg.lower() in (LAUNCH_ARG, MACRO_ARG):
                skip = 2
            elif arg.lower() in (PICK_ARG, ACCOUNT_ARG):
                skip = 1
            elif arg.lower() not in (IGNORE_LOCKS_ARG, CONFIRM_LOGIN_ARG, WAIT_ARG):
                kept.append(arg)
        return kept

    # Runs fn now, on this thread, as the run the command line asked for.
    @classmethod
    def RunFromCommandLine(cls, start: RunStart, fn: Callable[[], None]) -> None:
        with cls._lock:
            cls._Begin(start)
        cls._Dispatch(fn)

    # The targeted run's in-game UID matched its slot's.
    @classmethod
    def MarkAccountVerified(cls) -> None:
        with cls._lock:
            if cls._RunIsOpen() and ("account" in cls._run):
                cls._run["accountVerified"] = True

    # True while a run the manager started is open: its report must not sit above the next game of the queue.
    @classmethod
    def IsRemoteRun(cls) -> bool:
        with cls._lock:
            cls._CloseIfOver()
            return cls._RunIsOpen()

    # True when nobody is there to answer a window: a manager run or an all accounts run.
    @classmethod
    def IsUnattended(cls) -> bool:
        return cls.allAccountsRun or cls.IsRemoteRun()

    # True while something goes on in this same game afterwards, the manager's queue or an all accounts run: an end
    # screen would only be in the way.
    @classmethod
    def IsFollowed(cls) -> bool:
        if cls.accountFollows:
            return True
        with cls._lock:
            cls._CloseIfOver()
            return cls._RunIsOpen() and (cls._run["id"] == cls._followedRunId)

    # True while the open run's report is only for the manager to show.
    @classmethod
    def HidesReport(cls) -> bool:
        with cls._lock:
            cls._CloseIfOver()
            return cls._RunIsOpen() and (cls._run["id"] == cls._hiddenReportRunId) and ("haltedBy" not in cls._run)

    # The open run ends here and so must the manager's queue; without a remote run it does nothing.
    @classmethod
    def MarkHalted(cls, haltedBy: str) -> None:
        with cls._lock:
            cls._CloseIfOver()
            if cls._RunIsOpen() or (cls._queueWait is not None):
                cls._run.setdefault("haltedBy", haltedBy)
                cls._DismissWait()

    @classmethod
    def IsHalted(cls) -> bool:
        with cls._lock:
            return (cls._run is not None) and ("haltedBy" in cls._run)

    # The slot the open run was asked to play on, None without one.
    @classmethod
    def TargetAccount(cls) -> str | None:
        with cls._lock:
            cls._CloseIfOver()
            return cls._run.get("account") if cls._RunIsOpen() else None

    # True while the open run is one the manager started with "Run anyway": LockCore reads every lock as open.
    @classmethod
    def IgnoresLocks(cls) -> bool:
        with cls._lock:
            cls._CloseIfOver()
            return cls._RunIsOpen() and cls._run["ignoreLocks"]

    @staticmethod
    def _ParseRunArgs(args: list[str]) -> RunStart:
        kind = "launch" if (args[0].lower() == LAUNCH_ARG) else "macro"
        ignoreLocks = args[-1].lower() == IGNORE_LOCKS_ARG
        if ignoreLocks:
            args = args[:-1]
        waitForUser = (kind == "launch") and (args[-1].lower() == WAIT_ARG)
        if waitForUser:
            args = args[:-1]
        confirmLogin = args[-1].lower() == CONFIRM_LOGIN_ARG
        if confirmLogin:
            args = args[:-1]
        if len(args) not in (RUN_ARGS_LENGTH, RUN_WITH_PICK_ARGS_LENGTH):
            raise Refused("bad_request", "arguments")
        if not (NAME.fullmatch(args[1]) and NAME.fullmatch(args[2])):
            raise Refused("bad_request", "arguments")
        pick = None
        if len(args) == RUN_WITH_PICK_ARGS_LENGTH:
            if (kind == "launch") and (args[3].lower() == ACCOUNT_ARG):
                return RunStart(kind, args[1], args[2], ignoreLocks=ignoreLocks, account=args[4],
                                confirmLogin=confirmLogin, waitForUser=waitForUser)
            if (kind != "macro") or (args[3].lower() != PICK_ARG):
                raise Refused("bad_request", "arguments")
            pick = ParsePick(args[4])
        return RunStart(kind, args[1], args[2], pick, ignoreLocks, waitForUser=waitForUser)

    @classmethod
    def _KnownMode(cls, mode: str) -> str:
        if (mode == LAUNCH_MENU) or (mode not in cls._modes()):
            raise Refused("unknown_mode", mode)
        return mode

    # A macro that needs someone at the PC starts only when it has a stage picker and the request carries the pick.
    @classmethod
    def _RemoteMacro(cls, macroId: str, hasPick: bool) -> str:
        for macro in cls._macros():
            if macro["id"].lower() == macroId.lower():
                hasPicker = bool(macro.get("stage_picker"))
                if hasPick and (not hasPicker):
                    raise Refused("no_pick", macroId)
                if macro.get("needs_gui") and (not (hasPicker and hasPick)):
                    raise Refused("needs_gui", macroId)
                return macro["id"]
        raise Refused("unknown_macro", macroId)

    @classmethod
    def _Start(cls, start: RunStart, fn: Callable[[], None]) -> None:
        with cls._lock:
            cls._CloseIfOver()
            if cls._IsActive():
                raise Refused("busy", cls._run["target"] if cls._RunIsOpen() else "a macro")
            cls._Begin(start)
        threading.Thread(target=cls._Dispatch, args=(fn,), name=f"remote-{start.kind}", daemon=True).start()

    @classmethod
    def _Begin(cls, start: RunStart) -> None:
        cls._DismissWait()
        cls._run = {"id": start.runId, "kind": start.kind, "target": start.target, "ignoreLocks": start.ignoreLocks,
                    "startedAt": time.time(), "endedAt": None}
        if start.waitForUser:
            # A short run can reach EndScreen before Manager's first status poll.
            cls._followedRunId = start.runId
            cls._run["waitForUser"] = True
        if start.account is not None:
            cls._run["account"] = start.account
            cls._run["accountVerified"] = False
        cls._pick = start.pick
        cls._reports = []
        cls._dispatching = True
        LoginGate.Arm(start.runId if start.confirmLogin else "")
        Uninterruptible.Release()
        Logger.Log(f"Remote run {start.runId}: {start.kind} {start.target}"
                   + (", locks ignored" if start.ignoreLocks else ""), LogLevel.INFO)

    @classmethod
    def _Dispatch(cls, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as error:
            Logger.LogException(error)
        finally:
            with cls._lock:
                cls._dispatching = False

    @classmethod
    def _IsActive(cls) -> bool:
        return cls._dispatching or cls._userMacro()

    @classmethod
    def _RunIsOpen(cls) -> bool:
        return (cls._run is not None) and (cls._run["endedAt"] is None)

    @classmethod
    def _CloseIfOver(cls) -> None:
        if cls._RunIsOpen() and (not cls._IsActive()):
            cls._run["endedAt"] = time.time()
            Logger.Log(f"Remote run {cls._run['id']} is over", LogLevel.INFO)
            cls._EndIfSilent()

    # Every run ends with an end screen. One that finished without its own is closed as an error, so the manager
    # sees a failed run instead of an app that died; the warning names the path that forgot it.
    @classmethod
    def _EndIfSilent(cls) -> None:
        runId = cls._run["id"]
        for end in (cls._pendingEnd, cls._lastEnd):
            if (end is not None) and (end["runId"] == runId):
                return
        Logger.Log(f"Remote run {runId} ({cls._run['kind']} {cls._run['target']}) ended without an end screen,"
                   " closing it as an error", LogLevel.WARN)
        cls._pendingEnd = {"runId": runId, "status": "error", "action": "", "at": time.time()}
