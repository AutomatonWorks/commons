"""RemoteRuns: the runs the manager starts and watches on the running app, through the remote pipe.

  {"v": 1, "op": "status"}                                -> {"ok": true, "state": "idle" | "running",
                                                              "macro": "...", "step": "...", "run": {...} | null,
                                                              "lastEnd": {...} | null}
  {"v": 1, "op": "launch", "mode": <key>, "runId": <id>}  -> {"ok": true, "runId": <id>}
  {"v": 1, "op": "macro", "id": <id>, "runId": <id>}      -> {"ok": true, "runId": <id>}
  refusals: unknown_mode, unknown_macro, needs_gui, busy (detail: what runs), bad_request

run      {"id", "kind": "launch" | "macro", "target", "startedAt", "endedAt": null until it is over}
lastEnd  the last end screen: {"runId": the run it closed or null, "status": "completed" | "error", "action", "at"}

The manager picks the run id, so a run started with the app closed (the --remote-launch / --remote-macro arguments
on the command line) carries one too. A run is over when its dispatch returned and no macro runs any more; a run
may write its end screen more than once, so the manager waits for both. Only one run at a time, and none while the
user runs a macro by hand. The launch menu and macros that need someone at the PC never start remotely.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable

from automaton_commons.remote.RemoteProtocol import NAME, CheckName, CheckRequest, Refused
from automaton_commons.utils.Logger import Logger, LogLevel

REQUEST_FIELDS = {
    "status": ({"v", "op"}, set()),
    "launch": ({"v", "op", "mode", "runId"}, set()),
    "macro": ({"v", "op", "id", "runId"}, set()),
}
LAUNCH_ARG = "--remote-launch"
MACRO_ARG = "--remote-macro"
LAUNCH_MENU = "launch_menu"


def _Unset(*_args):
    raise RuntimeError("RemoteRuns.Configure was not called")


class RemoteRuns:
    # set by Configure: start a mode / a macro (blocking, on the calling thread), the known mode keys,
    # the macros as the manifest lists them, whether a macro runs, and the (macro label, step) being shown
    _launch: Callable[[str], None] = staticmethod(_Unset)
    _macro: Callable[[str], None] = staticmethod(_Unset)
    _modes: Callable[[], list[str]] = staticmethod(_Unset)
    _macros: Callable[[], list[dict]] = staticmethod(_Unset)
    _userMacro: Callable[[], bool] = staticmethod(_Unset)
    _progress: Callable[[], tuple[str, str]] = staticmethod(_Unset)
    _lock = threading.RLock()
    _run: dict | None = None
    _dispatching = False
    _lastEnd: dict | None = None
    _commandLineTaken = False

    @classmethod
    def Configure(cls, launch, macro, modes, macros, userMacro, progress) -> None:
        cls._launch = staticmethod(launch)
        cls._macro = staticmethod(macro)
        cls._modes = staticmethod(modes)
        cls._macros = staticmethod(macros)
        cls._userMacro = staticmethod(userMacro)
        cls._progress = staticmethod(progress)

    @classmethod
    def Reset(cls) -> None:
        with cls._lock:
            cls._run = None
            cls._dispatching = False
            cls._lastEnd = None
            cls._commandLineTaken = False

    @classmethod
    def Handle(cls, request) -> dict:
        try:
            op = CheckRequest(request, REQUEST_FIELDS)
            if op == "status":
                return cls.Status()
            runId = CheckName(request, "runId")
            if op == "launch":
                mode = cls._KnownMode(CheckName(request, "mode"))
                cls._Start("launch", mode, runId, lambda: cls._launch(mode))
            else:
                macroId = cls._RemoteMacro(CheckName(request, "id"))
                cls._Start("macro", macroId, runId, lambda: cls._macro(macroId))
            return {"ok": True, "runId": runId}
        except Refused as refused:
            return {"ok": False, "error": refused.error, "detail": refused.detail}

    @classmethod
    def Status(cls) -> dict:
        label, step = cls._progress()
        with cls._lock:
            cls._CloseIfOver()
            running = cls._IsActive()
            run = None if (cls._run is None) else dict(cls._run)
            lastEnd = None if (cls._lastEnd is None) else dict(cls._lastEnd)
        return {"ok": True, "state": "running" if running else "idle", "macro": label, "step": step,
                "run": run, "lastEnd": lastEnd}

    # Called whenever the game writes its end screen (FileHelper.WriteEndStatus).
    @classmethod
    def RecordEnd(cls, status: str, action: str) -> None:
        with cls._lock:
            cls._CloseIfOver()
            runId = cls._run["id"] if cls._RunIsOpen() else None
            cls._lastEnd = {"runId": runId, "status": status, "action": action, "at": time.time()}

    # True while a run the manager started is going: the game's report stays closed, nobody is at the PC.
    @classmethod
    def IsRemoteRun(cls) -> bool:
        with cls._lock:
            cls._CloseIfOver()
            return cls._RunIsOpen()

    # The run asked for on the command line, (kind, target, runId) or None; only the first call gets it. The
    # manager's agent starts a closed app with "<exe> --remote-launch <key> <runId>" or "<exe> --remote-macro <id>
    # <runId>". Anything else after the flag is not a run: the app starts as if launched by hand.
    @classmethod
    def CommandLineRun(cls) -> tuple[str, str, str] | None:
        with cls._lock:
            if cls._commandLineTaken:
                return None
            cls._commandLineTaken = True
        if (len(sys.argv) != 4) or (sys.argv[1].lower() not in (LAUNCH_ARG, MACRO_ARG)):
            return None
        if not (NAME.fullmatch(sys.argv[2]) and NAME.fullmatch(sys.argv[3])):
            Logger.Log(f"Ignored a malformed remote run on the command line: {sys.argv[1:]}", LogLevel.WARN)
            return None
        kind = "launch" if (sys.argv[1].lower() == LAUNCH_ARG) else "macro"
        return kind, sys.argv[2], sys.argv[3]

    # The command line without a remote run's flag and its two values.
    @staticmethod
    def WithoutRunArgs(args: list[str]) -> list[str]:
        kept = []
        skip = 0
        for arg in args:
            if skip > 0:
                skip -= 1
            elif arg.lower() in (LAUNCH_ARG, MACRO_ARG):
                skip = 2
            else:
                kept.append(arg)
        return kept

    # Runs fn now, on this thread, as the run the command line asked for.
    @classmethod
    def RunFromCommandLine(cls, kind: str, target: str, runId: str, fn: Callable[[], None]) -> None:
        with cls._lock:
            cls._Begin(kind, target, runId)
        cls._Dispatch(fn)

    @classmethod
    def _KnownMode(cls, mode: str) -> str:
        if (mode == LAUNCH_MENU) or (mode not in cls._modes()):
            raise Refused("unknown_mode", mode)
        return mode

    @classmethod
    def _RemoteMacro(cls, macroId: str) -> str:
        for macro in cls._macros():
            if macro["id"].lower() == macroId.lower():
                if macro.get("needs_gui"):
                    raise Refused("needs_gui", macroId)
                return macro["id"]
        raise Refused("unknown_macro", macroId)

    @classmethod
    def _Start(cls, kind: str, target: str, runId: str, fn: Callable[[], None]) -> None:
        with cls._lock:
            cls._CloseIfOver()
            if cls._IsActive():
                raise Refused("busy", cls._run["target"] if cls._RunIsOpen() else "a macro")
            cls._Begin(kind, target, runId)
        threading.Thread(target=cls._Dispatch, args=(fn,), name=f"remote-{kind}", daemon=True).start()

    @classmethod
    def _Begin(cls, kind: str, target: str, runId: str) -> None:
        cls._run = {"id": runId, "kind": kind, "target": target, "startedAt": time.time(), "endedAt": None}
        cls._dispatching = True
        Logger.Log(f"Remote run {runId}: {kind} {target}", LogLevel.INFO)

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
