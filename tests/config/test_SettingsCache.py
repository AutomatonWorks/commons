import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.utils.config.IniFile import IniApply as CommonsIniApply  # noqa: E402
from automaton_commons.utils.config.SettingsCache import SettingsCache  # noqa: E402
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402
from automaton_gui.screens.settings.schema.IniFile import IniApply as GuiIniApply  # noqa: E402


def WriteConf(text: str) -> str:
    path = FileHelper.GetConfFileLocation()
    with open(path, "w", encoding="utf-8", newline="\r\n") as file:
        file.write(text)
    return path


def test_WriteIsSeenByTheNextRead(host):
    path = WriteConf("[General]\nlanguage=en\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    SettingsCache.Write("de", path, "General", "language")
    assert SettingsCache.Read(path, "General", "language", "") == "de"


def test_AFileChangedOutsideTheAppIsNotPickedUpUntilInvalidated(host):
    path = WriteConf("[General]\nlanguage=en\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    WriteConf("[General]\nlanguage=fr\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    SettingsCache.Invalidate()
    assert SettingsCache.Read(path, "General", "language", "") == "fr"


def test_AWriteThroughCommonsIniFileDropsTheCache(host):
    path = WriteConf("[General]\nlanguage=en\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    CommonsIniApply(path, {("General", "language"): "de"})
    assert SettingsCache.Read(path, "General", "language", "") == "de"


def test_AWriteThroughTheGuiIniFileDropsTheCache(host):
    path = WriteConf("[General]\nlanguage=en\n")
    assert SettingsCache.Read(path, "General", "language", "") == "en"
    GuiIniApply(path, {("General", "language"): "it"})
    assert SettingsCache.Read(path, "General", "language", "") == "it"


def test_AValueReadBeforeAnInvalidateIsNotKept(host):
    def Loader():
        SettingsCache.Invalidate()
        return "old"

    assert SettingsCache.Get("race", Loader) == "old"
    assert SettingsCache.Get("race", lambda: "new") == "new"
