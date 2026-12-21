"""KeyRecorder (dev mode, KeyRecorderHK): records the listed keys and raw mouse moves and, when stopped,
copies a script that replays them to the clipboard.

AHK received WM_INPUT on a hidden Gui; here a message-only window on its own thread does, since no AHK
message pump exists. The poll runs on a timer like the AHK one.
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from dataclasses import dataclass

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from yorha import GetKeyState, SetTimer, TickCount
from yorha.windows import ToolTip

_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM) if hasattr(ctypes, "WINFUNCTYPE") else None
HWND_MESSAGE = -3
WM_CLOSE = 0x0010


class _RawInputDevice(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT), ("dwFlags", wintypes.DWORD), ("hwndTarget", wintypes.HWND)]


class _WndClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


@dataclass(slots=True)
class _Event:
    t: int
    kind: str
    key: str = ""
    dx: int = 0
    dy: int = 0


class KeyRecorder:
    KEYS = [
        "w", "a", "s", "d",
        "Space", "Shift", "Ctrl", "Alt", "Tab",
        "q", "e", "r", "f", "z", "x", "c", "v",
        "1", "2", "3", "4",
        "LButton", "RButton",
    ]
    POLL_MS = 5
    CAMERA_IDLE_MS = 120
    MIN_CAMERA_DELTA = 3
    MIN_SLEEP_MS = 20

    WM_INPUT = 0x00FF
    RID_INPUT = 0x10000003
    RIDEV_REMOVE = 0x00000001
    RIDEV_INPUTSINK = 0x00000100
    RIM_TYPEMOUSE = 0

    active = False
    events: list[_Event] = []
    pressed: dict[str, int] = {}
    cameraDX = 0
    cameraDY = 0
    cameraStart = 0
    cameraLastMove = 0
    sink = 0
    _wndproc = None
    # WM_INPUT arrives on the sink thread, the poll on the timer thread.
    _lock = threading.RLock()

    @classmethod
    def Toggle(cls) -> None:
        if cls.active:
            cls.Stop()
        else:
            cls.Start()

    @classmethod
    def Start(cls) -> None:
        with cls._lock:
            cls.events = []
            cls.pressed = {}
            cls.cameraDX = 0
            cls.cameraDY = 0
        ready = threading.Event()
        threading.Thread(target=cls._SinkLoop, args=(ready,), name="key-recorder", daemon=True).start()
        ready.wait(2)
        SetTimer(cls.Poll, cls.POLL_MS)
        cls.active = True
        ToolTip("KeyRecorder: REC")
        Logger.Log("Key recorder ON", LogLevel.DEBUG)

    @classmethod
    def Stop(cls) -> None:
        SetTimer(cls.Poll, 0)
        cls.RegisterMouse(cls.RIDEV_REMOVE, 0)
        if cls.sink:
            ctypes.windll.user32.PostMessageW(cls.sink, WM_CLOSE, 0, 0)
        with cls._lock:
            cls.FlushCamera()
            cls.ReleaseAll()
        cls.active = False
        ToolTip()

        script = cls.BuildScript()
        cls._SetClipboard(script)
        Logger.Log("Key recorder OFF, script copied to the clipboard:\n" + script, LogLevel.DEBUG)

    @staticmethod
    def _SetClipboard(text: str) -> None:
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()

    @classmethod
    def _SinkLoop(cls, ready: threading.Event) -> None:
        user32 = ctypes.windll.user32
        user32.DefWindowProcW.restype = _LRESULT
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.CreateWindowExW.restype = wintypes.HWND

        def Wndproc(hwnd, msg, wParam, lParam):
            if msg == cls.WM_INPUT:
                cls.OnRawInput(wParam, lParam, msg, hwnd)
            elif msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wParam, lParam)

        cls._wndproc = _WNDPROC(Wndproc)
        wc = _WndClass(lpfnWndProc=ctypes.cast(cls._wndproc, ctypes.c_void_p), lpszClassName="AutomatonKeyRecorder")
        user32.RegisterClassW(ctypes.byref(wc))
        cls.sink = user32.CreateWindowExW(0, "AutomatonKeyRecorder", "", 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
        cls.RegisterMouse(cls.RIDEV_INPUTSINK, cls.sink)
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnregisterClassW("AutomatonKeyRecorder", None)
        cls.sink = 0

    @staticmethod
    def RegisterMouse(flags: int, hwnd) -> None:
        device = _RawInputDevice(1, 2, flags, hwnd)
        ctypes.windll.user32.RegisterRawInputDevices(ctypes.byref(device), 1, ctypes.sizeof(device))

    @classmethod
    def OnRawInput(cls, wParam, lParam, msg, hwnd) -> None:
        user32 = ctypes.windll.user32
        user32.GetRawInputData.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT), wintypes.UINT]
        headerSize = 8 + (2 * ctypes.sizeof(ctypes.c_void_p))
        size = wintypes.UINT(0)
        user32.GetRawInputData(lParam, cls.RID_INPUT, None, ctypes.byref(size), headerSize)
        data = ctypes.create_string_buffer(size.value)
        user32.GetRawInputData(lParam, cls.RID_INPUT, data, ctypes.byref(size), headerSize)
        if int.from_bytes(data.raw[0:4], "little") != cls.RIM_TYPEMOUSE:
            return

        dx = int.from_bytes(data.raw[(headerSize + 12):(headerSize + 16)], "little", signed=True)
        dy = int.from_bytes(data.raw[(headerSize + 16):(headerSize + 20)], "little", signed=True)
        if (dx == 0) and (dy == 0):
            return
        now = TickCount()
        with cls._lock:
            if (cls.cameraDX == 0) and (cls.cameraDY == 0):
                cls.cameraStart = now
            cls.cameraDX += dx
            cls.cameraDY += dy
            cls.cameraLastMove = now

    @classmethod
    def Poll(cls) -> None:
        now = TickCount()
        with cls._lock:
            for key in cls.KEYS:
                isDown = GetKeyState(key, "P")
                if isDown and (key not in cls.pressed):
                    cls.FlushCamera()
                    cls.pressed[key] = now
                    cls.events.append(_Event(now, "down", key))
                elif (not isDown) and (key in cls.pressed):
                    cls.FlushCamera()
                    del cls.pressed[key]
                    cls.events.append(_Event(now, "up", key))

            cameraMoved = (cls.cameraDX != 0) or (cls.cameraDY != 0)
            if cameraMoved and ((now - cls.cameraLastMove) >= cls.CAMERA_IDLE_MS):
                cls.FlushCamera()

    @classmethod
    def FlushCamera(cls) -> None:
        bigEnough = (abs(cls.cameraDX) >= cls.MIN_CAMERA_DELTA) or (abs(cls.cameraDY) >= cls.MIN_CAMERA_DELTA)
        if bigEnough:
            cls.events.append(_Event(cls.cameraStart, "camera", dx=cls.cameraDX, dy=cls.cameraDY))
        cls.cameraDX = 0
        cls.cameraDY = 0

    @classmethod
    def ReleaseAll(cls) -> None:
        now = TickCount()
        for key in cls.pressed:
            cls.events.append(_Event(now, "up", key))
        cls.pressed = {}

    @classmethod
    def BuildScript(cls) -> str:
        """The recording as Python calls (SendKey, send, sleep, MoveCamera, MoveCameraY)."""
        lines: list[str] = []
        events = cls.events
        cursor = events[0].t if (len(events) > 0) else 0
        skipUp: set[int] = set()

        for index, event in enumerate(events):
            if (event.kind == "up") and (index in skipUp):
                continue

            if event.kind == "down":
                upIndex = cls.FindUp(index)
                if cls.IsIsolated(index, upIndex):
                    cls.AddSleep(lines, event.t - cursor)
                    duration = events[upIndex].t - event.t
                    lines.append(f'send_key("{event.key}", {duration})')
                    cursor = events[upIndex].t
                    skipUp.add(upIndex)
                    continue
                cls.AddSleep(lines, event.t - cursor)
                lines.append(f'send("{{{event.key} down}}")')
            elif event.kind == "up":
                cls.AddSleep(lines, event.t - cursor)
                lines.append(f'send("{{{event.key} up}}")')
            else:
                cls.AddSleep(lines, event.t - cursor)
                lines.append(f"move_camera({event.dx})")
                if abs(event.dy) >= cls.MIN_CAMERA_DELTA:
                    invertedDY = -event.dy
                    lines.append(f"move_camera_y({invertedDY})")
            cursor = max(cursor, event.t)

        return "".join(line + "\n" for line in lines)

    @classmethod
    def AddSleep(cls, lines: list[str], gap: int) -> None:
        if gap >= cls.MIN_SLEEP_MS:
            lines.append(f"sleep({gap})")

    @classmethod
    def FindUp(cls, downIndex: int) -> int:
        key = cls.events[downIndex].key
        index = downIndex + 1
        while index < len(cls.events):
            event = cls.events[index]
            if (event.kind == "up") and (event.key == key):
                return index
            index += 1
        return downIndex

    @staticmethod
    def IsIsolated(downIndex: int, upIndex: int) -> bool:
        return upIndex == (downIndex + 1)
