from __future__ import annotations

import re
import traceback

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper

# @host: the game's conf file path, assigned by the game's main.
CONF_FILE = None


class ReportCore:
    listPrefix = "    - "
    combatStartPrefix = "    > "
    combatPrefix = "       - "
    comboMacroPrefix = "Macro selected: "

    START = "The following Macros have been completed:\n"
    STRUCTURED_START = "Report:\n"
    EMPTY = "No macros have been executed."
    DONE = " DONE"
    FAILED = " FAILED"
    NOTHING = " had nothing to claim"
    CLAIMED = " was already claimed"
    ERROR = "\nAN ERROR HAS OCCURRED\nENDING MACRO EARLY!"

    DAILIES = listPrefix + "Dailies"
    BATTLEPASS = listPrefix + "BattlePass"

    DAILIES_ONLY = "\n" + comboMacroPrefix + "Do dailies"
    ENTER_GAME = " (+ EnterGame)"

    STATUS_TAGS = {"done": "[OK]", "locked": "[LOCKED]", "nothing": "[SKIP]", "failed": "[FAILED]", "info": "[INFO]"}

    def __init__(self) -> None:
        self.message: list = []
        self.beforeStart = ""
        # The report window's header object ({image, heading, subheading, rows}), None for none.
        self.headerJson: dict | None = None
        # Set by EndReport so a caller that wraps a macro knows the macro already showed its report
        self.ended = False
        # The AccountsReport of an all accounts run, None outside one. Clear leaves it alone.
        self.accounts = None

    def Add(self, input_) -> None:
        if isinstance(input_, str):
            self.message.append(input_)
            Logger.Log("Added new report Message: | " + input_ + " |", LogLevel.VERBOSE)
            return
        raise RuntimeError("ReportCore.Add(): invalid input type")

    def AddItem(self, status: str, name: str, detail: str = "") -> dict:
        entry = {"status": status, "name": name, "detail": detail}
        self.message.append(entry)
        Logger.Log(f"Added new report item: | {status} | {name} | {detail} |", LogLevel.VERBOSE)
        return entry

    def AddError(self, err: BaseException) -> None:
        stack = "".join(traceback.format_exception(type(err), err, err.__traceback__)).rstrip()
        self.AddItem("error", str(err), stack)

    # Someone at the PC gets an alert; a manager or all accounts run has nobody to click it, so the problem goes
    # into the report as an error and the run ends as one.
    def AlertOrError(self, message: str) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.remote.RemoteRuns import RemoteRuns

        if RemoteRuns.IsUnattended():
            Logger.Log(message, LogLevel.ERROR)
            self.AddItem("error", message)
            return
        GuiBridge.Alert(message)

    def ChangeStart(self, msg) -> None:
        Logger.Log("Changing the start of the Report to include something new.", LogLevel.VERBOSE)
        if isinstance(msg, str):
            self.beforeStart = msg
            return
        raise RuntimeError("ReportCore.ChangeStart(): invalid input type")

    def SetHeader(self, headerJson: dict | None) -> None:
        self.headerJson = headerJson

    def Dump(self) -> str:
        Logger.Log("Dumping Report.", LogLevel.VERBOSE)
        if len(self.message) == 0:
            return ReportCore.EMPTY
        out = ""
        if self.beforeStart != "":
            out = self.beforeStart + "\n\n"
        out += ReportCore.STRUCTURED_START if self.HasStructuredItems() else ReportCore.START
        for msg in self.message:
            out += self.EntryText(msg) + "\n"
        return out.rstrip("\n")

    def HasStructuredItems(self) -> bool:
        for entry in self.message:
            if isinstance(entry, dict) and (entry["status"] != "error"):
                return True
        return False

    # An error was reported: a run that caught it and went on still ends as an error.
    def HasError(self) -> bool:
        for entry in self.message:
            if isinstance(entry, dict) and (entry["status"] == "error"):
                return True
        return False

    # The status an end screen writes: a completed run whose report holds an error ends as an error.
    def EndStatus(self, status: str) -> str:
        if (status == "completed") and self.HasError():
            return "error"
        return status

    @staticmethod
    def EntryText(entry) -> str:
        if isinstance(entry, str):
            return entry
        if entry["status"] == "account":
            return "\n" + entry["name"]
        if entry["status"] == "error":
            return ReportCore.ERROR + "\n" + entry["name"] + "\n" + entry["detail"]
        text = ReportCore.STATUS_TAGS[entry["status"]] + " " + entry["name"]
        if entry["detail"] != "":
            text += ": " + entry["detail"]
        return text

    def Payload(self) -> dict:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.i18n.Locale import Locale
        from automaton_commons.remote.RemoteRuns import RemoteRuns
        items = []
        errorSummary = ""
        errorText = ""
        for entry in self.message:
            if isinstance(entry, str):
                for line in entry.replace("\r", "").split("\n"):
                    name = re.sub(r"^\s*(?:[->]\s)?", "", line, count=1)
                    if name != "":
                        items.append(self.ItemJson("info", name, ""))
            elif entry["status"] == "error":
                if errorText == "":
                    errorSummary = entry["name"].split("\n")[0]
                else:
                    errorText += "\n\n"
                errorText += entry["name"] + "\n" + entry["detail"]
            else:
                items.append(self.ItemJson(entry["status"], entry["name"], entry["detail"]))

        header = self.headerJson
        if (header is None) and (self.beforeStart != ""):
            firstLine = self.beforeStart.replace("\r", "").split("\n")[0]
            header = {"image": "", "heading": Locale.Get("report.title"), "subheading": firstLine, "rows": []}

        errorJson = None
        if errorText != "":
            errorJson = {"summary": errorSummary, "text": errorText}

        isRemoteRun = RemoteRuns.IsRemoteRun()
        return {
            "title": Locale.Get("report.title"),
            "header": header,
            "items": items,
            "error": errorJson,
            "log_file": FileHelper.GetLogFileLocation(),
            "strings": GuiBridge.Strings(),
            # a halted queue starts no other game: its report is the warning
            "on_top": (not isRemoteRun) or RemoteRuns.IsHalted(),
            "keeps_app_open": not isRemoteRun,
        }

    # What the manager shows of this report: no pictures, paths or texts of this PC's window.
    def RemoteJson(self, account: str) -> dict:
        payload = self.Payload()
        header = payload["header"]
        if header is not None:
            rows = [{"label": row["label"], "value": row["value"]} for row in header["rows"]]
            header = {"heading": header["heading"], "subheading": header["subheading"], "rows": rows}
        return {"account": account, "header": header, "items": payload["items"], "error": payload["error"]}

    @staticmethod
    def ItemJson(status: str, name: str, detail: str) -> dict:
        return {"status": status, "name": name, "detail": detail}

    def Clear(self) -> None:
        Logger.Log("Report is getting deleted.", LogLevel.VERBOSE)
        self.message = []
        self.beforeStart = ""
        self.headerJson = None
        self.ended = False

    def EndReport(self, *, forceShow: bool = False) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        Logger.Log("Checking the EndReport", LogLevel.VERBOSE)
        from automaton_commons.i18n.Locale import Locale
        from automaton_commons.remote.RemoteRuns import RemoteRuns

        accountName = self._AccountName()
        if self.accounts is not None:
            if self.accounts.Hold(self):
                self.Clear()
                self.ended = True
                return
            accountName = Locale.Get("report.all_accounts")
            self.accounts = None
        showReport = IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, FileHelperModule.Ini.Config.Section.GENERAL, "show_report", True))

        endMessage = self.Dump()
        Logger.Log("-------EndReport:\n" + endMessage, LogLevel.INFO)
        if RemoteRuns.IsRemoteRun() and (len(self.message) > 0):
            RemoteRuns.RecordReport(self.RemoteJson(accountName))
        if (forceShow or showReport) and (not RemoteRuns.HidesReport()):
            GuiBridge.Report({**self.Payload(), "account": accountName}, endMessage)
        self.Clear()
        self.ended = True
        RemoteRuns.ReportDone()

    # A stopped macro never reaches EndReport: what it had done so far goes to the manager, with no window here.
    def RecordStopped(self) -> None:
        from automaton_commons.i18n.Locale import Locale
        from automaton_commons.remote.RemoteRuns import RemoteRuns

        if not RemoteRuns.IsRemoteRun():
            return
        accountName = self._AccountName()
        if self.accounts is not None:
            self.accounts.MergeInto(self)
            accountName = Locale.Get("report.all_accounts")
            self.accounts = None
        if len(self.message) > 0:
            RemoteRuns.RecordReport(self.RemoteJson(accountName))
        self.Clear()

    # A manager run that could not log into its account still has the previous one as the active account.
    @staticmethod
    def _AccountName() -> str:
        from automaton_commons.remote.RemoteRuns import RemoteRuns
        from automaton_commons.utils.login.AccountSettings import AccountSettings

        target = RemoteRuns.TargetAccount()
        return AccountSettings.DisplayName(AccountSettings.GetActive() if (target is None) else target)

    # The one way to show an error nothing else caught (startup, macros, hotkeys, timers, any thread): the report
    # screen with its selectable traceback and the copy buttons, even when show_report is off; never a plain
    # message box. A report of its own, so a running macro's report is left alone. The same error (type and place)
    # opens one window per session, so a timer failing on every tick does not open hundreds.
    _shownErrors: set = set()

    @staticmethod
    def ShowError(err: BaseException, heading: str) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge

        frames = tuple((frame.filename, frame.lineno) for frame in traceback.extract_tb(err.__traceback__))
        signature = (type(err).__name__, frames)
        if signature in ReportCore._shownErrors:
            Logger.Log(f"{type(err).__name__} again, already shown: {err}", LogLevel.ERROR)
            return
        ReportCore._shownErrors.add(signature)
        report = ReportCore()
        stack = "".join(traceback.format_exception(type(err), err, err.__traceback__)).rstrip()
        report.AddItem("error", f"{type(err).__name__}: {err}", stack)
        report.headerJson = {"image": "", "heading": heading, "subheading": "", "rows": []}
        GuiBridge.Report(report.Payload(), report.Dump())
