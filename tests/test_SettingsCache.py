import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.utils.FileHelper import FileHelper  # noqa: E402
from automaton_commons.utils.SettingsCache import SettingsCache  # noqa: E402


def WriteConf(text: str) -> str:
    path = FileHelper.GetConfFileLocation()
    with open(path, "w", encoding="utf-8", newline="\r\n") as file:
        file.write(text)
    return path


def test_ReadIsMemoized(host):
    calls = []
    assert SettingsCache.Get("id", lambda: calls.append(1) or "value") == "value"
    assert SettingsCache.Get("id", lambda: calls.append(1) or "other") == "value"
    assert len(calls) == 1


def test_WriteIsSeenByTheNextRead(host):
    path = WriteConf("[General]\nlanguage=en\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    SettingsCache.Write("de", path, "General", "language")
    assert SettingsCache.Read(path, "General", "language", "") == "de"


def test_AFileChangedOnDiskDropsTheCache(host):
    path = WriteConf("[General]\nlanguage=en\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    WriteConf("[General]\nlanguage=fr-longer\n")
    os.utime(path, ns=(1, 1))
    assert SettingsCache.Read(path, "General", "language", "") == "fr-longer"


def test_MissingKeyFallsBackToTheDefault(host):
    path = WriteConf("[General]\n")
    assert SettingsCache.Read(path, "General", "absent", 7) == "7"
