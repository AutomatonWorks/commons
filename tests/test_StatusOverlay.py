import threading

import pytest
from HostStubs import App, Ini
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from automaton_commons.gui.overlay import OverlayAccountCell
from automaton_commons.gui.overlay import QueuePause as QueuePauseModule
from automaton_commons.gui.overlay import StatusOverlay as StatusOverlayModule
from automaton_commons.gui.overlay.OverlayDarken import OverlayDarken
from automaton_commons.gui.overlay.OverlayLegend import OverlayLegend
from automaton_commons.gui.overlay.OverlayMessage import OverlayMessage
from automaton_commons.gui.overlay.OverlayWindow import OverlayWindow
from automaton_commons.gui.overlay.QueuePause import QueuePause
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n import Locale
from automaton_commons.i18n.LangCommons_de import LangCommons_de
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.i18n.Locale import Locale as LocaleModule
from automaton_commons.screen.resolution.ResolutionWatch import ResolutionWatch
from automaton_commons.utils.audio.GameAudio import GameAudio
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.hotkeys.BossKey import BossKey
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.macros.MacroStack import MacroStack, _Entry
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_commons.utils.updates.AppVersion import AppVersion
from yorha import TickCount

GAME_RECT = (100, 50, 1920, 1080)


@pytest.fixture
def overlay(qapp, monkeypatch):
    monkeypatch.setattr(FileHelperModule, "App", App)
    monkeypatch.setattr(FileHelperModule, "Ini", Ini)
    monkeypatch.setattr(Locale, "Lang_en", LangCommons_en)
    monkeypatch.setattr(AppVersion, "Get", staticmethod(lambda: "1.2.3"))
    monkeypatch.setattr(BossKey, "RegisterHotkey", lambda: None)
    monkeypatch.setattr(GameAudio, "RegisterHotkey", lambda: None)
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
    # Windows refuses the offscreen windows, and that warning would take the strip's state
    monkeypatch.setattr(OverlayWindow, "SetDisplayAffinity", staticmethod(lambda window, affinity: None))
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


def test_WaitingShowsOverLogMessagesUntilItEnds(overlay):
    OverlayMessage.StartWaiting("Waiting for you")
    try:
        OverlayMessage.OnLog("something failed", LogLevel.ERROR)
        overlay._RefreshNow()
        assert (overlay._cState.value, overlay._stateColor) == ("WAITING", overlay.COLOR_WARNING)
        assert overlay._cMessage.value == "Waiting for you"
    finally:
        OverlayMessage.StopWaiting()
    OverlayMessage.ClearAttention()
    overlay._RefreshNow()
    assert (overlay._cState.value, overlay._cMessage.value) == ("RUNNING", "")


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


@pytest.fixture(name="paused")
def _Paused(overlay, monkeypatch):
    monkeypatch.setattr(QueuePauseModule, "WinActive", lambda title: 1)
    monkeypatch.setattr(QueuePause, "_key", "Ctrl+Shift+Enter")
    MacroStack._macros.clear()
    resumed = []
    QueuePause.Show("Alt 1", lambda: resumed.append(True))
    overlay.Refresh()
    yield resumed
    QueuePause.Dismiss()
    overlay.Refresh()


@pytest.mark.parametrize("toggle", ["Toggle", "ToggleVisible"])
def test_QueueFollowsTheStripWithoutLosingTheResumeHotkey(overlay, paused, toggle):
    switch = getattr(overlay, toggle)
    button = QueuePause._button
    QTest.mousePress(button, Qt.MouseButton.LeftButton)
    switch()
    assert (QueuePause._card is None) and (QueuePause._button is None)
    assert not button.frames.isActive()
    switch()
    assert QueuePause._card.isVisible() and QueuePause._button.isVisible()
    assert not paused
    switch()
    QueuePause.Resume()
    assert paused == [True]


def test_BothQueueWindowsFollowCaptureOverlay(overlay, paused, monkeypatch):
    affinities = {}
    monkeypatch.setattr(OverlayWindow, "SetDisplayAffinity", staticmethod(affinities.__setitem__))
    for capture in (True, False):
        monkeypatch.setattr(DevMode, "CaptureOverlay", staticmethod(lambda enabled=capture: enabled))
        overlay.Refresh()
        expected = OverlayWindow.WDA_NONE if capture else OverlayWindow.WDA_EXCLUDEFROMCAPTURE
        assert affinities[QueuePause._card] == affinities[QueuePause._button] == expected


def test_QueueHoldCancelsOnReleaseAndResumesOnlyOnce(paused, monkeypatch):
    button = QueuePause._button
    assert QueuePause._card.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert not (button.windowFlags() & Qt.WindowType.WindowTransparentForInput)
    assert any(line.value == "Ctrl+Shift+Enter" for line in button.texts)
    assert any(line.value == "Hold to continue queue" for line in button.texts)
    now = 100
    monkeypatch.setattr(QueuePauseModule, "TickCount", lambda: now)
    QTest.mousePress(button, Qt.MouseButton.LeftButton)
    now += 750
    button._Advance()
    assert 0 < button.fill.w < button.w
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton)
    assert (not paused) and (button.fill.w == 0) and (not button.frames.isActive())
    QTest.mousePress(button, Qt.MouseButton.LeftButton)
    now += 1500
    button._Advance()
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton)
    QueuePause.Resume()
    assert paused == [True]


def test_QueueControlsYieldToMacrosAndIgnoreOldHolds(overlay, paused):
    original = QueuePause._button.prompt
    MacroStack._macros.append(_Entry("Mail", TickCount(), ""))
    overlay.Refresh()
    assert QueuePause._button is None
    QueuePause.Resume()
    assert not paused
    MacroStack._macros.clear()
    QueuePause.Show("Alt 2", lambda: paused.append("Main"))
    QueuePause.Resume(original)
    assert not paused
    QueuePause.Resume()
    assert paused == ["Main"]
    QueuePause.Dismiss()
    overlay.Refresh()
    assert QueuePause._card is None


@pytest.mark.parametrize("texts", [LangCommons_en, LangCommons_de])
def test_KeyLegendsFitTheStripInEveryLanguage(overlay, monkeypatch, texts):
    monkeypatch.setattr(LocaleModule, "Get", classmethod(lambda cls, id_: texts.STRINGS[id_]))
    monkeypatch.setattr(OverlayLegend, "_keys", {"reset": "Insert", "kill": "Alt+Delete", "fold": "End",
                                                 "hide": "Shift+F10", "darken": "Shift+F11"})
    overlay._Build(1)
    overlay._Update(1920, 1080)
    assert OverlayWindow.TextWidth(overlay._cHints, overlay._cHints.value) <= overlay._cHints.w
    assert min(overlay._cHintsOverlay.x, overlay._cHintsDarken.x) >= (overlay._cVersion.x + overlay._cVersion.w)
