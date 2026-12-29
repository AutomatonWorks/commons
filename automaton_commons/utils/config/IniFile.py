"""IniRead, IniWrite, IniApply and IniDelete on configparser.

Reading and writing ini files is an accepted divergence from AHK: the files are parsed and rewritten whole
with configparser, so comments are not kept. Sections and keys are looked up ignoring case, like the
Windows INI API, and keep their case when written. Lines are written as key=value, which Ultra reads.
"""

from __future__ import annotations

import configparser
import os
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

_MISSING = object()
_QUOTES = ("'", '"')
# the GUI's writer has its own suffix: it does not take _lock
TEMPORARY = ".tmp"
BUSY_TRIES = 100
BUSY_PAUSE_S = 0.01
# Two threads must never interleave a read and rewrite of the same file.
_lock = threading.RLock()
# Run after every write, outside _lock: SettingsCache drops what it read (its lock is taken before _lock in
# SettingsCache.Write, so taking it under _lock could deadlock).
_afterWrite: list[Callable[[], None]] = []


def OnWrite(fn: Callable[[], None]) -> None:
    _afterWrite.append(fn)


def _Written() -> None:
    for fn in _afterWrite:
        fn()


# Windows refuses to swap a file someone is reading, and to open one being swapped. Both last an instant.
def _WhenFree[T](action: Callable[[], T]) -> T:
    for _ in range(BUSY_TRIES):
        try:
            return action()
        except PermissionError:
            time.sleep(BUSY_PAUSE_S)
    return action()


def _Load(file: str | Path) -> configparser.ConfigParser:
    # Values may hold a literal %, and key case is kept as written.
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    # "" stands for no file, and Path("") is the current folder
    if Path(file).is_dir():
        return parser
    # not parser.read: it takes a busy file for an empty one, and the next write would save it so
    try:
        parser.read_string(_WhenFree(lambda: Path(file).read_text(encoding="utf-8-sig")), str(file))
    except FileNotFoundError:
        pass
    return parser


# Written beside the file and swapped in: the app can be killed at any point of a write.
def _Save(parser: configparser.ConfigParser, file: str | Path) -> None:
    temporary = f"{file}{TEMPORARY}"
    with open(temporary, "w", encoding="utf-8") as handle:
        parser.write(handle, space_around_delimiters=False)
    _WhenFree(partial(os.replace, temporary, file))


def _Find(names: list[str], wanted: str) -> str | None:
    folded = wanted.casefold()
    for name in names:
        if name.casefold() == folded:
            return name
    return None


def _Unquoted(value: str) -> str:
    """GetPrivateProfileString drops one pair of enclosing quotes; IniRead returns what it returns."""
    if (len(value) >= 2) and (value[0] in _QUOTES) and (value[-1] == value[0]):
        return value[1:-1]
    return value


def _Text(value: object) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _SectionValues(parser: configparser.ConfigParser, section: str) -> dict[str, str] | None:
    sectionName = _Find(parser.sections(), section)
    if sectionName is None:
        return None
    return {key: _Unquoted(value) for key, value in parser[sectionName].items()}


def IniRead(file: str | Path, section: str, key: str, default: object = _MISSING) -> str:
    """The value of `key`; `default` when the file, section or key is missing, OSError without one."""
    with _lock:
        values = _SectionValues(_Load(file), section) or {}
    keyName = _Find(list(values), key)
    if keyName is not None:
        return values[keyName]
    if default is _MISSING:
        raise OSError(f"Key not found: [{section}] {key} in {file}")
    return _Text(default)


def IniApply(file: str | Path, updates: dict[tuple[str, str], object]) -> None:
    """Writes every {(section, key): value} of `updates` in one rewrite of the file."""
    with _lock:
        parser = _Load(file)
        for (section, key), value in updates.items():
            sectionName = _Find(parser.sections(), section)
            if sectionName is None:
                parser.add_section(section)
                sectionName = section
            keyName = _Find(list(parser[sectionName]), key) or key
            parser[sectionName][keyName] = _Text(value)
        _Save(parser, file)
    _Written()


def IniWrite(value: object, file: str | Path, section: str, key: str) -> None:
    IniApply(file, {(section, key): value})


# A file as it is on disk, never caught halfway through a rewrite by this module (the backups read them so).
def ReadBytes(file: str | Path) -> bytes:
    with _lock:
        return _WhenFree(Path(file).read_bytes)


# {path: content} written in one go, so no write of this module lands between them (a backup restore).
def ReplaceFiles(contents: dict[str, bytes]) -> None:
    with _lock:
        for file, content in contents.items():
            temporary = f"{file}{TEMPORARY}"
            Path(temporary).write_bytes(content)
            _WhenFree(partial(os.replace, temporary, file))
    _Written()


def IniDelete(file: str | Path, section: str, key: str | None = None) -> None:
    """Deletes `key` from `section`, or the whole section when no key is given."""
    with _lock:
        parser = _Load(file)
        sectionName = _Find(parser.sections(), section)
        if sectionName is None:
            return
        if key is None:
            parser.remove_section(sectionName)
        else:
            keyName = _Find(list(parser[sectionName]), key)
            if keyName is None:
                return
            parser.remove_option(sectionName, keyName)
        _Save(parser, file)
    _Written()


def IniReadSectionNames(file: str | Path) -> list[str]:
    with _lock:
        return _Load(file).sections()


def IniReadSection(file: str | Path, section: str) -> dict[str, str]:
    """The keys of `section` in file order; empty when the file or section is missing."""
    with _lock:
        return _SectionValues(_Load(file), section) or {}
