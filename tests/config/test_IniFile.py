import configparser
import os
import threading
from pathlib import Path

import pytest

from automaton_commons.utils.config.IniFile import (
    IniApply,
    IniDelete,
    IniRead,
    IniReadSection,
    IniReadSectionNames,
    IniWrite,
    ReadBytes,
    ReplaceFiles,
)


def test_MissingFileSectionOrKeyGivesTheDefault(tmp_path):
    path = tmp_path / "test.ini"
    assert IniRead(path, "A", "x", 7) == "7"
    IniWrite("1", path, "A", "x")
    assert IniRead(path, "B", "x", "") == ""
    assert IniRead(path, "A", "missing", False) == "0"


def test_MissingKeyWithoutDefaultRaises(tmp_path):
    path = tmp_path / "test.ini"
    IniWrite("1", path, "A", "x")
    with pytest.raises(OSError):
        IniRead(path, "A", "missing")
    with pytest.raises(OSError):
        IniRead(tmp_path / "absent.ini", "A", "x")


def test_KeyCaseIsKeptAndLookupIgnoresIt(tmp_path):
    path = tmp_path / "test.ini"
    IniWrite("Señora", path, "General", "activeAccount")
    IniWrite("2", path, "general", "ACTIVEACCOUNT")
    assert "activeAccount=2" in path.read_text(encoding="utf-8").splitlines()
    assert IniReadSection(path, "General") == {"activeAccount": "2"}
    assert IniRead(path, "GENERAL", "activeaccount") == "2"


def test_PercentIsNotInterpolated(tmp_path):
    path = tmp_path / "test.ini"
    IniWrite("100%", path, "A", "speed")
    path.write_text(path.read_text(encoding="utf-8") + "[B]\ntemplate=%(name)s %d\n", encoding="utf-8")
    assert IniRead(path, "A", "speed") == "100%"
    assert IniRead(path, "B", "template") == "%(name)s %d"


def test_WritesKeyEqualsValueWithoutSpacesOrBom(tmp_path):
    path = tmp_path / "test.ini"
    IniApply(path, {("General", "Name"): "Señora", ("General", "Count"): 5, ("Flags", "On"): True})
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    lines = [line for line in raw.decode("utf-8").splitlines() if line]
    assert lines == ["[General]", "Name=Señora", "Count=5", "[Flags]", "On=1"]


def test_ReadsAFileWithBom(tmp_path):
    path = tmp_path / "test.ini"
    path.write_bytes(b"\xef\xbb\xbf[A]\r\nx=1\r\n")
    assert IniReadSectionNames(path) == ["A"]
    assert IniRead(path, "A", "x") == "1"


def test_EnclosingQuotesAreDropped(tmp_path):
    path = tmp_path / "test.ini"
    path.write_bytes(b"[A]\r\nq=\"spaced value \"\r\n")
    assert IniRead(path, "A", "q") == "spaced value "


def test_DeleteKeyAndSection(tmp_path):
    path = tmp_path / "test.ini"
    IniApply(path, {("A", "x"): "x", ("A", "y"): "y", ("B", "z"): "z"})
    IniDelete(path, "a", "X")
    assert IniReadSection(path, "A") == {"y": "y"}
    IniDelete(path, "B")
    assert IniReadSectionNames(path) == ["A"]
    assert IniReadSection(path, "B") == {}
    IniDelete(tmp_path / "absent.ini", "A")
    assert not (tmp_path / "absent.ini").exists()


def test_ApplyKeepsUnrelatedKeysAndOrder(tmp_path):
    path = tmp_path / "test.ini"
    IniApply(path, {("A", "first"): 1, ("A", "second"): 2, ("B", "other"): 3})
    IniApply(path, {("A", "first"): 10, ("A", "third"): 30})
    assert IniReadSection(path, "A") == {"first": "10", "second": "2", "third": "30"}
    assert IniRead(path, "B", "other") == "3"


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to swap an open file")
def test_AWriteWaitsForAReaderToFinish(tmp_path):
    path = tmp_path / "test.ini"
    IniApply(path, {("A", "x"): 1})
    reader = open(path, encoding="utf-8")
    threading.Timer(0.1, reader.close).start()
    IniApply(path, {("A", "x"): 2})
    assert reader.closed
    assert IniRead(path, "A", "x") == "2"


def test_AWriteCutShortLeavesTheOldFile(tmp_path, monkeypatch):
    path = tmp_path / "test.ini"
    IniApply(path, {("A", "x"): 1})
    before = path.read_bytes()

    def CutShort(self, handle, **_kwargs):
        handle.write("[A")
        raise KeyboardInterrupt

    monkeypatch.setattr(configparser.ConfigParser, "write", CutShort)
    with pytest.raises(KeyboardInterrupt):
        IniApply(path, {("A", "x"): 2})
    assert path.read_bytes() == before
    monkeypatch.undo()
    IniApply(path, {("A", "x"): 3})
    assert IniRead(path, "A", "x") == "3"
    assert [file.name for file in tmp_path.iterdir()] == ["test.ini"]


def test_ARestoreReplacesWholeFiles(tmp_path):
    paths = [str(tmp_path / name) for name in ("a.ini", "b.ini")]
    IniWrite("1", paths[0], "A", "x")
    ReplaceFiles({path: b"[A]\r\nx=5\r\n" for path in paths})
    assert [ReadBytes(path) for path in paths] == [b"[A]\r\nx=5\r\n"] * 2
    assert sorted(file.name for file in tmp_path.iterdir()) == ["a.ini", "b.ini"]


def test_ABusyFileIsNotTakenForAnEmptyOne(tmp_path, monkeypatch):
    path = tmp_path / "test.ini"
    IniApply(path, {("A", "kept"): 1})
    read = Path.read_text
    refusals = [PermissionError(), PermissionError()]

    def Busy(self, *args, **kwargs):
        if refusals:
            raise refusals.pop()
        return read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", Busy)
    IniApply(path, {("A", "x"): 2})
    assert (IniRead(path, "A", "kept"), IniRead(path, "A", "x")) == ("1", "2")


def test_NoPathReadsAsNoFile():
    assert IniRead("", "A", "x", "none") == "none"
