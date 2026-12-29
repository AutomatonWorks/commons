import datetime
import json
import os
import types
import zipfile
from pathlib import Path

import pytest

from automaton_commons.i18n import Locale as LocaleModule
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.config import IniUpdater as IniUpdaterModule
from automaton_commons.utils.config.IniFile import IniApply, IniRead
from automaton_commons.utils.config.IniUpdater import IniUpdater
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import Backup
from automaton_commons.utils.storage import BackupRunner as BackupRunnerModule
from automaton_commons.utils.storage.BackupRunner import BackupRunner
from automaton_commons.utils.storage.DataActions import DataActions
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_commons.utils.updates.AppVersion import AppVersion
from automaton_gui.config.BackupArchive import BackupError
from automaton_gui.config.Inischema import FindSchema
from automaton_gui.FakeGame import GameConf


@pytest.fixture
def data(host, monkeypatch):
    """The game's data files written from the schema in tmp_path, as on a first start."""
    monkeypatch.setattr(IniUpdaterModule, "SCHEMA_FILE", FindSchema(GameConf.__file__))
    monkeypatch.setattr(AppVersion, "Get", classmethod(lambda cls: "9.9.9"))
    files = Backup.DataFiles()
    IniUpdater.Update({"conf": files["conf"], "accounts": files["accounts"], "sav": files["sav"]})
    Path(files["locks"]).write_text('{"version": 1}', encoding="utf-8")
    return files


@pytest.fixture
def alerts(monkeypatch):
    from automaton_commons.gui.GuiBridge import GuiBridge

    monkeypatch.setattr(LocaleModule, "Lang_en", LangCommons_en)
    monkeypatch.setattr(Locale, "Lang", classmethod(lambda cls: "en"))
    shown = []
    monkeypatch.setattr(GuiBridge, "Alert", classmethod(lambda cls, message, title="": shown.append(message)))
    return shown


def _Rewrite(path, edit):
    with zipfile.ZipFile(path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    edit(entries)
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)


def _Auto(folder, stamp, suffix=""):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{GameConf.APP_NAME}-backup_{stamp}_auto{suffix}.zip")
    Path(path).write_bytes(b"")
    return path


def test_RestoreBringsBackEveryFile(data):
    IniApply(data["conf"], {("General", "theme"): "Original"})
    path = Backup.Create(Backup.MANUAL)
    IniApply(data["conf"], {("General", "theme"): "Changed"})
    Path(data["locks"]).write_text("{}", encoding="utf-8")
    Backup.Restore(path)
    assert IniRead(data["conf"], "General", "theme") == "Original"
    assert Path(data["locks"]).read_text(encoding="utf-8") == '{"version": 1}'


def test_ManifestSaysWhatTheZipIs(data):
    with zipfile.ZipFile(Backup.Create(Backup.MANUAL)) as archive:
        manifest = json.loads(archive.read(Backup.MANIFEST))
    assert manifest["app"] == GameConf.APP_NAME
    assert manifest["appVersion"] == "9.9.9"
    assert manifest["origin"] == "manual"
    assert set(manifest["files"]) == {"conf", "accounts", "sav", "locks"}


def test_FileMissingFromTheZipIsLeftAlone(data):
    path = Backup.Create(Backup.MANUAL)

    def DropLocks(entries):
        manifest = json.loads(entries[Backup.MANIFEST])
        del entries[manifest["files"].pop("locks")]
        entries[Backup.MANIFEST] = json.dumps(manifest)

    _Rewrite(path, DropLocks)
    Path(data["locks"]).write_text("{}", encoding="utf-8")
    Backup.Restore(path)
    assert Path(data["locks"]).read_text(encoding="utf-8") == "{}"


def test_NotAZipIsRefused(data, tmp_path):
    path = tmp_path / "notes.zip"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(BackupError) as error:
        Backup.Validate(str(path))
    assert error.value.textId == "data.restore.not_a_backup"


def test_ZipWithoutManifestIsRefused(data, tmp_path):
    path = tmp_path / "other.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{GameConf.APP_NAME}.conf", "[General]")
    with pytest.raises(BackupError) as error:
        Backup.Validate(str(path))
    assert error.value.textId == "data.restore.not_a_backup"


def test_BackupOfAnotherGameIsRefused(data):
    path = Backup.Create(Backup.MANUAL)

    def OtherApp(entries):
        manifest = json.loads(entries[Backup.MANIFEST])
        manifest["app"] = "HSR-Automaton"
        entries[Backup.MANIFEST] = json.dumps(manifest)

    _Rewrite(path, OtherApp)
    with pytest.raises(BackupError) as error:
        Backup.Validate(path)
    assert error.value.textId == "data.restore.other_app"
    assert error.value.detail == "HSR-Automaton"


def test_FileFromANewerVersionIsRefused(data):
    path = Backup.Create(Backup.MANUAL)

    def NewerConf(entries):
        name = os.path.basename(data["conf"])
        entries[name] = entries[name].replace(b"[Meta]\r\nversion=", b"[Meta]\r\nversion=99")

    _Rewrite(path, NewerConf)
    with pytest.raises(BackupError) as error:
        Backup.Validate(path)
    assert error.value.textId == "data.restore.newer_app"


def test_FileFromAnOlderVersionIsAccepted(data):
    path = Backup.Create(Backup.MANUAL)

    def OlderConf(entries):
        name = os.path.basename(data["conf"])
        text = entries[name].decode("utf-8")
        start = text.index("[Meta]\r\nversion=") + len("[Meta]\r\nversion=")
        end = text.index("\r\n", start)
        entries[name] = (text[:start] + "1" + text[end:]).encode("utf-8")

    _Rewrite(path, OlderConf)
    assert Backup.Validate(path)["app"] == GameConf.APP_NAME


def test_PruneDeletesOnlyTheOldestAutomaticOnes(data):
    folder = FileHelper.GetBackupFolder()
    paths = [_Auto(folder, f"2026-11-2{day}_120000") for day in range(1, 5)]
    manual = os.path.join(folder, f"{GameConf.APP_NAME}-backup_2026-11-01_120000_manual.zip")
    Path(manual).write_bytes(b"")
    assert Backup.Prune(2) == paths[:2]
    assert sorted(os.listdir(folder)) == sorted([os.path.basename(manual)] + [os.path.basename(p) for p in paths[2:]])


def test_LastAutoCountsBackupsWrittenInTheSameSecond(data):
    folder = FileHelper.GetBackupFolder()
    _Auto(folder, "2026-11-20_120000")
    _Auto(folder, "2026-11-25_080000", "-2")
    assert Backup.LastAuto() == datetime.datetime(2026, 11, 25, 8, 0, 0)


def _FreezeClock(monkeypatch, moment):
    class FrozenDatetime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return moment[0]

    frozen = types.SimpleNamespace(datetime=FrozenDatetime, timedelta=datetime.timedelta)
    monkeypatch.setattr(Backup, "datetime", frozen)
    monkeypatch.setattr(BackupRunnerModule, "datetime", frozen)


def test_TwoBackupsInTheSameSecondBothKept(data, monkeypatch):
    _FreezeClock(monkeypatch, [datetime.datetime(2026, 11, 25, 8, 0, 0)])
    first = Backup.Create(Backup.MANUAL)
    second = Backup.Create(Backup.MANUAL)
    assert os.path.basename(first) == f"{GameConf.APP_NAME}-backup_2026-11-25_080000_manual.zip"
    assert os.path.basename(second) == f"{GameConf.APP_NAME}-backup_2026-11-25_080000_manual-2.zip"
    assert os.path.isfile(first) and os.path.isfile(second)
    assert Backup.Validate(first)["origin"] == Backup.Validate(second)["origin"] == "manual"


def test_RunnerWritesTheFirstAutomaticBackup(data):
    BackupRunner.Check()
    assert Backup.LastAuto() is not None


def test_RunnerWaitsForTheInterval(data, monkeypatch):
    moment = [datetime.datetime(2026, 11, 25, 8, 0, 0)]
    _FreezeClock(monkeypatch, moment)
    _Auto(FileHelper.GetBackupFolder(), "2026-11-25_080000")
    folder = FileHelper.GetBackupFolder()

    moment[0] = datetime.datetime(2026, 11, 26, 7, 59, 59)
    BackupRunner.Check()
    assert len(os.listdir(folder)) == 1

    moment[0] = datetime.datetime(2026, 11, 26, 8, 0, 0)
    BackupRunner.Check()
    assert sorted(os.listdir(folder)) == [
        f"{GameConf.APP_NAME}-backup_2026-11-25_080000_auto.zip",
        f"{GameConf.APP_NAME}-backup_2026-11-26_080000_auto.zip",
    ]


def test_RunnerDoesNothingWhenSwitchedOff(data):
    IniApply(data["conf"], {("Backups", "backup_auto"): 0})
    SettingsCache.Invalidate()
    BackupRunner.Check()
    assert Backup.LastAuto() is None


def test_RestoreActionBacksUpFirstAndRestarts(data, alerts):
    path = Backup.Create(Backup.MANUAL)
    restarts = []
    DataActions.Handle("restore", path, True, lambda: restarts.append(1))
    assert restarts == [1]
    assert alerts == []
    assert len(os.listdir(FileHelper.GetBackupFolder())) == 2


def test_RefusedRestoreTellsWhyAndDoesNotRestart(data, alerts, tmp_path):
    path = tmp_path / "notes.zip"
    path.write_text("hello", encoding="utf-8")
    restarts = []
    DataActions.Handle("restore", str(path), True, lambda: restarts.append(1))
    assert restarts == []
    assert len(alerts) == 1
    assert not os.path.isdir(FileHelper.GetBackupFolder())


def test_CreateActionSaysWhereTheBackupWent(data, alerts):
    DataActions.Handle("create", "", False, lambda: None)
    assert len(alerts) == 1
    assert os.listdir(FileHelper.GetBackupFolder())[0] in alerts[0]


def test_ABackupNameWithAnImpossibleDateIsLeftOut(data):
    folder = Path(FileHelper.GetBackupFolder())
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{GameConf.APP_NAME}-backup_2026-02-31_120000_auto.zip").write_bytes(b"")
    assert Backup.LastAuto() is None
