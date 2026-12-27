"""LaunchDisplay: the conf's launch_resolution, launch_display and launch_borderless as Unity
command line args, plus a check that the game window really came up on that display.
launch_display holds the monitor's device interface path (automaton_gui/displays.py), which
survives Windows renumbering the screens.

  args()          args for the game exe, "" when nothing is set; arms PlaceWindow() when a display is set
  resolution()    (width, height) to start at, never bigger than the monitor; None leaves it to the game
  Fitting(size)   size, or the largest supported one when the monitor is smaller
  TargetMonitor() the display's -monitor index or 0; arms PlaceWindow() like args()
  borderless()    launch_borderless is on
  PlaceWindow()  once the game runs, moves its window onto the launch display if it opened on another one
  CancelPlaceWindow()  the user placed the window themselves
  MonitorAt(path), MonitorPath(index)  between a device interface path and MonitorGet's index
"""

from __future__ import annotations

import re

from automaton_commons.screen.capture.LibScreen import IsGameMinimized, SupportedResolutions, _GameWinTitle
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.RememberedSize import RememberedSize
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import MonitorGet, MonitorGetCount, MonitorGetPrimary, SetTimer, TickCount, WinExist, WinGetPos, WinMove

EDD_GET_DEVICE_INTERFACE_NAME = 1
# launch_resolution's value for the monitor's own size
NATIVE = "native"


class LaunchDisplay:
    # Flags args() writes, with whether each takes a value. XxmiLaunchOptions strips these before adding its own.
    FLAGS = {"screen-width": True, "screen-height": True, "screen-fullscreen": True, "popupwindow": False, "monitor": True}
    WINDOW_WAIT_MS = 120000
    SETTLE_MS = 3000
    POLL_MS = 1000

    _armed = False
    _deadline = 0
    _seenAt = 0

    @classmethod
    def Args(cls) -> str:
        args = ""
        size = cls.Resolution()
        if size is not None:
            args += f" -screen-width {size[0]} -screen-height {size[1]}"
        if cls.Borderless():
            args += " -screen-fullscreen 0 -popupwindow"
        monitor = cls.TargetMonitor()
        if monitor:
            args += f" -monitor {monitor}"
        return args.strip()

    # With no size sent the game opens at the one it remembers, which may not fit the monitor any more.
    @classmethod
    def Resolution(cls) -> tuple[int, int] | None:
        saved = cls._SavedResolution()
        if (saved is not None) and (cls.Fitting(saved) == saved):
            return saved
        remembered = RememberedSize()
        if (saved is None) and ((remembered is None) or (cls.Fitting(remembered) == remembered)):
            return None
        size = cls.Fitting(remembered or saved)
        Logger.Log(f"Launch resolution: saved {saved}, remembered by the game {remembered}, starting at {size}", LogLevel.INFO)
        return size

    @classmethod
    def _SavedResolution(cls) -> tuple[int, int] | None:
        saved = str(cls._Conf("launch_resolution", ""))
        if saved == NATIVE:
            return cls._MonitorSize()
        size = re.match(r"^(\d+)x(\d+)$", saved)
        if not size:
            return None
        return int(size[1]), int(size[2])

    # The launch display's size, or the primary monitor's without one: the game opens there.
    @classmethod
    def _MonitorSize(cls) -> tuple[int, int]:
        path = str(cls._Conf("launch_display", ""))
        monitor = (cls.MonitorAt(path) if path else 0) or MonitorGetPrimary()
        left, top, right, bottom = MonitorGet(monitor)
        return right - left, bottom - top

    @classmethod
    def Fitting(cls, size: tuple[int, int]) -> tuple[int, int]:
        width, height = cls._MonitorSize()
        if (size[0] <= width) and (size[1] <= height):
            return size
        return SupportedResolutions.LargestFitting(width, height) or (width, height)

    # The launch display's 1-based MonitorGet index (Unity's -monitor), 0 when none is set or connected.
    # A display that is set arms PlaceWindow(), so the game launch checks where the window opened.
    @classmethod
    def TargetMonitor(cls) -> int:
        monitor = cls._MonitorIndex()
        if monitor:
            cls._armed = True
        return monitor

    @classmethod
    def Borderless(cls) -> bool:
        return IniValidator.ValidateBool(cls._Conf("launch_borderless", 0))

    @classmethod
    def PlaceWindow(cls) -> None:
        if not cls._armed:
            return
        cls._armed = False
        cls._deadline = TickCount() + cls.WINDOW_WAIT_MS
        cls._seenAt = 0
        SetTimer(cls._TryPlace, cls.POLL_MS)

    @classmethod
    def CancelPlaceWindow(cls) -> None:
        cls._armed = False
        SetTimer(cls._TryPlace, 0)

    @classmethod
    def _TryPlace(cls) -> None:
        if TickCount() > cls._deadline:
            Logger.Log("Launch display: the game window never showed up, not moving it", LogLevel.WARN)
            SetTimer(cls._TryPlace, 0)
            return
        title = _GameWinTitle()
        if (not title) or (not WinExist(title)) or IsGameMinimized():
            return
        # Unity creates the window and then resizes it, so let it settle before measuring
        if not cls._seenAt:
            cls._seenAt = TickCount()
            return
        if (TickCount() - cls._seenAt) < cls.SETTLE_MS:
            return
        SetTimer(cls._TryPlace, 0)
        monitor = cls._MonitorIndex()
        if not monitor:
            return
        left, top, right, bottom = MonitorGet(monitor)
        x, y, w, h = WinGetPos(title)
        centerX = x + (w // 2)
        centerY = y + (h // 2)
        if (centerX >= left) and (centerX < right) and (centerY >= top) and (centerY < bottom):
            Logger.Log(f"Launch display: the game opened on monitor {monitor}", LogLevel.DEBUG)
            return
        WinMove(left + (((right - left) - w) // 2), top + (((bottom - top) - h) // 2), None, None, title)
        Logger.Log(f"Launch display: moved the game window to monitor {monitor}", LogLevel.INFO)

    # 1-based MonitorGet index of the conf's launch display, 0 when none is set or it is not connected.
    @classmethod
    def _MonitorIndex(cls) -> int:
        path = str(cls._Conf("launch_display", ""))
        if path == "":
            return 0
        index = cls.MonitorAt(path)
        if not index:
            Logger.Log("Launch display is not connected, the game picks its own: " + path, LogLevel.WARN)
        return index

    # 1-based MonitorGet index of a device interface path, 0 when it is not connected.
    @classmethod
    def MonitorAt(cls, path: str) -> int:
        for index in range(1, MonitorGetCount() + 1):
            if cls.MonitorPath(index).lower() == path.lower():
                return index
        return 0

    @classmethod
    def MonitorPath(cls, index: int) -> str:
        names = cls._MonitorNames()
        return cls._DevicePath(names[index - 1]) if (index <= len(names)) else ""

    # MonitorGetName for every monitor, in EnumDisplayMonitors order like MonitorGet.
    @staticmethod
    def _MonitorNames() -> list[str]:
        import win32api
        return [win32api.GetMonitorInfo(handle[0])["Device"] for handle in win32api.EnumDisplayMonitors()]

    # Monitor device interface path of a GDI display name like \\.\DISPLAY1.
    @staticmethod
    def _DevicePath(gdiName: str) -> str:
        import win32api
        try:
            device = win32api.EnumDisplayDevices(gdiName, 0, EDD_GET_DEVICE_INTERFACE_NAME)
        except win32api.error:
            return ""
        return device.DeviceID

    @staticmethod
    def _Conf(key: str, default):
        return SettingsCache.Read(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, key, default)
