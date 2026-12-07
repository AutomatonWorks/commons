import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Macro

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.ReportCore import ReportCore
from automaton_commons.utils.SettingsCache import SettingsCache


def test_AManagerRunShowsItsReportBeforeItsEndScreenGoesOut(runs, monkeypatch):
    runs.release = threading.Event()
    assert Macro("claim", "run-3")["ok"] is True
    endSeenByTheReport = []
    monkeypatch.setattr(SettingsCache, "Read", classmethod(lambda cls, *args: "1"))
    monkeypatch.setattr(ReportCore, "Payload", lambda self: {})
    monkeypatch.setattr(GuiBridge, "Report", classmethod(
        lambda cls, payload, text: endSeenByTheReport.append(RemoteRuns.Status()["lastEnd"])))

    RemoteRuns.RecordEnd("completed", "")
    ReportCore().EndReport()

    assert endSeenByTheReport == [None]
    assert RemoteRuns.Status()["lastEnd"]["status"] == "completed"
