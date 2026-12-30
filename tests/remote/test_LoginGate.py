import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.remote import LoginGate, RemoteApi
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import RemoteRuns


def _Answer(allowed, runId: str = "run-1") -> dict:
    return RemoteApi.Handle({"v": 1, "op": "login", "runId": runId, "allowed": allowed})


@pytest.fixture
def gate(runs, monkeypatch):
    """A targeted run that reaches the login form; its outcome lands in the list."""
    outcome = []

    def _LogIn(account, mode):
        try:
            LoginGate.Pass()
            LoginGate.Pass()
            outcome.append("logged in")
        except Refused as refused:
            outcome.append(refused.error)

    monkeypatch.setattr(AccountLaunch, "Check", classmethod(lambda cls, account, mode: ""))
    monkeypatch.setattr(RemoteRuns, "_launchOnAccount", staticmethod(_LogIn))
    return outcome


def _WaitForTheQuestion() -> None:
    deadline = time.monotonic() + 5
    while not RemoteRuns.Status()["run"].get("waitingForLogin"):
        assert time.monotonic() < deadline
        time.sleep(0.01)


@pytest.mark.parametrize(("allowed", "expected"), [(True, "logged in"), (False, "login_not_allowed")])
def test_ALoginWaitsForTheManagersAnswer(runs, gate, allowed, expected):
    assert Launch("dailies", account="4", confirmLogin=True)["ok"]
    _WaitForTheQuestion()
    _Answer(True, "another-run")
    time.sleep(0.2)
    assert gate == []
    assert _Answer(allowed) == {"ok": True}
    runs.WaitIdle()
    assert gate == [expected]
    assert "waitingForLogin" not in RemoteRuns.Status()["run"]


def test_ARunThatWasNotToldToAskLogsStraightIn(runs, gate):
    Launch("dailies", account="4")
    runs.WaitIdle()
    assert gate == ["logged in"]


def test_AManagerThatNeverAnswersIsANo(runs, gate, monkeypatch):
    monkeypatch.setattr(LoginGate, "ANSWER_MS", 150)
    Launch("dailies", account="4", confirmLogin=True)
    runs.WaitIdle()
    assert gate == ["login_not_allowed"]


def test_TheAnswerIsOnlyEverABoolean(runs):
    assert _Answer("yes")["error"] == "bad_request"


def test_TheCommandLineCanAskToo(runs, monkeypatch):
    monkeypatch.setattr(AccountLaunch, "Check", classmethod(lambda cls, account, mode: ""))
    args = ["app.exe", "--remote-launch", "dailies", "run-1", "--remote-account", "4", "--remote-confirm-login",
            "--remote-wait-for-user", "--remote-ignore-locks"]
    monkeypatch.setattr(sys, "argv", args)
    start = RemoteRuns.CommandLineRun()
    assert (start.account, start.confirmLogin, start.ignoreLocks, start.refusal) == ("4", True, True, "")
    assert start.waitForUser
    assert RemoteRuns.WithoutRunArgs(args) == ["app.exe"]
