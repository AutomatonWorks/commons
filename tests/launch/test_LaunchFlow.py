import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.i18n.LangCommons_en import LangCommons_en  # noqa: E402
from automaton_commons.remote.RemoteProtocol import Refused  # noqa: E402
from automaton_commons.remote.RemoteRuns import RemoteRuns  # noqa: E402
from automaton_commons.types.LaunchOptionCore import LaunchOptionCore  # noqa: E402
from automaton_commons.utils.config.IniFile import IniRead, IniWrite  # noqa: E402
from automaton_commons.utils.diagnostics.Logger import LogLevel  # noqa: E402
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule  # noqa: E402
from automaton_commons.utils.launch import LaunchFlow as LaunchFlowModule  # noqa: E402
from automaton_commons.utils.launch.LaunchFlow import LaunchFlow  # noqa: E402
from automaton_commons.utils.lifecycle.LanguageChange import SHOW_MENU_ENV
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402


class Modes(LaunchOptionCore):
    BUTTONS = {
        "open_game": {"label": "Open the game", "tip": "", "endsInGame": True},
        "dailies": {"label": "Do dailies", "tip": ""},
    }


class _SetupDone:
    @staticmethod
    def IsDone() -> bool:
        return True


@pytest.fixture
def flow(host, monkeypatch):
    state = {"runs": [], "warnings": [], "reportClears": 0}

    class RecordingLogger:
        @staticmethod
        def Log(message, level) -> None:
            if level == LogLevel.WARN:
                state["warnings"].append(message)

    class Report:
        @staticmethod
        def Clear() -> None:
            state["reportClears"] += 1

    conf = FileHelper.GetConfFileLocation()
    monkeypatch.setattr(LaunchFlowModule, "CONF_FILE", conf)
    monkeypatch.setattr(LaunchFlowModule, "LaunchOption", Modes)
    monkeypatch.setattr(LaunchFlowModule, "FirstRun", _SetupDone)
    monkeypatch.setattr(LaunchFlowModule, "ProcessExist", lambda pid: 0)
    monkeypatch.setattr(LaunchFlowModule, "Logger", RecordingLogger)
    monkeypatch.setattr(LauncherCoreModule, "GlobalReport", Report)
    monkeypatch.setattr(LaunchFlow, "cfg", {"run": lambda mode, stageChosen: state["runs"].append((mode, stageChosen))})
    state["conf"] = conf
    return state


@pytest.mark.parametrize("refusal", [None, "account_verification_failed"])
def test_AnAccountRunStartsOnlyOnceItsAccountIsVerified(flow, runs, monkeypatch, refusal):
    checked, errors = [], []

    def _Ensure(account, mode):
        checked.append((account, mode, list(flow["runs"])))
        if refusal:
            raise Refused(refusal, account)

    monkeypatch.setattr(LaunchFlowModule.AccountLaunch, "Check", lambda account, mode: "123")
    monkeypatch.setattr(LaunchFlowModule.AccountLaunch, "Ensure", _Ensure)
    monkeypatch.setattr(LaunchFlowModule.StatusOverlay, "RunMacro", lambda label, fn: fn())
    monkeypatch.setattr(LaunchFlowModule.Locale, "Get", staticmethod(lambda id_: LangCommons_en.STRINGS[id_]))
    monkeypatch.setattr(LaunchFlowModule, "LauncherSuites", SimpleNamespace(EndRunWithError=errors.append))
    monkeypatch.setattr(sys, "argv", ["app.exe", "--remote-launch", "dailies", "run-9", "--remote-account", "4"])
    LaunchFlow.Decide()
    assert checked == [("4", "dailies", [])]
    assert flow["runs"] == ([] if refusal else [("dailies", True)])
    assert errors == (["Could not log into the chosen account."] if refusal else [])
    assert RemoteRuns.Status()["run"]["accountVerified"] is (refusal is None)


# An error window would leave the manager waiting for a run nobody ends.
def test_AnErrorDuringTheAccountLoginEndsTheRun(flow, monkeypatch):
    ended = []
    error = RuntimeError("wrong password")

    def _Ensure(account, mode):
        raise error

    monkeypatch.setattr(LaunchFlowModule.AccountLaunch, "Ensure", _Ensure)
    monkeypatch.setattr(LaunchFlowModule, "LauncherSuites", SimpleNamespace(EndRunWithException=ended.append))
    LaunchFlow._RunOnAccount("4", "dailies")
    assert ended == [error]
    assert flow["runs"] == []
    assert flow["reportClears"] == 1


def test_ARestartForTheLanguageOpensTheMenuInsteadOfTheConfMode(flow, monkeypatch):
    shown = []
    monkeypatch.setenv(SHOW_MENU_ENV, "1")
    monkeypatch.setattr(LaunchFlow, "ShowMenu", classmethod(lambda cls: shown.append("menu")))
    LaunchFlow.Decide()
    assert shown == ["menu"]


@pytest.mark.parametrize("remoteLaunch", ["", "dailies"])
def test_ALanguageRestartThatNeedsNoMenuLeavesNoneForTheNextRestart(flow, monkeypatch, remoteLaunch):
    monkeypatch.setenv(SHOW_MENU_ENV, "1")
    monkeypatch.setattr(LaunchFlowModule, "ActivateGame", lambda: None)
    monkeypatch.setattr(LaunchFlowModule, "ProcessExist", lambda pid: 1)
    IniWrite("open_game", flow["conf"], "General", "launchMode")
    IniWrite(remoteLaunch, flow["conf"], "General", "remoteLaunch")
    LaunchFlow.Decide()
    flow["runs"].clear()
    monkeypatch.setattr(LaunchFlowModule, "ProcessExist", lambda pid: 0)
    LaunchFlow.Decide()
    assert flow["runs"] == [("open_game", False)]


def test_AnUnknownConfModeOpensTheMenuAndWarns(flow):
    IniWrite("7", flow["conf"], "General", "launchMode")
    LaunchFlow.Decide()
    assert flow["runs"] == [(Modes.LAUNCH_GUI, False)]
    assert len(flow["warnings"]) == 1
    assert "'7'" in flow["warnings"][0]


def test_AConfWithoutALaunchModeOpensTheMenuQuietly(flow):
    LaunchFlow.Decide()
    assert flow["runs"] == [(Modes.LAUNCH_GUI, False)]
    assert flow["warnings"] == []


def test_ARemoteKeyRunsOnceAndLeavesTheConfModeAlone(flow):
    IniWrite("open_game", flow["conf"], "General", "launchMode")
    IniWrite("dailies", flow["conf"], "General", "remoteLaunch")
    LaunchFlow.Decide()
    assert flow["runs"] == [("dailies", True)]
    assert IniRead(flow["conf"], "General", "remoteLaunch", "") == ""
    assert IniRead(flow["conf"], "General", "launchMode", "") == "open_game"


def test_ARemoteNumberOpensTheMenuInsteadOfAnyMode(flow):
    IniWrite("dailies", flow["conf"], "General", "launchMode")
    IniWrite("3", flow["conf"], "General", "remoteLaunch")
    LaunchFlow.Decide()
    assert flow["runs"] == [(Modes.LAUNCH_GUI, True)]
    assert IniRead(flow["conf"], "General", "remoteLaunch", "") == ""
    assert len(flow["warnings"]) == 1


def test_ACommandLineRunGoesFirstAndIsTrackedAsARemoteRun(flow, runs, monkeypatch):
    IniWrite("open_game", flow["conf"], "General", "launchMode")
    monkeypatch.setattr(sys, "argv", ["app.exe", "--remote-launch", "dailies", "run-9"])
    LaunchFlow.Decide()
    assert flow["runs"] == [("dailies", True)]
    assert RemoteRuns.Status()["run"]["id"] == "run-9"

    LaunchFlow.Decide()
    assert flow["runs"] == [("dailies", True), ("open_game", False)]


@pytest.mark.parametrize("argv", [
    ["app.exe", "--remote-launch", "launch_menu", "run-5"],
    ["app.exe", "--remote-launch", "no_such_mode", "run-5"],
    ["app.exe", "--remote-macro", "fishing", "run-5"],
    ["app.exe", "--remote-macro", "farm", "run-5"],
])
def test_ACommandLineRunThePipeWouldRefuseClosesAsAnError(flow, runs, monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", argv)
    LaunchFlow.Decide()
    assert flow["runs"] == []
    assert runs.started == []
    lastEnd = RemoteRuns.Status()["lastEnd"]
    assert (lastEnd["runId"], lastEnd["status"]) == ("run-5", "error")


def test_ACommandLineRunBeforeTheFirstRunSetupClosesAsAnError(flow, runs, monkeypatch):
    shown = []

    class SetupPending:
        @staticmethod
        def IsDone() -> bool:
            return False

        @staticmethod
        def Run(config, onDone) -> None:
            shown.append("setup")

    monkeypatch.setattr(LaunchFlowModule, "FirstRun", SetupPending)
    monkeypatch.setattr(LaunchFlowModule, "configBlock", dict)
    monkeypatch.setattr(sys, "argv", ["app.exe", "--remote-launch", "dailies", "run-6"])
    LaunchFlow.Decide()
    assert shown == ["setup"]
    assert flow["runs"] == []
    lastEnd = RemoteRuns.Status()["lastEnd"]
    assert (lastEnd["runId"], lastEnd["status"]) == ("run-6", "error")


def test_ARemoteLaunchStartsOnAnEmptyReport(flow):
    LaunchFlow.RunRemote("dailies")
    assert flow["runs"] == [("dailies", True)]
    assert flow["reportClears"] == 1


def test_OnlyAnUnfinishedModeIsSentAsNotWorking(flow, monkeypatch):
    class Unfinished(LaunchOptionCore):
        BUTTONS = {**Modes.BUTTONS, "everything": {"label": "Do everything", "tip": "", "notWorking": True}}

    monkeypatch.setattr(LaunchFlowModule, "LaunchOption", Unfinished)
    monkeypatch.setattr(LaunchFlowModule, "configBlock", dict)
    assert [option["id"] for option in LaunchFlow.Payload()["options"] if "notWorking" in option] == ["everything"]


def test_TheManifestCarriesKeysAndNoNumbers():
    modes = Modes.ManifestJson()
    assert [mode["key"] for mode in modes] == ["open_game", "dailies"]
    assert all("id" not in mode for mode in modes)
    assert modes[0] == {"key": "open_game", "label": "Open the game", "needs_stage": False, "ends_in_game": True}


@pytest.fixture
def updateChecks(flow, monkeypatch):
    checks = []

    class RecordingUpdater:
        @staticmethod
        def CheckOnLaunch() -> None:
            checks.append("check")

    class Suites:
        @staticmethod
        def RunRemoteMacro(macroId) -> None:
            flow["runs"].append(("macro", macroId))

    monkeypatch.setattr(LaunchFlowModule, "AppUpdater", RecordingUpdater)
    monkeypatch.setattr(LaunchFlowModule, "LauncherSuites", Suites)
    return checks


def test_AHandStartedLaunchLooksForAnUpdate(flow, updateChecks):
    LaunchFlow.Decide()
    assert updateChecks == ["check"]


def test_AHandStartedLaunchWithTheGameOpenLooksForAnUpdate(flow, updateChecks, monkeypatch):
    monkeypatch.setattr(LaunchFlowModule, "ProcessExist", lambda pid: 1)
    monkeypatch.setattr(LaunchFlowModule, "ActivateGame", lambda: None)
    LaunchFlow.Decide()
    assert updateChecks == ["check"]


@pytest.mark.parametrize("argv", [
    ["app.exe", "--remote-launch", "dailies", "run-7"],
    ["app.exe", "--remote-launch", "no_such_mode", "run-7"],
])
def test_AManagerRunNeverLooksForAnUpdate(flow, runs, updateChecks, monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", argv)
    LaunchFlow.Decide()
    assert updateChecks == []


@pytest.mark.parametrize("key", ["remoteLaunch", "remoteMacro"])
def test_AnUltraOneShotRunNeverLooksForAnUpdate(flow, updateChecks, key):
    IniWrite("dailies", flow["conf"], "General", key)
    LaunchFlow.Decide()
    assert updateChecks == []
    assert len(flow["runs"]) == 1


def test_ARemoteRunThroughThePipeNeverLooksForAnUpdate(flow, updateChecks):
    LaunchFlow.RunRemote("dailies")
    LaunchFlow.RunRemoteMacro("farm")
    assert updateChecks == []
