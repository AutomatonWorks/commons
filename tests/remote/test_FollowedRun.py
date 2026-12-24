"""The run the queue goes on from with the same game: it opens no end screen."""

import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.remote import RemoteApi
from automaton_commons.remote.RemoteRuns import RemoteRuns


def _Follow(runId) -> dict:
    return RemoteApi.Handle({"v": 1, "op": "follow", "runId": runId})


def test_OnlyTheNamedRunIsFollowedAndOnlyWhileItIsOpen(runs):
    runs.release = threading.Event()
    assert Launch("dailies")["ok"]
    assert not RemoteRuns.IsFollowed()
    assert _Follow("another-run") == {"ok": True}
    assert not RemoteRuns.IsFollowed()
    assert _Follow("run-1") == {"ok": True}
    assert RemoteRuns.IsFollowed()
    runs.release.set()
    runs.WaitIdle()
    assert not RemoteRuns.IsFollowed()


def test_AFollowNeedsAValidRunId(runs):
    assert _Follow("../x")["error"] == "bad_request"
