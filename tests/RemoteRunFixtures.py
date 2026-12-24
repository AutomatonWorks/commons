"""A fake game's launch modes and macros for the remote runs tests: what started is recorded instead of run."""

from __future__ import annotations

import threading
import time

import pytest

from automaton_commons.remote import RemoteApi
from automaton_commons.remote.RemoteRuns import RemoteRuns

MODES = ["launch_menu", "open_game", "dailies"]
MACROS = [
    {"id": "claim", "label": "Claim", "section": "Daily", "needs_gui": False, "stage_picker": None},
    {"id": "fishing", "label": "Fishing", "section": "Fun", "needs_gui": True, "stage_picker": None},
    {"id": "farm", "label": "Farm", "section": "Farm", "needs_gui": True, "stage_picker": "combat"},
    {"id": "energy", "label": "Energy", "section": "Daily", "needs_gui": False, "stage_picker": "interactive"},
]
PICK = {"typeId": 3, "stageId": 12, "amount": 160, "espresso": 0}


class FakeRuns:
    def __init__(self) -> None:
        self.started: list[tuple[str, str]] = []
        # set to an Event to keep a started run going until it is set
        self.release: threading.Event | None = None
        # true while the user runs a macro by hand (MacroStack outside the remote runs)
        self.userMacro = False
        # what RemoteRuns.TakePick gave the runs that asked for it
        self.picks: list[dict | None] = []
        self.stops = 0

    def _Run(self, kind: str, target: str) -> None:
        self.started.append((kind, target))
        if self.release is not None:
            self.release.wait(5)

    def Launch(self, mode: str) -> None:
        self._Run("launch", mode)

    def LaunchOnAccount(self, account: str, mode: str) -> None:
        self._Run(f"launch on {account}", mode)

    def StopMacros(self) -> None:
        self.stops += 1
        if self.release is not None:
            self.release.set()

    def Macro(self, id_: str) -> None:
        self._Run("macro", id_)

    def WaitIdle(self) -> None:
        deadline = time.monotonic() + 5
        while RemoteRuns.Status()["state"] != "idle":
            assert time.monotonic() < deadline, "the run never ended"
            time.sleep(0.01)


@pytest.fixture
def runs(host):  # host: the app identity the run log lines need
    fake = FakeRuns()
    RemoteRuns.Configure(
        launch=fake.Launch, launchOnAccount=fake.LaunchOnAccount, macro=fake.Macro, modes=lambda: MODES, macros=lambda: MACROS,
        userMacro=lambda: fake.userMacro, progress=lambda: ("", ""), stopMacros=fake.StopMacros,
    )
    RemoteRuns.Reset()
    yield fake
    fake.userMacro = False
    if fake.release is not None:
        fake.release.set()
    fake.WaitIdle()
    RemoteRuns.Reset()


def Launch(mode: str, runId: str = "run-1", **extra) -> dict:
    return RemoteApi.Handle({"v": 1, "op": "launch", "mode": mode, "runId": runId, **extra})


def Macro(id_: str, runId: str = "run-1", **extra) -> dict:
    return RemoteApi.Handle({"v": 1, "op": "macro", "id": id_, "runId": runId, **extra})
