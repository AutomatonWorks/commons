"""LibScreen: resolutions, aspect ratios and where the game window sits."""

from __future__ import annotations

import ctypes
import sys
import threading

from automaton_commons.utils.FileHelper import FileHelper
from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import (
    MonitorGet,
    MonitorGetCount,
    MonitorGetPrimary,
    MonitorGetWorkArea,
    TargetError,
    TickCount,
    WinActive,
    WinExist,
    WinGetClientPos,
    WinGetMinMax,
    WinGetPos,
    WinGetStyle,
    WinMove,
)


# Named screen height constants - use these as dict keys everywhere instead of magic numbers.
class Resolution:
    FHD = 1080
    WUXGA = 1200
    QHD = 1440
    WQXGA = 1600
    UHD = 2160


# List of supported screen resolutions.
# Reference: https://upload.wikimedia.org/wikipedia/commons/0/0c/Vector_Video_Standards8.svg
class SupportedResolutions:
    # 16:9 Full HD 1920x1080
    FHD = [1920, 1080]
    # 21:9 Ultra-Wide Full HD 2560x1080
    UWFHD = [2560, 1080]
    # 16:9 Quad HD 2560x1440
    QHD = [2560, 1440]
    # 21:9 Ultra-Wide Quad HD 3440x1440
    UWQHD = [3440, 1440]
    # 16:10 WUXGA 1920x1200
    WUXGA = [1920, 1200]
    # 16:10 WQXGA 2560x1600
    WQXGA = [2560, 1600]
    # 16:9 Ultra HD 3840x2160 (QHD scaled up, see _SCALED_LOOKUP)
    UHD = [3840, 2160]

    @classmethod
    def GetAll(cls) -> List[List[int]]:
        return [cls.FHD, cls.UWFHD, cls.QHD, cls.UWQHD, cls.WUXGA, cls.WQXGA, cls.UHD]

    @classmethod
    def Contains(cls, width, height) -> bool:
        for res in cls.GetAll():
            if (res[0] == width) and (res[1] == height):
                return True
        return False

    @classmethod
    def List(cls) -> str:
        return ", ".join(f"{res[0]}x{res[1]}" for res in cls.GetAll())


# Position of a UI element relative to the screen width.
# Left-anchored elements sit at X=0 regardless of screen width.
# Center/Right-anchored elements shift when the screen is wider than the reference.
class Position:
    L = 1   # Left     - no offset
    C = 2   # Center   - half the width delta
    R = 3   # Right    - full width delta
    F = 4   # Fullscreen - no conversion, coords are already screen-relative


# Aspect ratio identifiers - string tags, not pixel widths.
class AspectRatio:
    W = "16:9"    # 1920@1080, 2560@1440, 3840@2160
    U = "21:9"    # 2560@1080, 3440@1440


_titleLock = threading.Lock()
_cachedTitle = [""]
_cacheTime = [-4000]


# Returns the ahk_pid window title for the game, or "" if the game is not running.
# Caches the result for 4 seconds to avoid hammering ProcessExist at init time.
def _GameWinTitle() -> str:
    with _titleLock:
        if (TickCount() - _cacheTime[0]) < 4000:
            return _cachedTitle[0]
    pid = FileHelper.GetGamePID()
    with _titleLock:
        _cachedTitle[0] = f"ahk_pid {pid}" if pid else ""
        _cacheTime[0] = TickCount()
        return _cachedTitle[0]


# Returns [clientWidth, clientHeight] of the game window.
def GetGameClientSize() -> list[int]:
    wt = _GameWinTitle()
    if not wt:
        return [SupportedResolutions.FHD[0], SupportedResolutions.FHD[1]]
    try:
        _x, _y, w, h = WinGetClientPos(wt)
        # a minimized window has a 0x0 client area and raises nothing
        if (not w) or (not h):
            return [SupportedResolutions.FHD[0], SupportedResolutions.FHD[1]]
        return [w, h]
    except TargetError:
        return [SupportedResolutions.FHD[0], SupportedResolutions.FHD[1]]


# Returns [x, y] desktop origin of the game's client area.
def GetGameClientOrigin() -> list[int]:
    wt = _GameWinTitle()
    if not wt:
        return [0, 0]
    try:
        x, y, _w, _h = WinGetClientPos(wt)
        return [x, y]
    except TargetError:
        return [0, 0]


# Returns [x, y] desktop-absolute center of the game client area.
def GetGameCenter() -> list[float]:
    size = GetGameClientSize()
    return [size[0] / 2, size[1] / 2]


# Returns true if the game is running in an ultrawide (21:9) aspect ratio.
# 16:10 screens return false and share the same X offset math as 16:9.
def IsUltrawide() -> bool:
    size = GetGameClientSize()
    return (size[0] / size[1]) >= 1.9


# Returns the human-readable aspect ratio string for the game client.
def GetAspectRatio() -> str:
    size = GetGameClientSize()
    r = size[0] / size[1]
    if r > 2.0:
        return "21:9"
    if r > 1.7:
        return "16:9"
    return "16:10"


_16_10_LOOKUP = {1200: [Resolution.FHD, 60], 1600: [Resolution.QHD, 80]}


# Maps a 16:10 height to its 16:9 base height and the Y offset to apply.
# Returns [baseHeight, yOffset]. For non-16:10 heights returns [height, 0].
def _16_10BaseHeight(height) -> list[int]:
    return _16_10_LOOKUP.get(height, [height, 0])


# Heights the games define no entries for: the UI is the base height's, scaled up. 3840x2160 is exactly
# 2560x1440 x1.5, so a QHD entry is translated to 16:9 in QHD space and then multiplied.
_SCALED_LOOKUP = {Resolution.UHD: [Resolution.QHD, 1.5]}


# Returns [baseHeight, scale]. For heights that have their own entries returns [height, 1].
def _ScaledBaseHeight(height) -> list:
    return _SCALED_LOOKUP.get(height, [height, 1])


# The base height whose entries and profiles apply to a screen height, past the 16:10 and the scaled mapping.
def _EntryHeight(height) -> int:
    return _ScaledBaseHeight(_16_10BaseHeight(height)[0])[0]


# How much bigger the current screen is than the height its entries were recorded at (1 for 1080/1440).
def ScreenScale() -> float:
    return _ScaledBaseHeight(GetGameClientSize()[1])[1]


# A value recorded at the base height (a number or a list of numbers) at the current screen's scale.
def ScaleToScreen(value, scale):
    if scale == 1:
        return value
    if isinstance(value, (list, tuple)):
        return [round(item * scale) for item in value]
    return round(value * scale)


# Report of the current screen: resolution, aspect ratio, window mode, and monitor info.
def PrintScreenReport() -> None:
    monCount = MonitorGetCount()
    primary = MonitorGetPrimary()
    gameMon = GetGameMonitor()

    report = ("Screen report\n"
              + f"  Monitors: {monCount} total, primary = {primary}\n")

    for index in range(1, monCount + 1):
        ml, mt, mr, mb = MonitorGet(index)
        tag = " [primary]" if (index == primary) else ""
        tag += " [game]" if (index == gameMon) else ""
        report += f"  Monitor {index}{tag}: {mr - ml}x{mb - mt} at ({ml},{mt})\n"

    if _GameWinTitle():
        if IsGameMinimized():
            report += "  Game        : running (minimized)\n"
        else:
            size = GetGameClientSize()
            report += (f"  Game client : {size[0]}x{size[1]}\n"
                       + f"  Aspect ratio: {GetAspectRatio()}\n"
                       + f"  Window mode : {GetWindowMode()}\n"
                       + f"  Game monitor: {gameMon}\n")
    else:
        report += "  Game        : not running\n"

    Logger.Log(report, LogLevel.DEBUG)


WS_POPUP = 0x80000000


# Returns "fullscreen", "borderless", or "windowed" for the game window.
# Borderless and fullscreen both use WS_POPUP (no title bar/border).
# They are distinguished by whether the client area fills a monitor exactly.
def GetWindowMode() -> str:
    wt = _GameWinTitle()
    if not wt:
        return "unknown"
    hwnd = WinExist(wt)
    if not hwnd:
        return "unknown"
    try:
        style = WinGetStyle(f"ahk_id {hwnd}")
        if not (style & WS_POPUP):
            return "windowed"
        gx, gy, _w, _h = WinGetClientPos(f"ahk_id {hwnd}")
    except TargetError:
        return "unknown"
    for index in range(1, MonitorGetCount() + 1):
        ml, mt, _mr, _mb = MonitorGet(index)
        if (gx == ml) and (gy == mt):
            return "fullscreen"
    return "borderless"


# Returns true if the game window exists and is currently minimized.
# A minimized window reports a 0x0 client area, which must not be mistaken
# for an unsupported resolution.
def IsGameMinimized() -> bool:
    wt = _GameWinTitle()
    if not wt:
        return False
    try:
        return WinGetMinMax(wt) == -1
    except TargetError:
        return False


# Asserts the game is running at a supported resolution. Exits if not.
# A minimized window reports a 0x0 client area, so if the game is running but
# not active yet, bring it to the foreground before measuring.
def AssertSupportedResolution() -> None:
    from automaton_commons.gui.GuiBridge import GuiBridge
    from automaton_commons.i18n.Locale import Locale
    from automaton_commons.LibCommon import ActivateGame
    wt = _GameWinTitle()
    if wt and (not WinActive(wt)):
        try:
            ActivateGame()
        except TargetError:
            pass
    size = GetGameClientSize()
    w = size[0]
    h = size[1]
    if SupportedResolutions.Contains(w, h):
        return
    Logger.Log(f"Unsupported resolution: {w}x{h}. Exiting.", LogLevel.ERROR)
    GuiBridge.Alert(Locale.Get("resolution.unsupported.exit").replace("{size}", f"{w}x{h}"), Locale.Get("resolution.unsupported.title"))
    raise SystemExit(0)


# Returns the monitor index the game window is currently running on, or 0 if not found.
def GetGameMonitor() -> int:
    wt = _GameWinTitle()
    if not wt:
        return 0
    try:
        gx, gy, _w, _h = WinGetPos(wt)
    except TargetError:
        return 0
    for index in range(1, MonitorGetCount() + 1):
        ml, mt, mr, mb = MonitorGet(index)
        if (gx >= ml) and (gx < mr) and (gy >= mt) and (gy < mb):
            return index
    return 0


# Translates coordinates recorded in one aspect ratio to the current screen.
# Only X is ever adjusted - Y is never touched.
# pixel_x/pixel_y  - coordinates as recorded at the source AR
# screenAlignment - Position.L / .C / .R / .F
# source           - AspectRatio.W or AspectRatio.U (what AR they were recorded in)
# offset           - explicit X nudge on top of alignment (already in source-space pixels)
# On a scaled screen (4K) the translation runs at the base height and the result is scaled up.
def ConvertAspectRatio(pixelX, pixelY, screenAlignment, source, offset) -> list:
    return ScaleToScreen(_ConvertAtBase(pixelX, pixelY, screenAlignment, source, offset), ScreenScale())


def _ConvertAtBase(pixelX, pixelY, screenAlignment, source, offset) -> list:
    from automaton_commons.screen.OffsetDef import NegOffsetDef, OffsetDef
    from automaton_commons.screen.ResolutionProfiles import ResolutionProfiles
    if screenAlignment == Position.F:
        return [pixelX, pixelY]

    if (source == AspectRatio.U) == IsUltrawide():
        return [pixelX, pixelY]

    # Always look up the ultrawide profile (the wider side) to get the offset magnitude.
    prof = ResolutionProfiles.GetUltrawideProfile()

    tmp = offset.GetBase() if isinstance(offset, (OffsetDef, NegOffsetDef)) else offset
    if screenAlignment == Position.C:
        tmp += prof.centerOffset
    elif screenAlignment == Position.R:
        tmp += prof.rightOffset

    if (source == AspectRatio.W) and IsUltrawide():
        return [pixelX + tmp, pixelY]
    elif (source == AspectRatio.U) and (not IsUltrawide()):
        return [pixelX - tmp, pixelY]
    else:
        return [pixelX, pixelY]


# Returns 0 if y is in the top HUD bar (anchored, no nudge), 1 otherwise (full nudge).
def _YZone(y) -> int:
    return 0 if (y < 150) else 1


class _ConsoleFontInfo(ctypes.Structure):
    _fields_ = [("nFont", ctypes.c_uint32), ("dwFontSizeX", ctypes.c_short), ("dwFontSizeY", ctypes.c_short)]


class _AllocConsoleOptions(ctypes.Structure):
    _fields_ = [("mode", ctypes.c_int), ("useShowWindow", ctypes.c_int), ("showWindow", ctypes.c_ushort)]


ALLOC_CONSOLE_MODE_DEFAULT = 0
ALLOC_CONSOLE_RESULT_NEW = 1
SW_SHOWNOACTIVATE = 4


# whether SetupConsole created the console (not inherited from the terminal that started the app)
_allocatedConsole = [False]


# A console AllocConsole creates takes the foreground from the game, and a game that gets it back without a
# click can ignore clicks until it is refocused by hand. AllocConsoleWithOptions (Windows 11 24H2+) shows it
# without activating it. True when a new console was created.
def _AllocConsoleInBackground(kernel32) -> bool:
    if not hasattr(kernel32, "AllocConsoleWithOptions"):
        return bool(kernel32.AllocConsole())
    options = _AllocConsoleOptions(ALLOC_CONSOLE_MODE_DEFAULT, True, SW_SHOWNOACTIVATE)
    result = ctypes.c_int(0)
    hresult = kernel32.AllocConsoleWithOptions(ctypes.byref(options), ctypes.byref(result))
    return (hresult == 0) and (result.value == ALLOC_CONSOLE_RESULT_NEW)


# Allocates a console window and positions it on the non-game, non-primary monitor.
# Returns the handle to the console window.
def SetupConsole(leftGap, columns) -> int:
    kernel32 = ctypes.WinDLL("kernel32")
    # fails when the app already runs in a console (a terminal it was started from), which it keeps
    if _AllocConsoleInBackground(kernel32):
        _allocatedConsole[0] = True
        # pythonw starts with no stdout/stderr; the logger and tracebacks write to the new console
        sys.stdout = open("CONOUT$", "w", encoding="utf-8")  # noqa: SIM115
        sys.stderr = sys.stdout
    kernel32.SetConsoleOutputCP(65001)
    kernel32.SetConsoleCP(65001)
    kernel32.GetConsoleWindow.restype = ctypes.c_void_p
    kernel32.GetStdHandle.restype = ctypes.c_void_p
    hConsole = kernel32.GetConsoleWindow() or 0
    hStdOut = kernel32.GetStdHandle(-11)
    Logger.EnableVt(hStdOut)

    gameMon = GetGameMonitor()
    primary = MonitorGetPrimary()
    consoleMon = 0
    for index in range(1, MonitorGetCount() + 1):
        if (index != gameMon) and (index != primary):
            consoleMon = index
            break
    if (consoleMon == 0) and (gameMon != primary):
        consoleMon = primary
    if consoleMon != 0:
        left, top, _right, bottom = MonitorGetWorkArea(consoleMon)
        cfi = _ConsoleFontInfo()
        kernel32.GetCurrentConsoleFont(ctypes.c_void_p(hStdOut), 0, ctypes.byref(cfi))
        charW = cfi.dwFontSizeX
        consoleW = charW * columns
        WinMove(left - leftGap, top, consoleW, bottom - top, hConsole)
    return hConsole


# Closes the console SetupConsole allocated; a console the app was started in is left alone.
def CloseConsole() -> None:
    if _allocatedConsole[0]:
        consoleStream = sys.stdout
        sys.stdout = sys.__stdout__
        sys.stderr = sys.__stderr__
        consoleStream.close()
        ctypes.WinDLL("kernel32").FreeConsole()
        _allocatedConsole[0] = False
