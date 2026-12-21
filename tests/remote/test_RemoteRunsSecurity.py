"""What the manager must never be able to do through the remote runs: written before the code."""

import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import PICK, Launch, Macro  # noqa: E402

from automaton_commons.remote import RemoteApi  # noqa: E402
from automaton_commons.remote.RemoteRuns import RemoteRuns


def test_AModeTheGameDoesNotHaveIsRefusedAndNothingStarts(runs):
    assert Launch("format_disk") == {"ok": False, "error": "unknown_mode", "detail": "format_disk"}
    assert runs.started == []


def test_TheLaunchMenuIsNeverOpenedRemotely(runs):
    assert Launch("launch_menu") == {"ok": False, "error": "unknown_mode", "detail": "launch_menu"}
    assert runs.started == []


def test_AMacroTheMenuDoesNotHaveIsRefused(runs):
    assert Macro("rm_rf") == {"ok": False, "error": "unknown_macro", "detail": "rm_rf"}
    assert runs.started == []


def test_AMacroThatNeedsSomeoneAtThePcIsRefused(runs):
    assert Macro("fishing") == {"ok": False, "error": "needs_gui", "detail": "fishing"}
    assert runs.started == []


def test_NothingStartsWhileAnotherRunIsActive(runs):
    runs.release = threading.Event()
    assert Launch("dailies", "run-1")["ok"] is True
    try:
        assert Launch("dailies", "run-2") == {"ok": False, "error": "busy", "detail": "dailies"}
        assert Macro("claim", "run-3") == {"ok": False, "error": "busy", "detail": "dailies"}
    finally:
        runs.release.set()
    runs.WaitIdle()
    assert runs.started == [("launch", "dailies")]


def test_NothingStartsWhileTheUserRunsAMacroByHand(runs):
    runs.userMacro = True
    assert Macro("claim") == {"ok": False, "error": "busy", "detail": "a macro"}
    assert runs.started == []


@pytest.mark.parametrize("request_", [
    {"v": 1, "op": "launch", "mode": "dailies", "runId": "r1", "path": "C:/x.exe"},
    {"v": 1, "op": "launch", "mode": "dailies"},
    {"v": 1, "op": "launch", "mode": 5, "runId": "r1"},
    {"v": 1, "op": "launch", "mode": "dailies", "runId": "r 1; del"},
    {"v": 1, "op": "launch", "mode": "x" * 65, "runId": "r1"},
    {"v": 1, "op": "macro", "id": ["claim"], "runId": "r1"},
    {"v": 1, "op": "status", "extra": 1},
])
def test_MalformedRunRequestsAreRefused(runs, request_):
    assert RemoteApi.Handle(request_)["error"] == "bad_request"
    assert runs.started == []


@pytest.mark.parametrize("op", [{"op": "launch", "mode": "dailies", "runId": "r1"},
                                {"op": "macro", "id": "claim", "runId": "r1"},
                                {"op": "status"}])
def test_AClosedAppNeverStartsARunFromTheSettingsCli(runs, op):
    reply = RemoteApi.HandleClosed({"v": 1, **op})
    assert reply == {"ok": False, "error": "not_running", "detail": op["op"]}
    assert runs.started == []


TOO_MANY_KEYS = {f"k{index}": index for index in range(9)}


@pytest.mark.parametrize("pick", [
    None,
    [],
    "typeId=3",
    3,
    [["typeId", 3]],
    {},
    TOO_MANY_KEYS,
    {"typeId": True},
    {"typeId": False},
    {"typeId": 1.5},
    {"typeId": 3.0},
    {"typeId": "3"},
    {"typeId": None},
    {"typeId": [3]},
    {"typeId": {"a": 1}},
    {"typeId": 1_000_001},
    {"typeId": -1_000_001},
    {"typeId": 10**40},
    {"1typeId": 3},
    {"type_id": 3},
    {"type id": 3},
    {"type;id": 3},
    {"": 3},
    {"t" * 33: 3},
    {"typeId\n": 3},
    {"tipo\u00f1": 3},
])
def test_AMalformedPickIsRefusedAndNothingStarts(runs, pick):
    assert Macro("farm", pick=pick) == {"ok": False, "error": "bad_request", "detail": "pick"}
    assert Macro("energy", pick=pick) == {"ok": False, "error": "bad_request", "detail": "pick"}
    assert Macro("claim", pick=pick) == {"ok": False, "error": "bad_request", "detail": "pick"}
    assert runs.started == []
    assert RemoteRuns.TakePick() is None


def test_ThePickLimitsThemselvesAreAccepted(runs):
    pick = {"a": -1_000_000, "b" * 32: 1_000_000, "c": 0}
    assert Macro("energy", pick=pick)["ok"] is True
    runs.WaitIdle()
    assert runs.started == [("macro", "energy")]


def test_AMacroWithoutAStagePickerRefusesAPickAndNothingStarts(runs):
    assert Macro("claim", pick=PICK) == {"ok": False, "error": "no_pick", "detail": "claim"}
    assert Macro("fishing", pick=PICK) == {"ok": False, "error": "no_pick", "detail": "fishing"}
    assert runs.started == []
    assert RemoteRuns.TakePick() is None


def test_AGuiMacroWithAStagePickerNeedsAPickToStartRemotely(runs):
    assert Macro("farm") == {"ok": False, "error": "needs_gui", "detail": "farm"}
    assert runs.started == []


def test_AnUnknownMacroIsRefusedWhateverThePick(runs):
    assert Macro("rm_rf", pick=PICK) == {"ok": False, "error": "unknown_macro", "detail": "rm_rf"}
    assert runs.started == []


def test_APickDoesNotTravelWithALaunch(runs):
    request = {"v": 1, "op": "launch", "mode": "dailies", "runId": "r1", "pick": PICK}
    assert RemoteApi.Handle(request)["error"] == "bad_request"
    assert runs.started == []


def test_ARefusedRunLeavesNoPickBehindForTheNextRun(runs):
    runs.release = threading.Event()
    assert Macro("farm", "run-1", pick=PICK)["ok"] is True
    try:
        assert Macro("energy", "run-2", pick={**PICK, "typeId": 9})["error"] == "busy"
        assert RemoteRuns.TakePick() == PICK
    finally:
        runs.release.set()
    runs.WaitIdle()


PICK_ARG = "typeId=3,stageId=12,amount=160,espresso=0"


@pytest.mark.parametrize("pickText", [
    "",
    ",",
    "typeId=3,",
    ",typeId=3",
    "typeId",
    "typeId=",
    "=3",
    "typeId=3;calc",
    "typeId=3&calc",
    "typeId=3 stageId=12",
    "typeId=3,stageId=12 ",
    "typeId='3'",
    'typeId="3"',
    "typeId=3.5",
    "typeId=0x10",
    "typeId=1e3",
    "typeId=+3",
    "typeId=--3",
    "typeId=3=4",
    "typeId=3,typeId=4",
    "typeId=1000001",
    "typeId=99999999999999999999",
    "typeId=true",
    "1typeId=3",
    "type_id=3",
    "t" * 33 + "=3",
    "a=1,b=2,c=3,d=4,e=5,f=6,g=7,h=8,i=9",
    "typeId=\u0663",
])
def test_ACommandLinePickThatFailsTheChecksIgnoresTheWholeRun(runs, monkeypatch, pickText):
    monkeypatch.setattr(sys, "argv", ["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick", pickText])
    assert RemoteRuns.CommandLineRun() is None


@pytest.mark.parametrize("argv", [
    ["app.exe", "--remote-launch", "dailies", "run-1", "--remote-pick", PICK_ARG],
    ["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick"],
    ["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick", PICK_ARG, "--extra"],
    ["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick", PICK_ARG, PICK_ARG],
    ["app.exe", "--remote-macro", "farm", "run-1", "--other", PICK_ARG],
    ["app.exe", "--remote-macro", "farm", "run-1", "extra"],
    ["app.exe", "--remote-macro", "farm", "run-1", PICK_ARG],
    ["app.exe", "--remote-pick", PICK_ARG, "--remote-macro", "farm", "run-1"],
    ["app.exe", "--remote-pick", PICK_ARG],
    ["app.exe", "--remote-macro", "farm", "run-1", "--remote-pick", PICK_ARG, "--remote-launch", "dailies", "r2"],
    ["app.exe", "--remote-macro", "farm", "run 1", "--remote-pick", PICK_ARG],
    ["app.exe", "--remote-macro", "fa;rm", "run-1", "--remote-pick", PICK_ARG],
])
def test_ACommandLineThatIsNotExactlyARunIsIgnored(runs, monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", argv)
    assert RemoteRuns.CommandLineRun() is None
