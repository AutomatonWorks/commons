"""GameOcclusion: whether a part of the game window is hidden behind another window.

Walks the windows above the game in z-order. Click-through windows (the app's own overlays and key hints)
never count, nor do hidden or cloaked ones (other virtual desktops, suspended UWP apps).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from yorha import Win32Api as api

GW_HWNDPREV = 3
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
DWMWA_CLOAKED = 14

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_GetWindow = _user32.GetWindow
_GetWindowAttribute = _dwmapi.DwmGetWindowAttribute
_GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_GetWindow.restype = wintypes.HWND
_GetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_GetWindowAttribute.restype = ctypes.HRESULT


# True when a window above `gameHwnd` overlaps the screen rect from (left, top) to (right, bottom), exclusive.
def IsAreaCovered(gameHwnd: int, left: int, top: int, right: int, bottom: int) -> bool:
    hwnd = _GetWindow(gameHwnd, GW_HWNDPREV)
    while hwnd:
        if _Covers(hwnd, left, top, right, bottom):
            return True
        hwnd = _GetWindow(hwnd, GW_HWNDPREV)
    return False


def _Covers(hwnd: int, left: int, top: int, right: int, bottom: int) -> bool:
    if (not api.IsWindowVisible(hwnd)) or api.IsIconic(hwnd) or _IsCloaked(hwnd):
        return False
    if api.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT:
        return False
    rect = wintypes.RECT()
    if not api.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    return (rect.left < right) and (rect.right > left) and (rect.top < bottom) and (rect.bottom > top)


def _IsCloaked(hwnd: int) -> bool:
    cloaked = wintypes.DWORD(0)
    result = _GetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return (result == 0) and (cloaked.value != 0)
