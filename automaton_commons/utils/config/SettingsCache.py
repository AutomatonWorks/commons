"""SettingsCache: keeps one snapshot per conf or accounts file without passwords, and the validation
done on it. Everything is dropped when the app writes an ini file (commons IniFile and the GUI's
IniFile tell it), when a macro starts, or when invalidate() is called. An edit made outside the app is
picked up by a reload or a restart, never by watching the files. The sav file is left out on purpose:
it holds the battery and runs, which are always read fresh.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from automaton_commons.utils.config import IniFile as CommonsIniFile
from automaton_commons.utils.config.IniFile import PASSWORD_KEYS, IniRead, IniWrite, SettingsSnapshot
from automaton_gui.screens.settings.schema import IniFile as GuiIniFile


class SettingsCache:
    _values: dict = {}
    # goes up with every Invalidate, so a value read before it is never kept
    _generation = 0
    # Read from the macro, hotkey, timer and GUI threads.
    _lock = threading.RLock()

    @classmethod
    def Get(cls, id_, loader: Callable[[], object]):
        with cls._lock:
            if id_ in cls._values:
                return cls._values[id_]
            generation = cls._generation
        value = loader()
        with cls._lock:
            if generation != cls._generation:
                return value
            cls._values.setdefault(id_, value)
            return cls._values[id_]

    @classmethod
    def Read(cls, file: str, section: str, key: str, default=""):
        if str(file).casefold().endswith(".sav") or (key.casefold() in PASSWORD_KEYS):
            return IniRead(file, section, key, default)
        snapshot = cls.Get(("ini", str(file)), lambda: SettingsSnapshot(file))
        return snapshot.Read(section, key, default)

    # Under the lock, so no read lands between the write and the invalidate its hook runs.
    @classmethod
    def Write(cls, value, file: str, section: str, key: str) -> None:
        with cls._lock:
            IniWrite(value, file, section, key)

    @classmethod
    def Invalidate(cls) -> None:
        with cls._lock:
            GuiIniFile.InvalidateIniReads()
            cls._values.clear()
            cls._generation += 1


CommonsIniFile.OnWrite(SettingsCache.Invalidate)
GuiIniFile.OnWrite(SettingsCache.Invalidate)
