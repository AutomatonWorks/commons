"""GameWatcher: ends the app the moment the game process ends.

Its thread looks for the game every POLL_MS until the process appears, then blocks on the process handle, so
Windows wakes it as soon as the game exits. A macro left running after that would click and type into
whatever window sits where the game was. A closed game never comes back (launchers and XXMI are other exes),
so the first exit is final and onClosed runs once.
"""

from __future__ import annotations

import ctypes
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import ProcessExist

POLL_MS = 250
SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


class GameWatcher:
    _closed = threading.Event()
    _thread: threading.Thread | None = None

    @classmethod
    def Start(cls, onClosed: Callable[[], None]) -> None:
        if cls._thread is not None:
            return
        cls._thread = threading.Thread(target=cls._Watch, args=(onClosed,), name="game-watcher", daemon=True)
        cls._thread.start()

    @classmethod
    def GameClosed(cls) -> bool:
        return cls._closed.is_set()

    @classmethod
    def _Watch(cls, onClosed: Callable[[], None]) -> None:
        pid = cls._WaitForGame()
        Logger.Log(f"Game process {pid} found: the app ends when it closes", LogLevel.DEBUG)
        cls._WaitForExit(pid)
        cls._closed.set()
        onClosed()

    @staticmethod
    def _WaitForGame() -> int:
        while True:
            pid = FileHelper.GetGamePID()
            if pid:
                return pid
            time.sleep(POLL_MS / 1000)

    @staticmethod
    def _WaitForExit(pid: int) -> None:
        handle = _kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            # the game runs with more rights than the app: no handle, so poll for the process instead
            while ProcessExist(pid):
                time.sleep(POLL_MS / 1000)
            return
        try:
            _kernel32.WaitForSingleObject(handle, INFINITE)
        finally:
            _kernel32.CloseHandle(handle)
