import sys
import threading
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.utils.config.IniFile import IniApply as CommonsIniApply
from automaton_commons.utils.config.IniFile import IniRead, IniReadSection, IniReadSectionNames
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads
from automaton_gui.screens.settings.schema.IniFile import IniApply as GuiIniApply
from automaton_gui.screens.settings.schema.IniFile import IniRead as GuiIniRead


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


def test_ManySettingsShareOneParseUntilInvalidated(host, monkeypatch):
    path = WriteConf('[General]\nlanguage="en"\n[Keys]\nFire=f\n')
    read = Path.read_text
    reads = []

    def Read(file, *args, **kwargs):
        if file == Path(path):
            reads.append(file)
        return read(file, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", Read)
    assert SettingsCache.Read(path, "GENERAL", "Language") == "en"
    assert SettingsCache.Read(path, "keys", "fire") == "f"
    assert SettingsCache.Read(path, "Keys", "missing", False) == "0"
    assert SettingsCache.Read(path, "Keys", "missing", True) == "1"
    assert len(reads) == 1
    SettingsCache.Invalidate()
    assert SettingsCache.Read(path, "Keys", "Fire") == "f"
    assert len(reads) == 2


def test_PasswordsAndLiveSaveDataStayFresh(tmp_path):
    accounts = tmp_path / "accounts.ini"
    save = tmp_path / "state.sav"
    for value in ("first", "second"):
        accounts.write_text(f"[Account0]\nmail=test\npasswd={value}\n", encoding="utf-8")
        save.write_text(f"[State]\nruns={value}\n", encoding="utf-8")
        assert SettingsCache.Read(accounts, "Account0", "mail") == "test"
        assert SettingsCache.Read(accounts, "Account0", "PASSWD") == value
        assert SettingsCache.Read(save, "State", "runs") == value


def test_BothReadersSeeWritesFromAnotherThreadInsideABatch(tmp_path):
    path = tmp_path / "settings.ini"
    CommonsIniApply(path, {("A", "k"): "old"})
    with BatchIniReads():
        assert GuiIniRead(path, "A", "k") == "old"
        for writer, value in ((CommonsIniApply, "commons"), (GuiIniApply, "gui")):
            worker = threading.Thread(target=writer, args=(path, {("A", "k"): value}))
            worker.start()
            worker.join(timeout=3)
            assert not worker.is_alive()
            assert GuiIniRead(path, "A", "k") == IniRead(path, "A", "k") == value


def test_OneParseForNestedSectionAndKeyReads(tmp_path):
    path = tmp_path / "accounts.ini"
    path.write_text('[Account0]\nName="first"\n', encoding="utf-8")
    with BatchIniReads():
        assert IniReadSectionNames(path) == ["Account0"]
        path.write_text("[Account0]\nName=second\n", encoding="utf-8")
        with BatchIniReads():
            assert IniReadSection(path, "account0") == {"Name": "first"}
            assert GuiIniRead(path, "Account0", "name") == '"first"'
        assert IniRead(path, "Account0", "name") == "first"
    assert IniRead(path, "Account0", "name") == "second"
