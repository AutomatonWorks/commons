"""SettingsCache: memoizes what is read from the conf and accounts files, and the validation
done on it. Everything is dropped when either file changes on disk, when a macro starts,
or when invalidate() is called. The sav file is left out on purpose: it holds the battery
and runs, which are always read fresh.
Write to the conf or accounts files through SettingsCache.write so a read right after
a write never sees the old value (file timestamps can be too coarse to tell).
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable

from automaton_commons.utils.IniFile import IniRead, IniWrite


class SettingsCache:
    _stamp = ""
    _values: dict = {}
    # Read from the macro, hotkey, timer and GUI threads: the stamp check and the map change together.
    _lock = threading.RLock()

    @classmethod
    def Get(cls, id_, loader: Callable[[], object]):
        with cls._lock:
            cls._Sync()
            if id_ in cls._values:
                return cls._values[id_]
        value = loader()
        with cls._lock:
            cls._values.setdefault(id_, value)
            return cls._values[id_]

    @classmethod
    def Read(cls, file: str, section: str, key: str, default=""):
        return cls.Get(f"ini|{file}|{section}|{key}|{default}", lambda: IniRead(file, section, key, default))

    @classmethod
    def Write(cls, value, file: str, section: str, key: str) -> None:
        with cls._lock:
            IniWrite(value, file, section, key)
            cls.Invalidate()

    @classmethod
    def Invalidate(cls) -> None:
        with cls._lock:
            cls._values.clear()
            cls._stamp = cls._CurrentStamp()

    @classmethod
    def _Sync(cls) -> None:
        stamp = cls._CurrentStamp()
        if stamp != cls._stamp:
            cls._stamp = stamp
            cls._values.clear()

    @classmethod
    def _CurrentStamp(cls) -> str:
        from automaton_commons.utils.FileHelper import FileHelper
        return cls._FileStamp(FileHelper.GetConfFileLocation()) + "|" + cls._FileStamp(FileHelper.GetAccountFileLocation())

    @staticmethod
    def _FileStamp(path: str) -> str:
        try:
            info = os.stat(path)
        except OSError:
            return "missing"
        return f"{info.st_mtime_ns}:{info.st_size}"
