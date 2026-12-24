"""A targeted run started with confirmLogin asks the manager before it logs its account in: with every account logged
out, the manager can prepare that account's connection. One answer covers the whole run."""

from __future__ import annotations

import threading

from automaton_commons.remote.RemoteProtocol import Refused
from yorha import Checkpoint, Sleep, TickCount

ANSWER_MS = 180000
POLL_MS = 100

_lock = threading.Lock()
_runId = ""
_waiting = False
_allowed: bool | None = None


def Arm(runId: str) -> None:
    """For the run that starts now; "" when it needs no answer."""
    global _runId, _waiting, _allowed
    with _lock:
        _runId, _waiting, _allowed = runId, False, None


def IsWaiting(runId: str) -> bool:
    with _lock:
        return _waiting and (_runId == runId)


def Answer(runId: str, allowed: bool) -> None:
    global _allowed
    with _lock:
        if _waiting and (_runId == runId):
            _allowed = allowed


def Pass() -> None:
    """Returns once the login may go on; raises Refused when the manager says no or never answers."""
    global _waiting
    with _lock:
        if (_runId == "") or (_allowed is True):
            return
        _waiting = True
    try:
        deadline = TickCount() + ANSWER_MS
        while (_allowed is None) and (TickCount() < deadline):
            Checkpoint()
            Sleep(POLL_MS)
    finally:
        with _lock:
            _waiting = False
    if _allowed is not True:
        raise Refused("login_not_allowed")
