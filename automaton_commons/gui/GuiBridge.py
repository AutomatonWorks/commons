"""GuiBridge: the macro side's way into the GUI, in-process now.

The GUI lives on the Qt thread (automaton_gui.app.GuiHost). A request posts its Message there and
blocks the calling thread until the window answers through its reply callback; on the macro thread
that wait still honours stop and pause. Replies are dicts: the window's data plus "type".
Notifications the GUI sends on its own (settings_saved, lock_action, macro_refresh, macro_accounts, perf) go to the
callbacks in `on_notify`, run on a worker thread so the GUI never waits on macro-side work.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QThread, Signal

from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.ipc import Message
from yorha import ProcessExist, TargetError, TickCount, WaitEvent, WinActivate, WinExist


class _Invoker(QObject):
    """Runs callables on the thread it lives on (the Qt thread)."""

    call = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(self._Run)

    @staticmethod
    def _Run(fn: Callable[[], None]) -> None:
        fn()


class _Pending:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.reply: dict | str = ""


class GuiBridge:
    DefaultTimeout = 30000
    REPORT_OPEN_TIMEOUT_MS = 2000

    # Logging sink: (text, verbose) => ...; the app points it at Logger.log.
    LogFn: Callable[[str, bool], None] | None = None

    # Notifications from the GUI: type -> (data) => ... The app registers "settings_saved" / "lock_action" here.
    OnNotify: dict[str, Callable[[dict], None]] = {}

    _host = None
    _invoker: _Invoker | None = None
    # Requests whose window is up and waiting on the user (RequestWhileShown).
    _awaitingWindows: set[_Pending] = set()
    _notifyPool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gui-notify")

    @classmethod
    def Start(cls, host) -> None:
        """Called on the Qt thread once the GuiHost exists."""
        cls._host = host
        cls._invoker = _Invoker()

    @classmethod
    def IsConnected(cls) -> bool:
        return cls._host is not None

    @classmethod
    def OnGuiMessage(cls, message: Message) -> None:
        """GuiHost's notify: a message the GUI sends without a request."""
        if message.type == "perf":
            data = message.data
            # DEBUG like the macro side's PerfTimer: PerfMetrics is already the opt-in
            cls._Log(f"[PERF] python {data.get('label', '')}: {data.get('total', '')} ms ({data.get('laps', '')})")
            return
        callback = cls.OnNotify.get(message.type)
        if callback is None:
            cls._Log(f"unhandled notification: {message.type}")
            return
        cls._notifyPool.submit(cls._RunNotify, callback, message.data)

    @classmethod
    def _RunNotify(cls, callback: Callable[[dict], None], data: dict) -> None:
        try:
            callback(data)
        except Exception as error:
            cls._Log(f"notification handler raised: {error!r}")

    @classmethod
    def Send(cls, type_: str, data: dict | None = None) -> None:
        if not cls.IsConnected():
            cls._Log(f"Send dropped (no host): {type_}")
            return
        message = cls._Message(type_, data)
        cls._Post(lambda: cls._host.Handle(message, lambda kind, replyData: None))

    @classmethod
    def Request(cls, type_: str, data: dict | None = None, timeoutMs: int = -1):
        """Send a request and block until the window's reply. Returns the reply dict, or "" on timeout."""
        if not cls.IsConnected():
            cls._Log(f"Request dropped (no host): {type_}")
            return ""
        if timeoutMs < 0:
            timeoutMs = cls.DefaultTimeout
        return cls._Await(type_, data, timeoutMs)

    @classmethod
    def RequestWhileShown(cls, type_: str, data: dict | None = None):
        """Request for a window the user answers (menus, dialogs): no deadline, the window always
        answers when it closes. Returns "" when its opener failed."""
        if not cls.IsConnected():
            cls._Log(f"Request dropped (no host): {type_}")
            return ""
        return cls._Await(type_, data, None)

    @classmethod
    def _Await(cls, type_: str, data: dict | None, timeoutMs: int | None):
        pending = _Pending()
        message = cls._Message(type_, data)

        def Reply(kind: str, replyData: dict) -> None:
            if pending.done.is_set():
                return
            pending.reply = {**replyData, "type": kind}
            pending.done.set()

        def OpenOnGui() -> None:
            try:
                cls._host.Handle(message, Reply)
            except Exception as error:
                cls._Log(f"FAIL host handler for {type_} raised: {error!r}")
                pending.done.set()

        cls._Log(f"-> {type_}")
        waitsOnUser = timeoutMs is None
        if waitsOnUser:
            cls._awaitingWindows.add(pending)
        try:
            cls._Post(OpenOnGui)
            answered = cls._Wait(pending.done, timeoutMs)
        finally:
            cls._awaitingWindows.discard(pending)
        if not answered:
            cls._Log(f"FAIL request timeout: {type_}")
            return ""
        if isinstance(pending.reply, dict):
            cls._Log(f"<- reply: {pending.reply.get('type', '')}")
        return pending.reply

    @staticmethod
    def _OnQtThread() -> bool:
        app = QCoreApplication.instance()
        return (app is not None) and (QThread.currentThread() is app.thread())

    @classmethod
    def _Post(cls, fn: Callable[[], None]) -> None:
        if cls._OnQtThread():
            fn()
        else:
            cls._invoker.call.emit(fn)

    @classmethod
    def _Wait(cls, done: threading.Event, timeoutMs: int | None) -> bool:
        if not cls._OnQtThread():
            return WaitEvent(done, timeoutMs)
        # Asked from the Qt thread itself (a menu action): keep the GUI running while it waits.
        loop = QEventLoop()
        deadline = None if (timeoutMs is None) else (TickCount() + timeoutMs)
        while not done.is_set():
            if (deadline is not None) and (TickCount() >= deadline):
                return False
            loop.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 20)
        return True

    @classmethod
    def Confirm(cls, message: str, title: str = "", countdown: int = 0, icon: str = "", details: dict | None = None) -> bool:
        """An OK/Cancel confirmation; true on OK, false on Cancel/dismiss. countdown > 0 shows a live
        ticking timer that auto-confirms when it elapses; the user can still Cancel to abort.
        `details` is an optional {image, heading, subheading, rows, note} the window lays out itself."""
        if title == "":
            title = Locale.Get("gui.confirm.default_title")
        reply = cls.RequestWhileShown("show_confirm", {
            "title": title, "message": message, "icon": icon, "countdown": int(countdown),
            "details": details, "strings": cls.Strings(),
        })
        if reply == "":
            return False
        return int(reply.get("ok", 0)) != 0

    @classmethod
    def Alert(cls, message: str, title: str = "") -> None:
        """A single-OK notice; blocks until the user dismisses it."""
        if title == "":
            title = Locale.Get("gui.confirm.notice_title")
        cls.RequestWhileShown("show_alert", {"title": title, "message": message, "strings": cls.Strings()})

    @classmethod
    def AgentNotice(cls, title: str, heading: str, message: str, image: str = "", suggestionsTitle: str = "",
                    suggestions: list[dict] | None = None, timeoutMs: int = 0, imageMuted: bool = True,
                    selected: list[dict] | None = None) -> bool:
        """The rejected-character notice; blocks until it closes, true when timeoutMs (0 = none) closed it.
        imageMuted greys the portrait out: false when the character itself is fine. selected is for several chosen
        characters: {name, image, muted} each."""
        reply = cls.RequestWhileShown("show_agent_notice", {
            "title": title, "heading": heading, "message": message, "image": image, "image_muted": imageMuted,
            "selected": selected or [],
            "suggestions_title": suggestionsTitle, "suggestions": suggestions or [],
            "timeout_ms": int(timeoutMs), "strings": cls.Strings(),
        })
        if reply == "":
            return False
        return int(reply.get("timed_out", 0)) != 0

    @classmethod
    def Report(cls, payload: dict, plainText: str) -> None:
        """The structured end-of-macro report (payload built by ReportCore.payload). Waits until the window is
        open, never until it is closed, so an end action after it (sleep, shutdown) still runs and finds it on
        screen. plainText is the log copy."""
        cls._Log(plainText, True)
        if not cls.IsConnected():
            cls._Log("Send dropped (no host): show_report")
            return
        message = cls._Message("show_report", payload)
        opened = threading.Event()

        def OpenOnGui() -> None:
            try:
                cls._host.Handle(message, lambda kind, replyData: None)
            finally:
                opened.set()

        cls._Post(OpenOnGui)
        cls._Wait(opened, cls.REPORT_OPEN_TIMEOUT_MS)

    @classmethod
    def Quit(cls) -> None:
        if cls.IsConnected():
            cls._Post(lambda: QCoreApplication.instance().quit())
        cls._host = None

    # ---- reply accessors, kept so call sites read like the AHK ones ------------------

    @staticmethod
    def JsonStr(reply, key: str) -> str:
        if not isinstance(reply, dict):
            return ""
        value = reply.get(key, "")
        return "" if (value is None) else str(value)

    @staticmethod
    def JsonNum(reply, key: str):
        if not isinstance(reply, dict):
            return ""
        value = reply.get(key, "")
        return int(value) if isinstance(value, (bool, int, float)) else ""

    @staticmethod
    def Strings() -> dict[str, str]:
        """Every "gui.*" Locale string (id -> text). Shared by ConfigPayload's "strings" field and confirm/alert."""
        return dict(Locale.GuiStrings())

    @classmethod
    def WaitingOnWindow(cls) -> bool:
        """True while a menu or dialog is open and something is blocked on its answer."""
        return len(cls._awaitingWindows) > 0

    @classmethod
    def ActivateHostWindow(cls) -> None:
        """Brings the window the GUI is showing (a menu left behind the game) to the front."""
        hwnd = cls._host.ShownWindowHwnd() if cls.IsConnected() else 0
        if hwnd == 0:
            return
        try:
            WinActivate(hwnd)
        except TargetError:
            pass  # closed between the lookup and the activation

    # ---- internals -------------------------------------------------------------

    @classmethod
    def _Message(cls, type_: str, data: dict | None) -> Message:
        """Every show_* window gets the game's hwnd in its data, so the GUI can place it over the game."""
        data = dict(data or {})
        if type_.startswith("show_"):
            data = {"game_hwnd": cls._GameHwnd(), **data}
        return Message(type=type_, data=data)

    @staticmethod
    def _GameHwnd() -> int:
        """0 when the game is not running or has no visible window yet."""
        pid = FileHelper.GetGamePID()
        return WinExist(f"ahk_pid {pid}") if (pid and ProcessExist(pid)) else 0

    @classmethod
    def _Log(cls, text: str, verbose: bool = False) -> None:
        if cls.LogFn is not None:
            try:
                cls.LogFn(f"[GuiBridge] {text}", verbose)
            except Exception:
                pass
