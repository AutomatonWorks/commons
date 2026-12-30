"""The end reports the manager reads after a run: its own only, whatever show_report says, none for a login."""

import json
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote import RemoteApi
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.config.IniFile import IniApply
from automaton_commons.utils.reporting import ReportCore as ReportModule
from automaton_commons.utils.reporting.ReportCore import ReportCore
from automaton_commons.utils.storage.FileHelper import FileHelper

HEADER = {"image": "C:/art/stage.png", "heading": "Stage", "subheading": "Type",
          "rows": [{"label": "Runs", "value": "5", "icon": "C:/art/icon.png", "iconValue": "{icon}"}]}


@pytest.fixture
def shown(runs, monkeypatch):
    windows = []
    monkeypatch.setattr(ReportModule, "CONF_FILE", FileHelper.GetConfFileLocation())
    monkeypatch.setattr(GuiBridge, "Report", classmethod(lambda cls, payload, text: windows.append(payload)))
    monkeypatch.setattr(GuiBridge, "Strings", classmethod(lambda cls: {}))
    monkeypatch.setattr(Locale, "Get", classmethod(lambda cls, key: key))
    monkeypatch.setattr(ReportCore, "_AccountName", staticmethod(lambda: "Main"))
    return windows


def _RunEnding(runs, monkeypatch, report: ReportCore, mode: str = "dailies", runId: str = "run-1") -> None:
    def Play(_mode):
        RemoteRuns.RecordEnd("completed", "")
        report.EndReport()

    monkeypatch.setattr(RemoteRuns, "_launch", staticmethod(Play))
    assert Launch(mode, runId)["ok"]
    runs.WaitIdle()


def _Reports(runId: str = "run-1") -> dict:
    return RemoteApi.Handle({"v": 1, "op": "report", "runId": runId})


@pytest.mark.parametrize("showReport", ["0", "1"])
def test_TheManagerGetsTheReportWhetherOrNotItsWindowShows(runs, shown, monkeypatch, showReport):
    IniApply(FileHelper.GetConfFileLocation(), {("General", "show_report"): showReport})
    report = ReportCore()
    report.SetHeader(HEADER)
    report.AddItem("done", "Coffee", "60 restored")
    report.AddItem("nothing", "Mail")
    _RunEnding(runs, monkeypatch, report)
    assert len(shown) == int(showReport)
    reply = _Reports()
    assert reply == {"ok": True, "reports": [{
        "account": "Main",
        "header": {"heading": "Stage", "subheading": "Type", "rows": [{"label": "Runs", "value": "5"}]},
        "items": [{"status": "done", "name": "Coffee", "detail": "60 restored"},
                  {"status": "nothing", "name": "Mail", "detail": ""}],
        "error": None}]}
    json.dumps(reply)


def test_AnErrorTravelsWithItsDetails(runs, shown, monkeypatch):
    report = ReportCore()
    report.AddError(RuntimeError("The mailbox did not open"))
    _RunEnding(runs, monkeypatch, report)
    [sent] = _Reports()["reports"]
    assert sent["error"]["summary"] == "The mailbox did not open"
    assert "RuntimeError" in sent["error"]["text"]


def test_AModeThatOnlyLogsInHasNoReportEvenWhenItFails(runs, shown, monkeypatch):
    report = ReportCore()
    report.AddItem("failed", "The login failed")
    _RunEnding(runs, monkeypatch, report, mode="open_game")
    assert _Reports() == {"ok": True, "reports": []}


def test_AnEmptyReportIsNotSent(runs, shown, monkeypatch):
    _RunEnding(runs, monkeypatch, ReportCore())
    assert _Reports()["reports"] == []


def test_TheNextRunStartsWithoutTheLastOnesReport(runs, shown, monkeypatch):
    report = ReportCore()
    report.AddItem("done", "Coffee")
    _RunEnding(runs, monkeypatch, report)
    _RunEnding(runs, monkeypatch, report, runId="run-2")
    assert _Reports("run-2")["reports"] == []
    assert _Reports("run-1") == {"ok": False, "error": "wrong_run", "detail": "run-1"}


def test_AReportOutsideAManagerRunIsNotKept(runs, shown):
    report = ReportCore()
    report.AddItem("done", "Coffee")
    report.EndReport()
    assert RemoteRuns._reports == []
    assert "reports" not in RemoteRuns.Status()
