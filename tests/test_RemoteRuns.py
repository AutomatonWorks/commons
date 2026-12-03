import sys
import threading
import uuid

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch, Macro  # noqa: E402

from automaton_commons.remote import RemoteApi, RemotePipe  # noqa: E402
from automaton_commons.remote.RemoteRuns import RemoteRuns  # noqa: E402


def test_IdleBeforeAnything(runs):
    status = RemoteApi.Handle({"v": 1, "op": "status"})
    assert (status["ok"], status["state"], status["run"], status["lastEnd"]) == (True, "idle", None, None)


def test_ALaunchRunsTheModeAndIsWatchedUntilItEnds(runs):
    runs.release = threading.Event()
    assert Launch("dailies", "run-7") == {"ok": True, "runId": "run-7"}

    running = RemoteRuns.Status()
    assert running["state"] == "running"
    assert (running["run"]["id"], running["run"]["kind"], running["run"]["target"]) == ("run-7", "launch", "dailies")
    assert running["run"]["endedAt"] is None
    assert RemoteRuns.IsRemoteRun()

    RemoteRuns.RecordEnd("completed", "")
    runs.release.set()
    runs.WaitIdle()

    over = RemoteRuns.Status()
    assert over["run"]["endedAt"] is not None
    assert (over["lastEnd"]["runId"], over["lastEnd"]["status"]) == ("run-7", "completed")
    assert not RemoteRuns.IsRemoteRun()
    assert runs.started == [("launch", "dailies")]


def test_AMacroIdIsMatchedLikeTheMenuDoes(runs):
    assert Macro("CLAIM", "run-2")["ok"] is True
    runs.WaitIdle()
    assert runs.started == [("macro", "claim")]


def test_TheRunStaysActiveWhileItsMacroRuns(runs):
    runs.userMacro = True
    RemoteRuns.RunFromCommandLine("launch", "dailies", "run-3", lambda: None)
    assert RemoteRuns.Status()["state"] == "running"
    runs.userMacro = False
    assert RemoteRuns.Status()["state"] == "idle"


def test_AnEndScreenOutsideARemoteRunHasNoRunId(runs):
    RemoteRuns.RecordEnd("error", "close")
    assert RemoteRuns.Status()["lastEnd"]["runId"] is None
    assert RemoteRuns.Status()["lastEnd"]["action"] == "close"


@pytest.mark.parametrize(("argv", "expected"), [
    (["app.exe", "--remote-launch", "dailies", "run-1"], ("launch", "dailies", "run-1")),
    (["app.exe", "--Remote-Macro", "claim", "run-1"], ("macro", "claim", "run-1")),
    (["app.exe", "--remote-launch", "dailies"], None),
    (["app.exe", "--remote-launch", "a b", "run-1"], None),
    (["app.exe"], None),
])
def test_TheCommandLineRunIsReadOnce(runs, monkeypatch, argv, expected):
    monkeypatch.setattr(sys, "argv", argv)
    assert RemoteRuns.CommandLineRun() == expected
    assert RemoteRuns.CommandLineRun() is None


def test_ARestartDropsTheRemoteRunFromTheCommandLine():
    args = ["main.py", "--remote-launch", "dailies", "run-1", "--other"]
    assert RemoteRuns.WithoutRunArgs(args) == ["main.py", "--other"]


def test_ThePipeAnswersRunOps(runs, monkeypatch):
    name = rf"\\.\pipe\AutomatonWorks.Test-{uuid.uuid4().hex}.remote"
    server = RemotePipe.RemotePipeServer(name, RemoteApi.Handle)
    server.Start()
    try:
        assert RemotePipe.SendRequest(name, {"v": 1, "op": "launch", "mode": "open_game", "runId": "p1"}) == \
            {"ok": True, "runId": "p1"}
        runs.WaitIdle()
        assert RemotePipe.SendRequest(name, {"v": 1, "op": "status"})["run"]["target"] == "open_game"
    finally:
        server.Stop()
