import sys
import threading
import time

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.remote import RemoteApi
from automaton_commons.remote.Uninterruptible import IsHeld, Uninterruptible


def _Hold() -> dict:
    return RemoteApi.Handle({"v": 1, "op": "hold"})


def _Busy():
    return RemoteApi.Handle({"v": 1, "op": "status"})["busy"]


def _EnterInThread(label: str, entered: threading.Event) -> threading.Thread:
    def Enter() -> None:
        with Uninterruptible(label):
            entered.set()

    thread = threading.Thread(target=Enter, daemon=True)
    thread.start()
    return thread


def test_StatusNamesTheOutermostOpenStretch(runs):
    assert _Busy() is None
    with Uninterruptible("Hollow Zero run 1"), Uninterruptible("Combat"):
        assert _Busy() == "Hollow Zero run 1"
    assert _Busy() is None


def test_AHoldBetweenStretchesSaysTheAppCanCloseNow(runs):
    assert not IsHeld()
    assert _Hold() == {"ok": True, "busy": None}
    assert IsHeld()


def test_AHeldStretchFinishesAndNestedOnesStillRun(runs):
    with Uninterruptible("Outpost commission 2"):
        assert _Hold()["busy"] == "Outpost commission 2"
        with Uninterruptible("Combat"):
            assert _Busy() == "Outpost commission 2"
    assert _Busy() is None


def test_AfterAHoldTheNextStretchNeverStarts(runs):
    _Hold()
    entered = threading.Event()
    _EnterInThread("Outpost commission 3", entered)
    assert not entered.wait(0.3)
    assert _Busy() is None


def test_ANewRunReleasesTheHold(runs):
    _Hold()
    entered = threading.Event()
    thread = _EnterInThread("Combat", entered)
    time.sleep(0.1)
    Launch("dailies", "run-hold")
    assert entered.wait(2)
    thread.join(2)
    runs.WaitIdle()
