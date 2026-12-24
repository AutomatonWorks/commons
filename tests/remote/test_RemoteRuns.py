import sys
import threading
import uuid

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import PICK, Launch, Macro  # noqa: E402

PICK_ARG = "typeId=3,stageId=12,amount=160,espresso=0"

from automaton_commons.remote import RemoteApi, RemotePipe, Uninterruptible  # noqa: E402
from automaton_commons.remote.RemoteRuns import RemoteRuns, RunStart  # noqa: E402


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

    RemoteRuns.RecordEnd("completed", "")
    runs.release.set()
    runs.WaitIdle()

    over = RemoteRuns.Status()
    assert over["run"]["endedAt"] is not None
    assert (over["lastEnd"]["runId"], over["lastEnd"]["status"]) == ("run-7", "completed")
    assert runs.started == [("launch", "dailies")]


def test_ARunThatEndsWithoutAnEndScreenIsClosedAsAnError(runs):
    Launch("open_game", "run-8")
    runs.WaitIdle()
    lastEnd = RemoteRuns.Status()["lastEnd"]
    assert (lastEnd["runId"], lastEnd["status"]) == ("run-8", "error")


def test_AnEndScreenAlreadyWrittenIsNeverReplaced(runs):
    runs.release = threading.Event()
    Launch("dailies", "run-9")
    RemoteRuns.RecordEnd("completed", "")
    runs.release.set()
    runs.WaitIdle()
    lastEnd = RemoteRuns.Status()["lastEnd"]
    assert (lastEnd["runId"], lastEnd["status"]) == ("run-9", "completed")


def _Stop(runId: str = "run-1") -> dict:
    return RemoteApi.Handle({"v": 1, "op": "stop", "runId": runId})


def test_TheManagersStopEndsItsRunAndOnlyIts(runs):
    runs.release = threading.Event()
    Launch("dailies")
    assert _Stop("another-run") == {"ok": True, "stopped": False, "busy": None}
    assert runs.stops == 0
    assert _Stop() == {"ok": True, "stopped": True, "busy": None}
    runs.WaitIdle()
    assert runs.stops == 1
    assert "haltedBy" not in RemoteRuns.Status()["run"]


def test_AStopWaitsForTheFightItFinds(runs):
    runs.release = threading.Event()
    Launch("dailies")
    with Uninterruptible.Uninterruptible("Combat"):
        assert _Stop() == {"ok": True, "stopped": True, "busy": "Combat"}
        assert runs.stops == 0
        assert Uninterruptible.IsHeld()
    assert _Stop() == {"ok": True, "stopped": True, "busy": None}
    assert runs.stops == 1


def test_AHaltedRunSaysWhoHaltedItAndTheNextOneStartsClean(runs):
    runs.release = threading.Event()
    Launch("dailies")
    RemoteRuns.MarkHalted("login_limit")
    RemoteRuns.MarkHalted("user")
    assert RemoteRuns.IsHalted()
    runs.release.set()
    runs.WaitIdle()
    assert RemoteRuns.Status()["run"]["haltedBy"] == "login_limit"
    Launch("dailies", "run-2")
    runs.WaitIdle()
    assert not RemoteRuns.IsHalted()


def test_HaltingWithoutARunDoesNothing(runs):
    RemoteRuns.MarkHalted("user")
    assert RemoteRuns.Status()["run"] is None


def test_AMacroIdIsMatchedLikeTheMenuDoes(runs):
    assert Macro("CLAIM", "run-2")["ok"] is True
    runs.WaitIdle()
    assert runs.started == [("macro", "claim")]


def test_TheRunStaysActiveWhileItsMacroRuns(runs):
    runs.userMacro = True
    RemoteRuns.RunFromCommandLine(RunStart("launch", "dailies", "run-3"), lambda: None)
    assert RemoteRuns.Status()["state"] == "running"
    runs.userMacro = False
    assert RemoteRuns.Status()["state"] == "idle"


def test_AnEndScreenOutsideARemoteRunHasNoRunId(runs):
    RemoteRuns.RecordEnd("error", "close")
    assert RemoteRuns.Status()["lastEnd"]["runId"] is None
    assert RemoteRuns.Status()["lastEnd"]["action"] == "close"


def test_AnEndScreenShowsOnlyOnceItsReportIsDone(runs):
    runs.userMacro = True
    RemoteRuns.RecordEnd("completed", "")
    assert RemoteRuns.Status()["lastEnd"] is None
    RemoteRuns.ReportDone()
    assert RemoteRuns.Status()["lastEnd"]["status"] == "completed"


def test_AnEndScreenWithoutAReportShowsOnceNothingRuns(runs):
    runs.userMacro = True
    RemoteRuns.RecordEnd("error", "")
    assert RemoteRuns.Status()["lastEnd"] is None
    runs.userMacro = False
    assert RemoteRuns.Status()["lastEnd"]["status"] == "error"


@pytest.mark.parametrize(("argv", "expected"), [
    (["app.exe", "--remote-launch", "dailies", "run-1"], RunStart("launch", "dailies", "run-1")),
    (["app.exe", "--Remote-Macro", "claim", "run-1"], RunStart("macro", "claim", "run-1")),
    (["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick", PICK_ARG], RunStart("macro", "farm", "run-1", PICK)),
    (["app.exe", "--remote-macro", "farm", "run-1", "--Remote-Pick", "typeId=-1"],
     RunStart("macro", "farm", "run-1", {"typeId": -1})),
    (["app.exe", "--remote-launch", "dailies", "run-1", "--remote-ignore-locks"],
     RunStart("launch", "dailies", "run-1", None, True)),
    (["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick", PICK_ARG, "--Remote-Ignore-Locks"],
     RunStart("macro", "farm", "run-1", PICK, True)),
    (["app.exe", "--remote-macro", "farm", "run-1", "--remote-ignore-locks", "--remote-pick", PICK_ARG], None),
    (["app.exe", "--remote-launch", "dailies"], None),
    (["app.exe", "--remote-launch", "a b", "run-1"], None),
    (["app.exe"], None),
])
def test_TheCommandLineRunIsReadOnce(runs, monkeypatch, argv, expected):
    monkeypatch.setattr(sys, "argv", argv)
    assert RemoteRuns.CommandLineRun() == expected
    assert RemoteRuns.CommandLineRun() is None


@pytest.mark.parametrize(("args", "expected"), [
    (["main.py", "--remote-launch", "dailies", "run-1", "--other"], ["main.py", "--other"]),
    (["main.py", "--remote-macro", "farm", "run-1", "--remote-pick", PICK_ARG, "--other"], ["main.py", "--other"]),
    (["main.py", "--other", "--remote-pick", PICK_ARG], ["main.py", "--other"]),
    (["main.py", "--remote-launch", "dailies", "run-1", "--remote-ignore-locks", "--other"], ["main.py", "--other"]),
    (["main.py", "--other"], ["main.py", "--other"]),
])
def test_ARestartDropsTheRemoteRunFromTheCommandLine(args, expected):
    assert RemoteRuns.WithoutRunArgs(args) == expected


def test_ARunAnywayIgnoresTheLocksUntilItEnds(runs):
    runs.release = threading.Event()
    assert Launch("dailies", "run-8", ignoreLocks=True)["ok"] is True
    assert RemoteRuns.IgnoresLocks()
    assert RemoteRuns.Status()["run"]["ignoreLocks"] is True
    runs.release.set()
    runs.WaitIdle()
    assert not RemoteRuns.IgnoresLocks()


def test_ARunKeepsTheLocksByDefault(runs):
    runs.release = threading.Event()
    assert Macro("claim", "run-9")["ok"] is True
    assert not RemoteRuns.IgnoresLocks()


def test_ACommandLineRunAnywayIgnoresTheLocks(runs):
    seen = []
    RemoteRuns.RunFromCommandLine(RunStart("macro", "claim", "run-10", None, True),
                                  lambda: seen.append(RemoteRuns.IgnoresLocks()))
    assert seen == [True]


@pytest.mark.parametrize("flag", [1, "true", None])
def test_IgnoreLocksIsOnlyEverABoolean(runs, flag):
    assert Launch("dailies", "run-11", ignoreLocks=flag) == {"ok": False, "error": "bad_request", "detail": "ignoreLocks"}


def test_APickIsTakenOnceByTheMacroItCameWith(runs):
    runs.release = threading.Event()
    assert Macro("farm", "run-4", pick=PICK)["ok"] is True
    assert "pick" not in RemoteRuns.Status()["run"]
    assert RemoteRuns.TakePick() == PICK
    assert RemoteRuns.TakePick() is None


def test_ARunWithoutAPickHasNothingToTake(runs):
    runs.release = threading.Event()
    assert Macro("claim", "run-4")["ok"] is True
    assert RemoteRuns.TakePick() is None


def test_ThereIsNoPickOutsideARun(runs):
    assert RemoteRuns.TakePick() is None


def test_AnUntakenPickNeverReachesTheNextRun(runs):
    assert Macro("energy", "run-4", pick=PICK)["ok"] is True
    runs.WaitIdle()
    assert RemoteRuns.TakePick() is None
    assert Macro("energy", "run-5")["ok"] is True
    runs.WaitIdle()
    assert RemoteRuns.TakePick() is None


def test_AGuiMacroWithAStagePickerStartsWithItsPick(runs):
    assert Macro("farm", pick=PICK) == {"ok": True, "runId": "run-1"}
    runs.WaitIdle()
    assert runs.started == [("macro", "farm")]


def test_AStagePickerMacroThatNeedsNoGuiStartsWithoutAPick(runs):
    assert Macro("energy")["ok"] is True
    runs.WaitIdle()
    assert runs.started == [("macro", "energy")]


def test_ThePickTravelsWithACommandLineRun(runs):
    RemoteRuns.RunFromCommandLine(RunStart("macro", "farm", "run-6", PICK), lambda: runs.picks.append(RemoteRuns.TakePick()))
    assert runs.picks == [PICK]
    assert RemoteRuns.TakePick() is None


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
