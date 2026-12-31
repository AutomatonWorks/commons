"""AccountsReport: the one report of a run over several accounts. ReportCore.EndReport hands it each account's report,
which it keeps until the last account's, and then puts them all in that one, each under its account's name."""

from __future__ import annotations


class AccountsReport:
    def __init__(self) -> None:
        self._entries: list = []
        self._name = ""
        self._isLast = False
        self._isHeaded = False

    # The reports from here on belong to this account.
    def Begin(self, name: str, isLast: bool) -> None:
        self._name = name
        self._isLast = isLast
        self._isHeaded = False

    # True while more accounts follow: the report is kept and must not show yet.
    def Hold(self, report) -> bool:
        self._Take(report)
        if not self._isLast:
            return True
        self._PutIn(report)
        return False

    # The run stops here, whichever account it is on.
    def MergeInto(self, report) -> None:
        self._Take(report)
        self._PutIn(report)

    def _Take(self, report) -> None:
        self._AddHeading()
        # the picture and rows of the combat have no room here, only the stage
        if report.headerJson is not None:
            self._entries.append({"status": "info", "name": report.headerJson["heading"], "detail": ""})
        for entry in report.message:
            self._Add(entry)

    def _PutIn(self, report) -> None:
        report.message = self._entries
        report.beforeStart = ""
        report.headerJson = None

    def _AddHeading(self) -> None:
        if self._isHeaded:
            return
        self._isHeaded = True
        self._entries.append({"status": "account", "name": self._name, "detail": ""})

    # The report window shows every error in one box at the end, so its account keeps a line and the box names it.
    def _Add(self, entry) -> None:
        if isinstance(entry, dict) and (entry["status"] == "error"):
            self._entries.append({"status": "failed", "name": entry["name"].split("\n")[0], "detail": ""})
            entry = {**entry, "name": f"{self._name}: {entry['name']}"}
        self._entries.append(entry)
