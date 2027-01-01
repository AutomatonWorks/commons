import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.i18n import Locale as LocaleModule  # noqa: E402
from automaton_commons.updates import AppUpdater as AppUpdaterModule  # noqa: E402
from automaton_commons.updates import ExeSwap  # noqa: E402
from automaton_commons.updates.AppUpdater import AppUpdater  # noqa: E402
from automaton_commons.updates.Published import Release  # noqa: E402

RUNNING = "3.4.0"
NEW_EXE = b"the new exe"


class App:
    name = "Test-Automaton"
    releaseRepo = "AutomatonWorks/Test-Automaton"


class _InlineThread:
    def __init__(self, target, args=(), **kwargs) -> None:
        self._run = lambda: target(*args)

    def start(self) -> None:
        self._run()


class FakeBootstrap:
    def __init__(self, toasts: list) -> None:
        self.restarts = 0
        toastSignal = type("Signal", (), {"emit": lambda _self, title, text: toasts.append(text)})()
        self.tray = type("Tray", (), {"messageRequested": toastSignal})()

    def Restart(self) -> None:
        self.restarts += 1


@pytest.fixture
def updater(host, tmp_path, monkeypatch):
    exe = tmp_path / "Test-Automaton.exe"
    exe.write_bytes(b"the running exe")
    state = {"exe": exe, "lookups": [], "sent": [], "toasts": [], "latest": "3.4.2", "busy": False,
             "busyAfterDownload": False}
    state["bootstrap"] = FakeBootstrap(state["toasts"])

    def Latest(repo, asset):
        state["lookups"].append((repo, asset))
        return Release(state["latest"], "https://example.invalid/release", "https://example.invalid/exe", 0, "")

    def Download(release, target):
        target.write_bytes(NEW_EXE)
        if state["busyAfterDownload"]:
            state["busy"] = state["busyAfterDownload"]

    for name, value in (("_checked", False), ("_release", None), ("_state", AppUpdaterModule.IDLE), ("_error", "")):
        monkeypatch.setattr(AppUpdater, name, value)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "argv", [str(exe)])
    monkeypatch.setattr(AppUpdaterModule.threading, "Thread", _InlineThread)
    monkeypatch.setattr(AppUpdaterModule.FileHelperModule, "App", App)
    # the game's own strings: empty, so the shared ones answer
    monkeypatch.setattr(LocaleModule, "Lang_en", type("Lang_en", (), {"STRINGS": {}}))
    monkeypatch.setattr(AppUpdaterModule.AppVersion, "Get", classmethod(lambda cls: RUNNING))
    monkeypatch.setattr(AppUpdaterModule.Published, "LatestRelease", Latest)
    monkeypatch.setattr(ExeSwap, "Download", Download)
    monkeypatch.setattr(AppUpdaterModule.GuiBridge, "Send", lambda kind, data: state["sent"].append((kind, data)))
    monkeypatch.setattr(AppUpdaterModule, "_AppBootstrap", lambda: state["bootstrap"])
    monkeypatch.setattr(AppUpdaterModule.MacroStack, "Active", classmethod(lambda cls: state["busy"] == "macro"))
    monkeypatch.setattr(AppUpdaterModule.RemoteRuns, "IsRemoteRun", classmethod(lambda cls: state["busy"] == "remote"))
    return state


def _LastStatus(state) -> dict | None:
    return state["sent"][-1][1]["status"]


def test_ANewerReleaseShowsTheStripAndATrayToast(updater):
    AppUpdater.CheckOnLaunch()
    assert updater["lookups"] == [("AutomatonWorks/Test-Automaton", "Test-Automaton.exe")]
    status = _LastStatus(updater)
    assert "3.4.2" in status["text"]
    assert status["enabled"]
    assert len(updater["toasts"]) == 1


@pytest.mark.parametrize("latest", [RUNNING, "3.3.99"])
def test_TheSameOrAnOlderReleaseShowsNothing(updater, latest):
    updater["latest"] = latest
    AppUpdater.CheckOnLaunch()
    assert updater["sent"] == []
    assert updater["toasts"] == []


def test_ItLooksOnlyOncePerLaunch(updater):
    AppUpdater.CheckOnLaunch()
    AppUpdater.CheckOnLaunch()
    assert len(updater["lookups"]) == 1
    assert len(updater["toasts"]) == 1


def test_RunFromSourceItNeverLooks(updater, monkeypatch):
    monkeypatch.setattr(sys, "frozen", False)
    AppUpdater.CheckOnLaunch()
    assert updater["lookups"] == []


@pytest.mark.parametrize("arguments", [["--remote-launch", "dailies", "run-3"], ["--remote-macro", "farm", "run-3"],
                                       ["--remote-launch"]])
def test_AManagerRunOnTheCommandLineNeverLooks(updater, monkeypatch, arguments):
    monkeypatch.setattr(sys, "argv", [str(updater["exe"]), *arguments])
    AppUpdater.CheckOnLaunch()
    assert updater["lookups"] == []
    assert updater["toasts"] == []


def test_AFailedLookupShowsNothing(updater, monkeypatch):
    def Offline(repo, asset):
        raise OSError("HTTP Error 404")

    monkeypatch.setattr(AppUpdaterModule.Published, "LatestRelease", Offline)
    AppUpdater.CheckOnLaunch()
    assert updater["sent"] == []


def test_NothingInstallsWithoutTheClick(updater):
    AppUpdater.CheckOnLaunch()
    assert updater["exe"].read_bytes() == b"the running exe"
    assert updater["bootstrap"].restarts == 0


def test_UpdateSwapsTheExeAndRestarts(updater):
    AppUpdater.CheckOnLaunch()
    AppUpdater.Install()
    assert updater["exe"].read_bytes() == NEW_EXE
    assert ExeSwap.OldPath(updater["exe"]).read_bytes() == b"the running exe"
    assert updater["bootstrap"].restarts == 1


@pytest.mark.parametrize("running", ["macro", "remote"])
def test_UpdateIsRefusedWhileSomethingRuns(updater, running):
    AppUpdater.CheckOnLaunch()
    updater["busy"] = running
    AppUpdater.Install()
    assert not ExeSwap.DownloadPath(updater["exe"]).exists()
    assert updater["exe"].read_bytes() == b"the running exe"
    assert updater["bootstrap"].restarts == 0
    status = _LastStatus(updater)
    assert status["enabled"]
    assert status["button"] == "Try again"


@pytest.mark.parametrize("running", ["macro", "remote"])
def test_ARunThatStartsDuringTheDownloadKeepsTheRunningExe(updater, running):
    AppUpdater.CheckOnLaunch()
    updater["busyAfterDownload"] = running
    AppUpdater.Install()
    assert not ExeSwap.DownloadPath(updater["exe"]).exists()
    assert updater["exe"].read_bytes() == b"the running exe"
    assert updater["bootstrap"].restarts == 0


def test_TheNextLaunchRemovesThePreviousExe(updater):
    ExeSwap.OldPath(updater["exe"]).write_bytes(b"left from the update")
    AppUpdater.CheckOnLaunch()
    assert not ExeSwap.OldPath(updater["exe"]).exists()


def _CheckResult(state) -> str:
    kind, data = state["sent"][-1]
    assert kind == AppUpdaterModule.CHECK_RESULT_MESSAGE
    return data["text"]


def test_AHandCheckFindsTheNewerReleaseAndShowsTheStrip(updater):
    AppUpdater.CheckByHand()
    assert "3.4.2 is available" in _CheckResult(updater)
    statuses = [data["status"] for kind, data in updater["sent"] if kind == AppUpdaterModule.STATUS_MESSAGE]
    assert "3.4.2" in statuses[-1]["text"]
    assert updater["toasts"] == []


def _CheckButton(state) -> str:
    return state["sent"][-1][1]["update_button"]


def test_AHandCheckOffersTheUpdateOnlyWhenThereIsOneToInstall(updater, monkeypatch):
    AppUpdater.CheckByHand()
    assert _CheckButton(updater) == "Update"
    monkeypatch.setattr(AppUpdater, "_state", AppUpdaterModule.DOWNLOADING)
    AppUpdater.CheckByHand()
    assert _CheckButton(updater) == ""
    monkeypatch.setattr(AppUpdater, "_state", AppUpdaterModule.IDLE)
    updater["latest"] = RUNNING
    AppUpdater.CheckByHand()
    assert _CheckButton(updater) == ""


def test_AHandCheckSaysItIsUpToDate(updater):
    updater["latest"] = RUNNING
    AppUpdater.CheckByHand()
    assert _CheckResult(updater) == f"Test-Automaton {RUNNING} is the latest version."


def test_AHandCheckLooksAgainAfterTheLaunchCheck(updater):
    AppUpdater.CheckOnLaunch()
    AppUpdater.CheckByHand()
    assert len(updater["lookups"]) == 2


def test_AHandCheckSaysWhyTheLookupFailed(updater, monkeypatch):
    def Offline(repo, asset):
        raise OSError("HTTP Error 503")

    monkeypatch.setattr(AppUpdaterModule.Published, "LatestRelease", Offline)
    AppUpdater.CheckByHand()
    assert "HTTP Error 503" in _CheckResult(updater)


def test_AHandCheckFromSourceSaysOnlyTheExeUpdates(updater, monkeypatch):
    monkeypatch.setattr(sys, "frozen", False)
    AppUpdater.CheckByHand()
    assert updater["lookups"] == []
    assert _CheckResult(updater) == "Only the exe build updates itself."
