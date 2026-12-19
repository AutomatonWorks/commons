import sys
import threading
import types

import pytest
from HostStubs import App, Ini
from PySide6.QtWidgets import QApplication

from automaton_commons.gui import OverlayAccountCell
from automaton_commons.gui import StatusOverlay as StatusOverlayModule
from automaton_commons.gui.OverlayDarken import OverlayDarken
from automaton_commons.gui.StatusOverlay import StatusOverlay
from automaton_commons.i18n import Locale
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.screen.ResolutionWatch import ResolutionWatch
from automaton_commons.utils import FileHelper as FileHelperModule
from automaton_commons.utils.AccountSettings import AccountSettings
from automaton_commons.utils.AppVersion import AppVersion
from automaton_commons.utils.DevMode import DevMode
from automaton_commons.utils.FileHelper import FileHelper
from automaton_commons.utils.IniValidator import IniValidator
from automaton_commons.utils.Logger import Logger
from automaton_commons.utils.MacroStack import MacroStack, _Entry
from automaton_commons.utils.ModsToggle import ModsToggle
from yorha import TickCount

GAME_RECT = (100, 50, 1920, 1080)


def _FakeModule(monkeypatch, name, className, **methods):
    module = types.ModuleType(name)
    setattr(module, className, type(className, (), {key: staticmethod(fn) for key, fn in methods.items()}))
    monkeypatch.setitem(sys.modules, name, module)


@pytest.fixture
def overlay(qapp, monkeypatch):
    monkeypatch.setattr(FileHelperModule, "App", App)
    monkeypatch.setattr(FileHelperModule, "Ini", Ini)
    monkeypatch.setattr(Locale, "Lang_en", LangCommons_en)
    monkeypatch.setattr(AppVersion, "Get", staticmethod(lambda: "1.2.3"))
    _FakeModule(monkeypatch, "automaton_commons.utils.boss_key", "BossKey", register_hotkey=lambda: None)
    _FakeModule(monkeypatch, "automaton_commons.utils.game_audio", "GameAudio", register_hotkey=lambda: None, muted=lambda: "")
    monkeypatch.setattr(FileHelper, "GetGamePID", staticmethod(lambda: 4242))
    monkeypatch.setattr(StatusOverlayModule, "WinExist", lambda title: 1)
    monkeypatch.setattr(StatusOverlayModule, "IsAreaCovered", lambda hwnd, left, top, right, bottom: False)
    monkeypatch.setattr(StatusOverlayModule, "WinGetClientPos", lambda title: GAME_RECT)
    monkeypatch.setattr(OverlayAccountCell, "GetAspectRatio", lambda: "16:9")
    monkeypatch.setattr(AccountSettings, "Read", staticmethod(lambda key, default="", account="": default))
    monkeypatch.setattr(AccountSettings, "GetActive", staticmethod(lambda: 1))
    monkeypatch.setattr(ModsToggle, "Status", staticmethod(lambda: {"text": "", "level": ""}))
    monkeypatch.setattr(DevMode, "CaptureOverlay", staticmethod(lambda: False))
    monkeypatch.setattr(DevMode, "IsEnabledCached", staticmethod(lambda: False))
    monkeypatch.setattr(IniValidator, "MakeHotkey", staticmethod(lambda hotkeys, section=None: None))
    monkeypatch.setattr(ResolutionWatch, "Start", staticmethod(lambda: None))
    monkeypatch.setattr(Logger, "OnLog", None)
    StatusOverlay.ApplySettings()
    StatusOverlay.Start()
    StatusOverlay._disabled = False
    MacroStack._macros.append(_Entry("Dailies", TickCount(), ""))
    yield StatusOverlay
    MacroStack._macros.clear()
    MacroStack._step = ""
    MacroStack._lockText = ""
    StatusOverlay._timer.stop()
    for window in (StatusOverlay._main, StatusOverlay._pill):
        if window is not None:
            window.hide()
    StatusOverlay._main = StatusOverlay._pill = StatusOverlay._shown = None
    StatusOverlay._started = StatusOverlay._hidden = StatusOverlay._disabled = False
    StatusOverlay._suppressed = 0
    StatusOverlay._scale = 0
    StatusOverlay._captureApplied = None
    StatusOverlay._fields = {}


def _RunInWorker(fn):
    worker = threading.Thread(target=fn)
    worker.start()
    while worker.is_alive():
        QApplication.processEvents()
        worker.join(0.01)
    QApplication.processEvents()


def test_StripTextsAfterStepAndLock(overlay):
    overlay.Step("Claiming rewards")
    overlay.SetLock("Lock: Bounty")
    overlay.AddField("energy", lambda: "Energy 120")
    overlay.Refresh()
    assert overlay._cMacro.value == "Dailies"
    assert overlay._cStep.value == "Claiming rewards"
    assert overlay._cExtra.value == "Energy 120    Lock: Bounty"
    assert overlay._cState.value == "RUNNING"
    assert overlay._cTime.value.startswith("00:00:0")
    assert overlay._cVersion.value == "v1.2.3"
    assert overlay._cAccount.value == "Acc 1\n1920x1080 16:9"
    assert overlay._shown is overlay._main
    assert overlay._main.isVisible()


def test_WorkerCallsAreAppliedOnTheQtThread(overlay, monkeypatch):
    overlay.Refresh()
    threads = []
    showStrip = StatusOverlay._ShowStrip.__func__

    def Recording(cls, *args):
        threads.append(threading.current_thread())
        showStrip(cls, *args)

    monkeypatch.setattr(StatusOverlay, "_ShowStrip", classmethod(Recording))
    worker = threading.Thread(target=lambda: (overlay.Step("From worker"), overlay.Toggle()))
    worker.start()
    worker.join()
    assert overlay._shown is overlay._main
    QApplication.processEvents()
    assert overlay._shown is overlay._pill
    assert overlay._pill.isVisible() and (not overlay._main.isVisible())
    assert overlay._cStep.value == "From worker"
    assert threads == [threading.main_thread()]


def test_HideDuringFromWorkerHidesThenRestores(overlay):
    overlay.Refresh()
    seen = []
    _RunInWorker(lambda: seen.append(overlay.HideDuring(lambda: overlay._main.isVisible())))
    assert seen == [False]
    assert overlay._main.isVisible()


def test_ToggleVisibleHidesStripAndAllowsCapture(overlay):
    overlay.Refresh()
    overlay.ToggleVisible()
    assert not overlay._main.isVisible()
    assert overlay.CaptureAllowed()


def test_DarkenedNeverAllowsCapture(overlay, monkeypatch):
    monkeypatch.setattr(DevMode, "CaptureOverlay", staticmethod(lambda: True))
    monkeypatch.setattr(OverlayDarken, "_active", True)
    assert not overlay.CaptureAllowed()
