"""StatusOverlay: click-through status strip at the top center of the game window.
Shown only while the game is the active window. Excluded from screen capture, so
pixel reads and OCR never see it; HideDuring covers a read that still collides.

  start()                 registers OverlayHK (fold) and OverlayHideHK (hide), has OverlayDarken, BossKey and GameAudio register theirs, and starts the timer.
  RunMacro(label, fn)    marks fn as the active macro; a nested call shows up as the step (MacroStack).
  step(text)              current step under the macro name (MacroStack).
  SetLock(text)          lock cell, cleared when the outermost macro ends (MacroStack).
  AddField(id, getter)   extra line under the timer, getter returns "" to hide it.
  toggle()                collapse to a pill / expand.
  ToggleVisible()        hide / show the whole overlay, pill included; starts from the conf's overlay_enabled.
  FlashReloaded()        the idle state reads RELOADED for RELOADED_MS (a reload that only stopped the macros).
  HideDuring(fn)         hides the overlay while fn runs.

The account cell text is OverlayAccountCell, the state cells after the account name (mods, SetToggle, mute) are OverlayIndicators, the key
legends OverlayLegend, the colored message line OverlayMessage, and the card at the center of
the game window is OverlayNotice. start() also starts ResolutionWatch.

Threads: start() runs on the Qt thread and every widget lives there; a QTimer repaints from MacroStack every
TICK_MS, so the strip keeps moving while the macro thread works or sleeps. The rest of the API may be called
from any thread: the flags change under a lock and widget work is posted to the Qt thread through a queued signal.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, QTimer, Signal

from automaton_commons.gui.overlay.OverlayAccountCell import OverlayAccountCell
from automaton_commons.gui.overlay.OverlayDarken import OverlayDarken
from automaton_commons.gui.overlay.OverlayIndicators import OverlayIndicators
from automaton_commons.gui.overlay.OverlayLegend import OverlayLegend
from automaton_commons.gui.overlay.OverlayMessage import OverlayMessage
from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.gui.overlay.OverlayWindow import OverlayCanvas, OverlayText, OverlayWindow
from automaton_commons.i18n.Locale import Locale
from automaton_commons.screen.resolution.ResolutionWatch import ResolutionWatch
from automaton_commons.screen.window.GameOcclusion import IsAreaCovered
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.macros.MacroStack import MacroStack
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_commons.utils.updates.AppVersion import AppVersion
from yorha import Sleep, Suspended, TargetError, TickCount, WaitEvent, WinExist, WinGetClientPos
from yorha import Win32Api as api


class _Invoker(QObject):
    call = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(self._Run, Qt.ConnectionType.QueuedConnection)

    @staticmethod
    def _Run(fn: Callable[[], None]) -> None:
        fn()


class StatusOverlay:
    BASE_HEIGHT = 1080
    WIDTH = 1200
    HEIGHT = 40
    DETAIL_WIDTH = 620
    DETAIL_HEIGHT = 74
    PILL_WIDTH = 110
    PILL_HEIGHT = 26
    TOP_MARGIN = 6
    TICK_MS = 250
    RELOADED_MS = 2000
    # Above the P10 hotkeys (relog, account switch, reset), or the timer cannot interrupt their threads
    TIMER_PRIORITY = 20
    OPACITY = 210
    CORNER_RADIUS = 6

    COLOR_BG = "1a1a2e"
    COLOR_TEXT = "E6E8EF"
    COLOR_DIM = "9AA0B4"
    COLOR_RUNNING = "5ee6c0"
    COLOR_WARNING = "F5C451"
    COLOR_ERROR = "FF6B6B"
    COLOR_IDLE = "6B7280"

    _fields: dict[str, Callable[[], str]] = {}
    _hidden = False
    _disabled = False
    _suppressed = 0
    _started = False
    _captureApplied = None
    _scale = 0
    _shown: OverlayCanvas | None = None
    _x = 0
    _y = 0
    _stateColor = ""
    _cAccountX = 0
    _centerW = 0
    _dirty = False
    _reloadedUntil = 0

    _main: OverlayCanvas | None = None
    _detailLeft = 0
    _detailWidth = 0
    _detailHeight = 0
    _shownHeight = 0
    _pill: OverlayCanvas | None = None
    _bar: OverlayText | None = None
    _cAccount: OverlayText | None = None
    _cExtra: OverlayText | None = None
    _cTime: OverlayText | None = None
    _cVersion: OverlayText | None = None
    _cState: OverlayText | None = None
    _cStateTwoLine: OverlayText | None = None
    _cMacro: OverlayText | None = None
    _cStep: OverlayText | None = None
    _cMessage: OverlayText | None = None
    _cHints: OverlayText | None = None
    _cHintsOverlay: OverlayText | None = None
    _cHintsDarken: OverlayText | None = None
    _cPill: OverlayText | None = None
    _width = 0
    _pillWidth = 0
    _height = 0
    _pillHeight = 0

    _lock = threading.RLock()
    _invoker: _Invoker | None = None
    _timer: QTimer | None = None

    @classmethod
    def Start(cls) -> None:
        Logger.OnLog = lambda message, level: OverlayMessage.OnLog(message, level)
        ResolutionWatch.Start()
        cls._timer = QTimer(timeout=cls._RefreshNow, interval=cls.TICK_MS)
        cls._timer.start()
        cls._started = True

    # On/off, the overlay's hotkeys and the key names its legend shows; a settings save runs it again.
    @classmethod
    def ApplySettings(cls) -> None:
        from automaton_commons.utils.audio.GameAudio import GameAudio
        from automaton_commons.utils.hotkeys.BossKey import BossKey
        confFile = FileHelper.GetConfFileLocation()
        cls._disabled = not IniValidator.ValidateBool(IniRead(confFile, FileHelperModule.Ini.Config.Section.GENERAL, "overlay_enabled", 1))
        fold = OverlayLegend.Hotkey("fold")
        hide = OverlayLegend.Hotkey("hide")
        IniValidator.MakeHotkey([
            {"name": fold["name"], "default": fold["default"], "opt": "P10 T1", "func": lambda *_: StatusOverlay.Toggle()},
            {"name": hide["name"], "default": hide["default"], "opt": "P10 T1", "func": lambda *_: StatusOverlay.ToggleVisible()},
        ])
        OverlayDarken.RegisterHotkey()
        BossKey.RegisterHotkey()
        GameAudio.RegisterHotkey()
        OverlayLegend.Load()

    @staticmethod
    def RunMacro(label: str, fn: Callable[[], object]):
        return MacroStack.RunMacro(label, fn)

    @staticmethod
    def Step(text: str) -> None:
        MacroStack.Step(text)

    @staticmethod
    def SetLock(text: str) -> None:
        MacroStack.SetLock(text)

    @classmethod
    def AddField(cls, id_: str, getter: Callable[[], str]) -> None:
        with cls._lock:
            cls._fields[id_] = getter

    @classmethod
    def Toggle(cls) -> None:
        with cls._lock:
            cls._hidden = not cls._hidden
        cls.Refresh()

    # A reload that only stops the macros leaves the strip as it was; this shows it did something.
    @classmethod
    def FlashReloaded(cls) -> None:
        cls._reloadedUntil = TickCount() + cls.RELOADED_MS
        cls.Refresh()

    @classmethod
    def ToggleVisible(cls) -> None:
        with cls._lock:
            cls._disabled = not cls._disabled
        cls.Refresh()

    @classmethod
    def HideDuring(cls, fn: Callable[[], object]):
        with cls._lock:
            cls._suppressed += 1
        try:
            cls._RefreshAndWait()
            Sleep(16)
            return fn()
        finally:
            with cls._lock:
                cls._suppressed -= 1
            cls.Refresh()

    @classmethod
    def Refresh(cls) -> None:
        cls._Post(cls._RefreshNow)

    # Off while Dev's CaptureOverlay is on, and while the overlay is switched off, because NVIDIA
    # refuses to record while a capture-excluded window exists.
    # The bar or pill on screen; other overlays go below it.
    @classmethod
    def ShownWindow(cls) -> OverlayCanvas | None:
        return cls._shown

    # Never while darkened: the darken window is always excluded, so anything captured on top of it
    # would be the only thing the bot reads.
    @classmethod
    def CaptureAllowed(cls) -> bool:
        return (DevMode.CaptureOverlay() or cls._disabled) and (not OverlayDarken.Active())

    @staticmethod
    def _OnQtThread() -> bool:
        app = QCoreApplication.instance()
        return (app is None) or (QThread.currentThread() is app.thread())

    @classmethod
    def _Post(cls, fn: Callable[[], None]) -> None:
        if cls._OnQtThread():
            fn()
            return
        with cls._lock:
            if cls._invoker is None:
                invoker = _Invoker()
                invoker.moveToThread(QCoreApplication.instance().thread())
                cls._invoker = invoker
        cls._invoker.call.emit(fn)

    @classmethod
    def _RefreshAndWait(cls) -> None:
        """refresh(), and from another thread wait until the Qt thread ran it, so the overlay is gone before fn reads."""
        if cls._OnQtThread():
            cls._RefreshNow()
            return
        done = threading.Event()

        def Run() -> None:
            try:
                cls._RefreshNow()
            finally:
                done.set()

        cls._Post(Run)
        WaitEvent(done)

    @classmethod
    def _GameClientPos(cls):
        """The game's client rect while it is on screen (active or not) and nothing suppresses the overlay, else None."""
        pid = FileHelper.GetGamePID()
        with cls._lock:
            suppressed = cls._suppressed
        hwnd = WinExist(f"ahk_pid {pid}") if pid else 0
        if (not hwnd) or (suppressed > 0) or api.IsIconic(hwnd):
            return None
        try:
            return WinGetClientPos(hwnd)
        except TargetError:
            return None

    # Another window over the strip's spot: the strip would be drawn on top of it, so it stays hidden.
    @classmethod
    def _StripCovered(cls, clientX: int, clientY: int, clientW: int) -> bool:
        left = clientX + ((clientW - cls._width) // 2)
        bottom = clientY + round(cls.TOP_MARGIN * cls._scale) + cls._height + cls._detailHeight
        return IsAreaCovered(WinExist(f"ahk_pid {FileHelper.GetGamePID()}"), left, clientY, left + cls._width, bottom)

    @classmethod
    def _RefreshNow(cls) -> None:
        if not cls._started:
            return
        cls._SyncCapture()
        client = cls._GameClientPos()
        if client is None:
            cls._HideAll()
            return
        clientX, clientY, clientW, clientH = client

        scale = clientH / cls.BASE_HEIGHT
        if (not cls._main) or (abs(scale - cls._scale) > 0.01):
            cls._Build(scale)
        cls._Update(clientW, clientH)
        if cls._StripCovered(clientX, clientY, clientW):
            cls._HideAll()
            return
        if OverlayDarken.Active():
            cls._ShowDarkened(clientX, clientY, clientW, clientH, scale)
            return
        OverlayDarken.Hide()
        if cls._disabled:
            cls._HideStrip()
            return
        cls._ShowStrip(clientX, clientY, clientW)
        OverlayNotice.Update(clientX, clientY, clientW, clientH, scale)

    @classmethod
    def _ShowStrip(cls, clientX: int, clientY: int, clientW: int) -> None:
        with cls._lock:
            hidden = cls._hidden
        withDetail = (not hidden) and MacroStack.Running()
        target = cls._pill if hidden else cls._main
        width = cls._pillWidth if hidden else cls._width
        height = cls._pillHeight if hidden else (cls._height + (cls._detailHeight if withDetail else 0))
        x = clientX + ((clientW - width) // 2)
        y = clientY + round(cls.TOP_MARGIN * cls._scale)
        if (cls._shown is not target) or (x != cls._x) or (y != cls._y) or (height != cls._shownHeight):
            (cls._main if hidden else cls._pill).hide()
            OverlayWindow.Show(target, x, y, width, height)
            if hidden:
                OverlayWindow.Round(target, width, height, cls._scale)
            else:
                OverlayWindow.RoundWithPanel(cls._main, cls._width, cls._height, cls._detailLeft, cls._detailWidth,
                                               (cls._detailHeight if withDetail else 0), cls._scale)
            cls._shown = target
            cls._x = x
            cls._y = y
            cls._shownHeight = height

    # State, mute, macro, step, message and the darken key stay where the strip draws them, on black.
    @classmethod
    def _ShowDarkened(cls, clientX: int, clientY: int, clientW: int, clientH: int, scale: float) -> None:
        cls._HideStrip()
        message = OverlayMessage.Current() if MacroStack.Running() else ""
        messageColor = cls.COLOR_WARNING if (message and (message[1] == LogLevel.WARN)) else cls.COLOR_ERROR
        mute = OverlayIndicators.MuteCell()
        OverlayDarken.Update(clientX, clientY, clientW, clientH, clientX + ((clientW - cls._width) // 2),
                             clientY + round(cls.TOP_MARGIN * scale), [
            {"control": cls._cState, "text": cls._cState.value, "color": cls._stateColor, "align": "Center", "vcenter": True},
            {"control": cls._cStateTwoLine, "text": cls._cStateTwoLine.value, "color": cls._stateColor, "align": "Center", "vcenter": False},
            {"control": mute["control"], "text": mute["text"], "color": (mute["color"] or cls.COLOR_DIM), "align": "Left", "vcenter": True},
            {"control": cls._cMacro, "text": cls._cMacro.value, "color": cls.COLOR_TEXT, "align": "Center", "vcenter": True},
            {"control": cls._cStep, "text": cls._cStep.value, "color": cls.COLOR_DIM, "align": "Center", "vcenter": True},
            {"control": cls._cMessage, "text": (message[0] if message else ""), "color": messageColor, "align": "Center", "vcenter": True},
            {"control": cls._cHintsDarken, "text": "[" + OverlayLegend.Key("darken") + "] " + Locale.Get("overlay.darken.disable"),
             "color": cls.COLOR_DIM, "align": "Left", "vcenter": True},
        ])

    @classmethod
    def _HideAll(cls) -> None:
        OverlayDarken.Hide()
        cls._HideStrip()

    @classmethod
    def _HideStrip(cls) -> None:
        OverlayNotice.Hide()
        if cls._shown:
            cls._main.hide()
            cls._pill.hide()
            cls._shown = None

    @classmethod
    def _Build(cls, scale: float) -> None:
        cls._HideAll()
        if cls._main:
            cls._main.deleteLater()
            cls._pill.deleteLater()
        cls._scale = scale
        cls._shown = None

        def Px(value: float) -> int:
            return round(value * scale)

        def Font(size: int) -> int:
            return max(8, Px(size))

        cls._width = Px(cls.WIDTH)
        cls._height = Px(cls.HEIGHT)
        cls._detailWidth = Px(cls.DETAIL_WIDTH)
        cls._detailHeight = Px(cls.DETAIL_HEIGHT)
        cls._detailLeft = (cls._width - cls._detailWidth) // 2
        cls._pillWidth = Px(cls.PILL_WIDTH)
        cls._pillHeight = Px(cls.PILL_HEIGHT)
        pad = Px(12)
        stateWidth = Px(130)
        cls._centerW = cls._detailWidth - (2 * pad)
        height = cls._height

        g = OverlayWindow.New()
        cls._bar = g.AddText(0, 0, cls._width, Px(3), background=cls.COLOR_IDLE)

        g.SetFont(Font(9), False, cls.COLOR_DIM, "Segoe UI")
        cls._cHints = g.AddText(pad, 0, Px(240), height, vcenter=True)
        cls._cAccountX = Px(262)
        cls._cAccount = g.AddText(cls._cAccountX, Px(4), Px(215), Px(32))
        OverlayIndicators.Build(g, scale)
        cls._cExtra = g.AddText(Px(668), 0, Px(128), height, "Right", True)
        cls._cTime = g.AddText(Px(802), 0, Px(64), height, "Right", True)
        cls._cVersion = g.AddText(Px(870), 0, Px(50), height, "Right", True)
        cls._cHintsOverlay = g.AddText(0, Px(4), 0, Px(16), vcenter=True)
        cls._cHintsDarken = g.AddText(0, Px(20), 0, Px(16), vcenter=True)
        OverlayLegend.PlaceRows([
            {"control": cls._cHintsOverlay, "ids": ["fold", "hide"]},
            {"control": cls._cHintsDarken, "ids": ["darken"]},
        ], cls._width - pad)

        g.SetFont(Font(12), True, cls.COLOR_IDLE, "Segoe UI")
        cls._cState = g.AddText((cls._width - stateWidth) // 2, 0, stateWidth, height, "Center", True)
        # Same cell for labels too long for one line at 12pt; vertical centering is single-line only, so no row style.
        g.SetFont(Font(9), True, cls.COLOR_IDLE, "Segoe UI")
        cls._cStateTwoLine = g.AddText((cls._width - stateWidth) // 2, Px(4), stateWidth, Px(32), "Center")

        cls._BuildDetail(g, Px, Font, pad)
        cls._main = g

        p = OverlayWindow.New()
        p.SetFont(Font(10), True, cls.COLOR_TEXT, "Segoe UI")
        cls._cPill = p.AddText(0, 0, cls._pillWidth, cls._pillHeight, "Center", True)
        cls._pill = p
        cls._stateColor = ""

    # The panel under the strip while a macro runs: macro name, step and message.
    @classmethod
    def _BuildDetail(cls, g: OverlayCanvas, px, font, pad: int) -> None:
        detailX = cls._detailLeft + pad
        g.SetFont(font(15), True, cls.COLOR_TEXT, "Segoe UI")
        cls._cMacro = g.AddText(detailX, cls._height + px(6), cls._centerW, px(26), "Center", True)
        g.SetFont(font(10), False, cls.COLOR_DIM, "Segoe UI")
        cls._cStep = g.AddText(detailX, cls._height + px(32), cls._centerW, px(17), "Center", True)
        g.SetFont(font(9), False, cls.COLOR_WARNING, "Segoe UI")
        cls._cMessage = g.AddText(detailX, cls._height + px(52), cls._centerW, px(16), "Center", True)

    @classmethod
    def _SyncCapture(cls) -> None:
        capture = cls.CaptureAllowed()
        if (capture == cls._captureApplied) and (not OverlayWindow.ExcludeFailed(cls._shown)):
            return
        cls._captureApplied = capture
        for overlayGui in [cls._main, cls._pill, OverlayNotice.window]:
            if overlayGui is not None:
                OverlayWindow.ApplyCaptureAffinity(overlayGui)

    @classmethod
    def _State(cls) -> list:
        if Suspended():
            return [Locale.Get("overlay.state.paused"), cls.COLOR_WARNING]
        if ResolutionWatch.Unsupported != "":
            return [Locale.Get("overlay.state.unsupported_resolution"), cls.COLOR_ERROR]
        if not MacroStack.Running():
            if TickCount() < cls._reloadedUntil:
                return [Locale.Get("overlay.state.reloaded"), cls.COLOR_RUNNING]
            return [Locale.Get("overlay.state.idle"), cls.COLOR_IDLE]
        if OverlayMessage.IsWaiting():
            return [Locale.Get("overlay.state.waiting"), cls.COLOR_WARNING]
        message = OverlayMessage.Current()
        if message:
            warning = [Locale.Get("overlay.state.warning"), cls.COLOR_WARNING]
            return warning if (message[1] == LogLevel.WARN) else [Locale.Get("overlay.state.error"), cls.COLOR_ERROR]
        return [Locale.Get("overlay.state.running"), cls.COLOR_RUNNING]

    @classmethod
    def _Update(cls, clientW: int, clientH: int) -> None:
        state = cls._State()
        color = state[1]
        macro = MacroStack.Label()
        step = MacroStack.StepText()

        if color != cls._stateColor:
            cls._stateColor = color
            cls._bar.background = color
            cls._cState.SetColor(color)
            cls._cStateTwoLine.SetColor(color)
            cls._cPill.SetColor(color)
            cls._dirty = True
        twoLine = "\n" in state[0]
        cls._SetText(cls._cState, "" if twoLine else state[0])
        cls._SetText(cls._cStateTwoLine, state[0] if twoLine else "")
        cls._SetText(cls._cMacro, macro)
        cls._SetText(cls._cStep, step)
        cls._Spread(cls._cMacro, macro)
        cls._Spread(cls._cStep, step)
        cls._SetText(cls._cPill, "[" + OverlayLegend.Key("fold") + "] " + Locale.Get("overlay.pill.show"))
        cls._SetText(cls._cAccount, OverlayAccountCell.Text(clientW, clientH))
        indicatorsX = (cls._cAccountX + OverlayWindow.TextWidth(cls._cAccount, OverlayAccountCell.AccountLine())
                        + round(OverlayIndicators.GAP * cls._scale))
        if OverlayIndicators.Update(indicatorsX):
            cls._dirty = True
        cls._SetText(cls._cExtra, cls._ExtraText())
        cls._SetText(cls._cTime, cls._TimerText())
        cls._SetText(cls._cVersion, "v" + AppVersion.Get())
        cls._SetText(cls._cHints, OverlayLegend.Line(["reset", "kill"]))
        message = OverlayMessage.Current()
        if message:
            cls._cMessage.SetColor(cls.COLOR_WARNING if (message[1] == LogLevel.WARN) else cls.COLOR_ERROR)
            cls._SetText(cls._cMessage, message[0])
        else:
            cls._SetText(cls._cMessage, "")

        if cls._dirty:
            cls._dirty = False
            cls._main.update()
            cls._pill.update()

    @classmethod
    def _Spread(cls, control: OverlayText, text: str) -> None:
        spreadWidth = min(cls._detailWidth, max(cls._centerW, OverlayWindow.TextWidth(control, text) + round(12 * cls._scale)))
        currentX, _currentY, currentWidth, _currentH = control.GetPos()
        spreadX = cls._detailLeft + ((cls._detailWidth - spreadWidth) // 2)
        if (spreadWidth != currentWidth) or (spreadX != currentX):
            control.Move(spreadX, None, spreadWidth)
            cls._dirty = True

    @classmethod
    def _SetText(cls, control: OverlayText, text: str) -> None:
        if control.value != text:
            control.value = text
            cls._dirty = True

    @staticmethod
    def _TimerText() -> str:
        if not MacroStack.Running():
            return "--:--:--"
        elapsed = (TickCount() - MacroStack.StartTick()) // 1000
        return f"{elapsed // 3600:02}:{(elapsed // 60) % 60:02}:{elapsed % 60:02}"

    @classmethod
    def _ExtraText(cls) -> str:
        with cls._lock:
            getters = list(cls._fields.values())
        parts = [value for value in (getter() for getter in getters) if (value != "")]
        lockText = MacroStack.LockText()
        if lockText != "":
            parts.append(lockText)
        return "    ".join(parts)
