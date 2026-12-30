"""RemoteApi: everything the manager's agent may ask the app, behind one pipe (RemotePipe) and one CLI (RemoteCli).

Settings ops (accounts, schema, read, write) go to RemoteSettings, the locks op to RemoteLocks, run ops (status,
launch, macro) to RemoteRuns. The pipe of the running app answers all of them. The one-shot CLI, with the app closed,
answers the settings and the locks: it never starts a run (the agent starts a closed app with --remote-launch /
--remote-macro instead).
"""

from __future__ import annotations

import atexit
from collections.abc import Callable

from automaton_commons.remote import RemoteLocks, RemotePipe
from automaton_commons.remote.RemoteProtocol import PROTOCOL_VERSION, Refusal
from automaton_commons.remote.RemoteRuns import REQUEST_FIELDS as RUN_FIELDS
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.remote.RemoteSettings import REQUEST_FIELDS as SETTINGS_FIELDS
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper as FileHelperModule

_server: RemotePipe.RemotePipeServer | None = None
canVerifyOverworld = True


def Ops() -> list[str]:
    ops = [*SETTINGS_FIELDS, *RemoteLocks.REQUEST_FIELDS, *RUN_FIELDS]
    if not canVerifyOverworld:
        ops.remove("queueWait")
    return ops


def _Op(request) -> object:
    return request.get("op") if isinstance(request, dict) else None


def Handle(request) -> dict:
    op = _Op(request)
    if op in RUN_FIELDS:
        return RemoteRuns.Handle(request)
    if op in RemoteLocks.REQUEST_FIELDS:
        return RemoteLocks.Handle(request)
    return RemoteSettings.Handle(request)


def HandleClosed(request) -> dict:
    op = _Op(request)
    if op in RUN_FIELDS:
        return Refusal("not_running", op)
    return Handle(request)


# What the manifest tells the manager about this API.
def ManifestJson() -> dict:
    return {"protocol": PROTOCOL_VERSION, "pipe": RemotePipe.PipeName(FileHelperModule.App.name), "ops": Ops()}


# The running app answers on its pipe; settings held for a running macro are written at exit too.
def Serve(isBusy: Callable[[], bool]) -> None:
    global _server
    RemoteSettings.isBusy = staticmethod(isBusy)
    atexit.register(RemoteSettings.FlushPending)
    server = RemotePipe.RemotePipeServer(RemotePipe.PipeName(FileHelperModule.App.name), Handle)
    try:
        server.Start()
    except OSError as error:
        Logger.Log(f"Remote API: no pipe, the manager cannot reach this app ({error})", LogLevel.ERROR)
        return
    _server = server
