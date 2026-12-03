"""What the manager must never be able to do through the remote runs: written before the code."""

import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch, Macro  # noqa: E402

from automaton_commons.remote import RemoteApi  # noqa: E402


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
