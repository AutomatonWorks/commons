import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteRunFixtures import Launch, Macro

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.reporting.ReportCore import ReportCore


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


@pytest.mark.parametrize(("target", "shownName"), [("4", "Alt"), (None, "Main")])
def test_AReportNamesTheAccountItsRunWasFor(runs, monkeypatch, target, shownName):
    names = {"0": "Main", "4": "Alt"}
    shown = []
    monkeypatch.setattr(AccountLaunch, "Check", classmethod(lambda cls, account, mode: ""))
    monkeypatch.setattr(AccountSettings, "GetActive", staticmethod(lambda: 0))
    monkeypatch.setattr(AccountSettings, "DisplayName", staticmethod(lambda num: names[str(num)]))
    monkeypatch.setattr(SettingsCache, "Read", classmethod(lambda cls, *args: "1"))
    monkeypatch.setattr(ReportCore, "Payload", lambda self: {})
    monkeypatch.setattr(GuiBridge, "Report", classmethod(lambda cls, payload, text: shown.append(payload["account"])))
    runs.release = threading.Event()
    assert Launch("dailies", **({} if (target is None) else {"account": target}))["ok"] is True

    ReportCore().EndReport()

    assert shown == [shownName]


def _ShownReports(monkeypatch) -> list:
    shown = []
    monkeypatch.setattr(SettingsCache, "Read", classmethod(lambda cls, *args: "0"))
    monkeypatch.setattr(Locale, "Get", classmethod(lambda cls, key: key))
    monkeypatch.setattr(GuiBridge, "Strings", classmethod(lambda cls: {}))
    monkeypatch.setattr(GuiBridge, "Report", classmethod(lambda cls, payload, text: shown.append(payload)))
    monkeypatch.setattr(ReportCore, "_shownErrors", set())
    return shown


def _Raise(error: Exception) -> Exception:
    try:
        raise error
    except Exception as caught:
        return caught


def test_AnUnhandledErrorShowsOnTheReportEvenWithReportsOff(host, monkeypatch):
    shown = _ShownReports(monkeypatch)
    ReportCore.ShowError(_Raise(LookupError("window 42 is gone")), "The app stopped starting up with an error")

    [payload] = shown
    assert payload["header"]["heading"] == "The app stopped starting up with an error"
    assert payload["error"]["summary"] == "LookupError: window 42 is gone"
    assert "Traceback" in payload["error"]["text"]
    assert payload["items"] == []


def test_ShowingAnErrorLeavesTheRunningMacrosReportAlone(host, monkeypatch):
    _ShownReports(monkeypatch)
    report = ReportCore()
    report.Add("Mail claimed")
    report.ShowError(_Raise(LookupError("window 42 is gone")), "heading")
    assert "Mail claimed" in report.Dump()


def test_TheSameErrorFromTheSamePlaceOpensOneWindow(host, monkeypatch):
    shown = _ShownReports(monkeypatch)

    def Tick(n):
        return _Raise(LookupError(f"window {n} is gone"))

    for n in range(5):
        ReportCore.ShowError(Tick(n), "heading")
    ReportCore.ShowError(_Raise(ValueError("something else")), "heading")
    assert [payload["error"]["summary"] for payload in shown] == ["LookupError: window 0 is gone",
                                                                 "ValueError: something else"]
