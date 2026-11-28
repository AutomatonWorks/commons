import win32gui

from automaton_commons.worker.Region import Region


class WindowUnavailable(Exception):
    pass


def WindowExists(hwnd: int) -> bool:
    return bool(win32gui.IsWindow(hwnd))


def IsForeground(hwnd: int) -> bool:
    return win32gui.GetForegroundWindow() == hwnd


def MeasureClient(hwnd: int) -> Region:
    if not WindowExists(hwnd):
        raise WindowUnavailable(f"game window {hwnd} does not exist")
    if win32gui.IsIconic(hwnd):
        raise WindowUnavailable(f"game window {hwnd} is minimized")
    _, _, width, height = win32gui.GetClientRect(hwnd)
    if (width <= 0) or (height <= 0):
        raise WindowUnavailable(f"game window {hwnd} has an empty client area ({width}x{height})")
    left, top = win32gui.ClientToScreen(hwnd, (0, 0))
    return Region(left, top, width, height)
