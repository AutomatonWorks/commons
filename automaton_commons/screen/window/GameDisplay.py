"""GameDisplay: the running game's monitor, size and frame, for the macro menu's Display box.
Works on the live window only: launch_display, launch_resolution and launch_borderless are never read or written.

  State()        what the box shows
  StartWatch()   State(), and from then on every change of it goes to the open menu until StopWatch()
  Change(data)   applies one pick: {"monitor": path}, {"resolution": "WxH"} or {"borderless": bool}
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from automaton_commons.i18n.Locale import Locale
from automaton_commons.screen.capture.LibScreen import IsGameMinimized, SupportedResolutions
from automaton_commons.screen.resolution.ResolutionWatch import ResolutionWatch
from automaton_commons.screen.window.GameFocus import GameWindow
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay
from automaton_commons.utils.macros.MacroStack import MacroStack
from yorha import (
    MonitorGet,
    MonitorGetCount,
    Send,
    SetTimer,
    Sleep,
    TargetError,
    TickCount,
    WinActivate,
    WinGetClientPos,
    WinGetPos,
    WinGetStyle,
    WinMove,
    WinSetStyle,
    WinWaitActive,
)

WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
FRAME_STYLES = WS_CAPTION | WS_SYSMENU | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
# no thick frame and no maximize box: dragging the border would give an unsupported size
WINDOWED_STYLES = WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX


@dataclass(frozen=True)
class Placement:
    monitor: int
    width: int
    height: int
    borderless: bool


class GameDisplay:
    # a fullscreen game takes the new size and snaps back a moment later
    HOLD_MS = 1500
    # a mismatch shorter than this is the game still taking the size
    MISMATCH_MS = 300
    LEAVE_FULLSCREEN_MS = 3000
    PLACE_ATTEMPTS = 3
    ACTIVATE_WAIT_S = 2
    POLL_MS = 100
    WATCH_MS = 500

    _sent: dict = {}

    @classmethod
    def State(cls) -> dict:
        current = cls._Current()
        if current is None:
            return {"running": False, "busy": False, "minimized": IsGameMinimized()}
        return {"running": True, "busy": MacroStack.Active(), "monitor": LaunchDisplay.MonitorPath(current.monitor),
                "resolution": f"{current.width}x{current.height}", "borderless": current.borderless,
                "fillsMonitor": cls._FillsMonitor(current)}

    @classmethod
    def StartWatch(cls) -> dict:
        cls._sent = cls.State()
        SetTimer(cls._Watch, cls.WATCH_MS)
        return cls._sent

    @classmethod
    def StopWatch(cls) -> None:
        SetTimer(cls._Watch, 0)

    @classmethod
    def _Watch(cls) -> None:
        # the end of a change sends its own state, and an earlier one would free the box too soon
        if MacroStack.GameResizing.locked():
            return
        if cls.State() != cls._sent:
            cls._SendState()

    @classmethod
    def _SendState(cls) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        cls._sent = cls.State()
        GuiBridge.Send("game_window", cls._sent)

    # True when the game's window ended up as asked. A macro clicks at the size it started with, so none may run,
    # and one started meanwhile waits for the lock.
    @classmethod
    def Change(cls, data: dict) -> bool:
        with MacroStack.GameResizing:
            current = cls._Current()
            if (current is None) or MacroStack.Active():
                return True
            target = cls._Target(current, data)
            if target is None:
                return False
            if target == current:
                return True
            LaunchDisplay.CancelPlaceWindow()
            ResolutionWatch.Paused = True
            try:
                return cls._Apply(target, "monitor" in data)
            except TargetError:
                Logger.Log("The game window closed while it was being resized", LogLevel.DEBUG)
                return True
            finally:
                ResolutionWatch.Paused = False

    @classmethod
    def _Current(cls) -> Placement | None:
        hwnd = GameWindow()
        if (not hwnd) or IsGameMinimized():
            return None
        try:
            x, y, width, height = WinGetClientPos(hwnd)
            borderless = (WinGetStyle(hwnd) & WS_CAPTION) != WS_CAPTION
        except TargetError:
            return None
        return Placement(cls._MonitorUnder(x + (width // 2), y + (height // 2)), width, height, borderless)

    @staticmethod
    def _MonitorUnder(x: int, y: int) -> int:
        for index in range(1, MonitorGetCount() + 1):
            left, top, right, bottom = MonitorGet(index)
            if (x >= left) and (x < right) and (y >= top) and (y < bottom):
                return index
        return 1

    @classmethod
    def _Target(cls, current: Placement, data: dict) -> Placement | None:
        target = current
        if "monitor" in data:
            index = LaunchDisplay.MonitorAt(str(data["monitor"]))
            if not index:
                Logger.Log(f"Game window: monitor not connected: {data['monitor']}", LogLevel.ERROR)
                return None
            if index == current.monitor:
                return current
            size = cls._LargestSize(index)
            if size is None:
                Logger.Log(f"Game window: monitor {index} is too small for every supported resolution", LogLevel.ERROR)
                return None
            target = replace(target, monitor=index, width=size[0], height=size[1])
        if "resolution" in data:
            size = re.fullmatch(r"(\d+)x(\d+)", str(data["resolution"]))
            target = replace(target, width=int(size[1]), height=int(size[2]))
        if "borderless" in data:
            target = replace(target, borderless=bool(data["borderless"]))
        # a title bar has no room there and would push the picture off the monitor
        if cls._FillsMonitor(target):
            target = replace(target, borderless=True)
        return target

    # The largest supported size that fits: on a monitor with a supported size, what a fullscreen game takes there anyway.
    @staticmethod
    def _LargestSize(monitor: int) -> tuple[int, int] | None:
        left, top, right, bottom = MonitorGet(monitor)
        fitting = [(w, h) for w, h in SupportedResolutions.GetAll() if (w <= (right - left)) and (h <= (bottom - top))]
        return max(fitting, key=lambda size: size[0] * size[1], default=None)

    @staticmethod
    def _FillsMonitor(placement: Placement) -> bool:
        _left, top, _right, bottom = MonitorGet(placement.monitor)
        return placement.height >= (bottom - top)

    @classmethod
    def _Apply(cls, target: Placement, changesMonitor: bool) -> bool:
        hwnd = GameWindow()
        if not hwnd:
            return True
        Logger.Log(f"Game window: {target.width}x{target.height} on monitor {target.monitor}, "
                   f"borderless {target.borderless}", LogLevel.DEBUG)
        wanted = cls._Place(hwnd, target)
        if changesMonitor:
            # before the wait below, which would leave the mouse and the menu behind for seconds
            cls._BringAlong(hwnd)
        if cls._Holds(hwnd, wanted):
            return True
        Logger.Log(f"Game window: the size did not hold ({WinGetClientPos(hwnd)}), leaving fullscreen first", LogLevel.DEBUG)
        cls._LeaveFullscreen(hwnd)
        # Unity can size its window once more after the switch
        for _ in range(cls.PLACE_ATTEMPTS):
            if cls._Holds(hwnd, cls._Place(hwnd, target)):
                return True
        Logger.Log(f"Game window: the game did not take {target.width}x{target.height}, it is at {WinGetClientPos(hwnd)}",
                   LogLevel.ERROR)
        return False

    @classmethod
    def _Place(cls, hwnd: int, target: Placement) -> tuple[int, int, int, int]:
        style = WinGetStyle(hwnd) & ~(FRAME_STYLES | WS_POPUP)
        style |= WS_POPUP if target.borderless else WINDOWED_STYLES
        if style != WinGetStyle(hwnd):
            WinSetStyle(style, hwnd)
        wanted = cls._Move(hwnd, target)
        if WinGetClientPos(hwnd) != wanted:
            # the frame changes size on a monitor with another scale
            wanted = cls._Move(hwnd, target)
        return wanted

    # True when the picture stays there for HOLD_MS.
    @classmethod
    def _Holds(cls, hwnd: int, wanted: tuple[int, int, int, int]) -> bool:
        deadline = TickCount() + cls.HOLD_MS
        matchedAt = TickCount()
        while TickCount() < deadline:
            if WinGetClientPos(hwnd) == wanted:
                matchedAt = TickCount()
            elif (TickCount() - matchedAt) >= cls.MISMATCH_MS:
                return False
            Sleep(cls.POLL_MS)
        return WinGetClientPos(hwnd) == wanted

    # Centers the picture on the monitor, lower when the title bar needs the room; returns where it should be.
    @staticmethod
    def _Move(hwnd: int, target: Placement) -> tuple[int, int, int, int]:
        left, top, right, bottom = MonitorGet(target.monitor)
        outerX, outerY, outerW, outerH = WinGetPos(hwnd)
        clientX, clientY, clientW, clientH = WinGetClientPos(hwnd)
        frameLeft = clientX - outerX
        frameTop = clientY - outerY
        x = left + (((right - left) - target.width) // 2)
        y = max(top + (((bottom - top) - target.height) // 2), top + frameTop)
        WinMove(x - frameLeft, y - frameTop, target.width + (outerW - clientW), target.height + (outerH - clientH), hwnd)
        return x, y, target.width, target.height

    # Alt+Enter is Unity's own switch, and it takes real keys: the game has to be in front for it.
    @classmethod
    def _LeaveFullscreen(cls, hwnd: int) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        WinActivate(hwnd)
        WinWaitActive(hwnd, cls.ACTIVATE_WAIT_S)
        Send("!{Enter}")
        deadline = TickCount() + cls.LEAVE_FULLSCREEN_MS
        # its window gets a title bar, often without changing size
        while (TickCount() < deadline) and ((WinGetStyle(hwnd) & WS_CAPTION) != WS_CAPTION):
            Sleep(cls.POLL_MS)
        GuiBridge.ActivateHostWindow()

    # The game over whatever was open on its new monitor, then the menu with the mouse, and the console out of the way.
    @staticmethod
    def _BringAlong(hwnd: int) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap
        WinActivate(hwnd)
        GuiBridge.Send("game_moved")
        AppBootstrap.PlaceConsole()

    @classmethod
    def OnMenuRequest(cls, data: dict) -> None:
        """The box asks for the state with {} and for a change with one pick; both are answered with the state."""
        from automaton_commons.gui.GuiBridge import GuiBridge
        changed = True
        try:
            if data:
                changed = cls.Change(data)
        finally:
            cls._SendState()
        if not changed:
            GuiBridge.Alert(Locale.Get("game_window.failed.message"), Locale.Get("game_window.failed.title"))
