"""ReloadKeyFocus: the reload key only works while the game or this app is in front.

The reload key is a Panic hotkey: Windows delivers it whichever window is in front and swallows it there, so
Insert never reached a text editor. With any other window in front it is switched off and the key reaches
that window. Windows reports each foreground change on a thread of its own, so the switch is immediate; a
timer sets the state again as well, because a settings save registers the key anew.
"""

from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import Hotkey, SetTimer, WinActive

RELOAD_HOTKEY = "ReloadHK"
RESYNC_MS = 250
EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000

_WinEventProc = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                   wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SetWinEventHook.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, _WinEventProc,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
_user32.SetWinEventHook.restype = wintypes.HANDLE


class ReloadKeyFocus:
    _lock = threading.Lock()
    # the callback ctypes hands Windows must outlive the hook
    _onForeground = None

    @classmethod
    def Start(cls) -> None:
        SetTimer(cls.Update, RESYNC_MS)
        threading.Thread(target=cls._WatchForeground, name="reload-key-focus", daemon=True).start()

    @classmethod
    def Update(cls) -> None:
        key = IniValidator.registeredKeys.get(RELOAD_HOTKEY, "")
        if key == "":
            return
        with cls._lock:
            gameInFront = bool(WinActive(f"ahk_pid {FileHelper.GetGamePID()}"))
            appInFront = bool(WinActive(f"ahk_pid {os.getpid()}"))
            Hotkey(key, None, "On" if (gameInFront or appInFront) else "Off")

    # Windows calls the hook from inside GetMessage on this thread.
    @classmethod
    def _WatchForeground(cls) -> None:
        cls._onForeground = _WinEventProc(lambda *_: cls.Update())
        hook = _user32.SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None,
                                       cls._onForeground, 0, 0, WINEVENT_OUTOFCONTEXT)
        if not hook:
            Logger.Log("Foreground hook refused: the reload key follows the focus on its timer only", LogLevel.WARN)
            return
        message = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            pass
