"""RemoteApi: everything the manager's agent may ask the app, behind one pipe (RemotePipe) and one CLI (RemoteCli).

Settings ops (accounts, schema, read, write) go to RemoteSettings, run ops (status, launch, macro) to RemoteRuns.
The pipe of the running app answers all of them. The one-shot CLI, with the app closed, answers only the settings:
it never starts a run (the agent starts a closed app with --remote-launch / --remote-macro instead).
"""

from __future__ import annotations

import atexit
from collections.abc import Callable

from automaton_commons.remote import RemotePipe
from automaton_commons.remote.RemoteProtocol import PROTOCOL_VERSION, Refusal
from automaton_commons.remote.RemoteRuns import REQUEST_FIELDS as RUN_FIELDS
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.remote.RemoteSettings import REQUEST_FIELDS as SETTINGS_FIELDS
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.utils import FileHelper as FileHelperModule
from automaton_commons.utils.Logger import Logger, LogLevel

_server: RemotePipe.RemotePipeServer | None = None


def Ops() -> list[str]:
    return [*SETTINGS_FIELDS, *RUN_FIELDS]


def _Op(request) -> object:
    return request.get("op") if isinstance(request, dict) else None


def Handle(request) -> dict:
    if _Op(request) in RUN_FIELDS:
        return RemoteRuns.Handle(request)
    return RemoteSettings.Handle(request)


def HandleClosed(request) -> dict:
    op = _Op(request)
    if op in RUN_FIELDS:
        return Refusal("not_running", op)
    return RemoteSettings.Handle(request)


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
