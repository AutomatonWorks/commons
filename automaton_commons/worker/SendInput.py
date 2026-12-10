import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

from automaton_commons.worker.GameWindow import IsForeground

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
EXTENDED_SCAN_FLAG = 0x100
MOUSE_BUTTON_FLAGS = {
    "left": (0x0002, 0x0004),  # MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    "right": (0x0008, 0x0010),  # MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
}
MOUSEEVENTF_MOVE = 0x0001
BLOCKED_WARNING = "SendInput was blocked; is the game running elevated and this bot not?"


class _KeybdInput(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HardwareInput(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _InputUnion(ctypes.Union):
    # The mouse member sets the union size SendInput checks against cbSize.
    _fields_ = [("ki", _KeybdInput), ("mi", _MouseInput), ("hi", _HardwareInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_SendInput = _user32.SendInput
_SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
_SendInput.restype = wintypes.UINT


def SendScanCode(scanCode: int, keyUp: bool) -> bool:
    flags = KEYEVENTF_SCANCODE
    if scanCode & EXTENDED_SCAN_FLAG:
        flags |= KEYEVENTF_EXTENDEDKEY
    if keyUp:
        flags |= KEYEVENTF_KEYUP
    event = _Input(type=INPUT_KEYBOARD)
    event.u.ki = _KeybdInput(0, scanCode & 0xFF, flags, 0, 0)
    return _SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input)) == 1


def SendMouseButton(button: str, buttonUp: bool) -> bool:
    downFlag, upFlag = MOUSE_BUTTON_FLAGS[button]
    event = _Input(type=INPUT_MOUSE)
    event.u.mi = _MouseInput(0, 0, 0, upFlag if buttonUp else downFlag, 0, 0)
    return _SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input)) == 1


def SendMouseMove(dx: int, dy: int) -> bool:
    # Relative move: games reading raw input get exactly these counts.
    event = _Input(type=INPUT_MOUSE)
    event.u.mi = _MouseInput(dx, dy, 0, MOUSEEVENTF_MOVE, 0, 0)
    return _SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input)) == 1


class Keyboard:
    # Presses only while the game has focus; losing focus releases every held key.

    def __init__(self, gameHwnd: int, scanCodes: tuple[int, ...], log: Callable[[str, str], None]) -> None:
        self._gameHwnd = gameHwnd
        self._scanCodes = scanCodes
        self._log = log
        self._held: set[int] = set()
        self._lock = threading.Lock()
        self._warnedBlocked = False

    def Down(self, lane: int) -> bool:
        if not self.EnsureFocus():
            return False
        with self._lock:
            if not SendScanCode(self._scanCodes[lane], keyUp=False):
                self._WarnBlocked()
                return False
            self._held.add(lane)
        return True

    def Up(self, lane: int) -> None:
        with self._lock:
            if lane in self._held:
                self._held.discard(lane)
                SendScanCode(self._scanCodes[lane], keyUp=True)

    def IsHeld(self, lane: int) -> bool:
        with self._lock:
            return lane in self._held

    def EnsureFocus(self) -> bool:
        if IsForeground(self._gameHwnd):
            return True
        self.ReleaseAll()
        return False

    def ReleaseAll(self) -> None:
        with self._lock:
            for lane in sorted(self._held):
                SendScanCode(self._scanCodes[lane], keyUp=True)
            self._held.clear()

    def ReleaseEveryLane(self) -> None:
        with self._lock:
            for scanCode in self._scanCodes:
                SendScanCode(scanCode, keyUp=True)
            self._held.clear()

    def _WarnBlocked(self) -> None:
        if not self._warnedBlocked:
            self._warnedBlocked = True
            self._log("WARNING", BLOCKED_WARNING)


class Mouse:
    # Buttons at the current cursor position, only while the game has focus; losing focus releases them.

    def __init__(self, gameHwnd: int, log: Callable[[str, str], None]) -> None:
        self._gameHwnd = gameHwnd
        self._log = log
        self._held: set[str] = set()
        self._lock = threading.Lock()
        self._warnedBlocked = False

    def Down(self, button: str = "left") -> bool:
        if not self.EnsureFocus():
            return False
        with self._lock:
            if button in self._held:
                return True
            if not SendMouseButton(button, buttonUp=False):
                self._WarnBlocked()
                return False
            self._held.add(button)
        return True

    def Up(self, button: str = "left") -> None:
        with self._lock:
            if button in self._held:
                self._held.discard(button)
                SendMouseButton(button, buttonUp=True)

    def IsHeld(self, button: str = "left") -> bool:
        with self._lock:
            return button in self._held

    def Move(self, dx: int, dy: int) -> bool:
        if not self.EnsureFocus():
            return False
        if not SendMouseMove(dx, dy):
            self._WarnBlocked()
            return False
        return True

    def EnsureFocus(self) -> bool:
        if IsForeground(self._gameHwnd):
            return True
        self.ReleaseAll()
        return False

    def ReleaseAll(self) -> None:
        with self._lock:
            for button in sorted(self._held):
                SendMouseButton(button, buttonUp=True)
            self._held.clear()

    def _WarnBlocked(self) -> None:
        if not self._warnedBlocked:
            self._warnedBlocked = True
            self._log("WARNING", BLOCKED_WARNING)
