"""A paused queue uses the local macro slot only while checking the overworld."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.remote import QueueWait as module
from automaton_commons.remote import RemoteApi
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule

REQUEST = {"v": 1, "op": "queueWait", "runId": "run-1", "nextGame": "ZZZ-Automaton", "nextAccount": "2"}


@pytest.fixture
def prompt(monkeypatch, runs):
    state = SimpleNamespace(chimes=[], shown=[], checks=[], busy=False)
    monkeypatch.setattr(module.QueuePause, "Show", lambda *args: state.shown.append(args))
    monkeypatch.setattr(module.QueuePause, "Dismiss", lambda: state.shown.clear())
    monkeypatch.setattr(module.Chime, "Attention", lambda: state.chimes.append(True))
    monkeypatch.setattr(module.Locale, "Get", lambda key: key)
    monkeypatch.setattr(module.AccountSettings, "GetActive", lambda: 1)
    monkeypatch.setattr(module.AccountSettings, "DisplayName", lambda num: f"Alt {num}")
    monkeypatch.setattr(module.FileHelper, "GetGamePID", lambda: 123)
    monkeypatch.setattr(module, "ActivateGame", lambda: None)
    monkeypatch.setattr(module.MacroStack, "Active", lambda: state.busy)
    monkeypatch.setattr(module.MacroStack, "RunMacro", lambda label, fn: fn())
    launcher = SimpleNamespace(InGameScreen=lambda: "hud", BackToGame=lambda: state.checks.pop(0))
    monkeypatch.setattr(module.LaunchFlow, "LauncherSuites", launcher)
    assert Launch("dailies", waitForUser=True)["ok"]
    runs.WaitIdle()
    return state


def test_RepeatedPollsAndManualMacrosNeverResumeTheQueue(prompt):
    for _ in range(2):
        assert RemoteApi.Handle(REQUEST) == {"ok": True, "ready": False}
    assert prompt.chimes == [True]
    assert prompt.shown[-1][0] == "Alt 1"
    assert not RemoteRuns.IsRemoteRun()
    prompt.checks = [False, True]
    prompt.busy = True
    prompt.shown[-1][1]()
    assert not RemoteApi.Handle(REQUEST)["ready"]
    prompt.busy = False
    prompt.shown[-1][1]()
    assert not RemoteApi.Handle(REQUEST)["ready"]
    assert prompt.shown[-1][2] == "overlay.queue.retry"
    prompt.shown[-1][1]()
    assert RemoteApi.Handle(REQUEST)["ready"]
    assert not prompt.shown
    assert prompt.chimes == [True]


def test_StopOnlyDismissesItsOwnWait(prompt, runs):
    assert RemoteApi.Handle({**REQUEST, "runId": "other"})["error"] == "wrong_run"
    assert RemoteApi.Handle(REQUEST)["ok"]
    runs.userMacro = True
    assert RemoteApi.Handle({"v": 1, "op": "stop", "runId": "run-1"})["stopped"]
    assert not prompt.shown
    assert runs.stops == 0
    assert RemoteApi.Handle(REQUEST)["error"] == "not_waiting"


def test_TheEndScreenIsSuppressedBeforeTheFirstPoll(runs, monkeypatch):
    seen = []
    monkeypatch.setattr(RemoteRuns, "_launch", lambda mode: seen.append(RemoteRuns.IsFollowed()))
    assert Launch("dailies", waitForUser=True)["ok"]
    runs.WaitIdle()
    assert seen == [True]


@pytest.mark.parametrize("behind,isBack", [("hud", True), ("arena", False)])
def test_TheWayBackIsTheGamesOwnAndIsChecked(monkeypatch, behind, isBack):
    state = SimpleNamespace(screen="menu")

    class Launcher(LauncherCoreModule.LauncherCore):
        InGameScreen = classmethod(lambda cls: "hud")
        ReturnToWorld = classmethod(lambda cls: setattr(state, "screen", behind))

    monkeypatch.setattr(LauncherCoreModule, "IsInScreen", lambda screen, _delay: state.screen == screen)
    assert Launcher.BackToGame() is isBack
