import json
import sys

from HostStubs import App

from automaton_commons.remote import RemoteSchema
from automaton_commons.utils.storage import FileHelper
from automaton_commons.utils.updates import AppVersion, Manifest
from automaton_gui.screens.settings.schema.SettingsSchema import BoolSetting, Group


class LaunchOptions:
    @staticmethod
    def ManifestJson():
        return [{"key": "open_game"}, {"key": "dailies"}, {"key": "tiempo", "label": "Niño"}]


class MacroMenu:
    @staticmethod
    def ManifestJson():
        return [{"id": "run"}, {"id": "stop"}]


class Lock:
    @staticmethod
    def CatalogJson():
        return [{"id": "Daily"}, {"id": "Weekly"}]


def _PatchIdentity(monkeypatch):
    monkeypatch.setattr(FileHelper, "App", App)
    monkeypatch.setattr(AppVersion.AppVersion, "Get", classmethod(lambda cls: "3.3.62"))
    monkeypatch.setattr(AppVersion.AppVersion, "Commons", classmethod(lambda cls: "1.91"))
    monkeypatch.setattr(RemoteSchema, "AccountGroups", lambda strings: [Group("Run", [BoolSetting("fast", "Fast")])])
    monkeypatch.setattr(RemoteSchema, "StageCatalog", lambda: None)
    monkeypatch.setattr(RemoteSchema, "Strings", lambda: None)


def test_ManifestListsModesMacrosLocksAndRemoteSettings(monkeypatch):
    _PatchIdentity(monkeypatch)

    built = Manifest.Manifest.Build(LaunchOptions, MacroMenu, Lock)

    assert list(built) == ["manifest_version", "app", "app_version", "commons_version", "release_repo", "launch_modes",
                           "account_modes", "macros", "locks", "remote_settings", "remote_api"]
    assert built["manifest_version"] == 5
    assert (built["app"], built["app_version"], built["commons_version"]) == (App.name, "3.3.62", "1.91")
    assert built["release_repo"] == App.releaseRepo
    assert [mode["key"] for mode in built["launch_modes"]] == ["open_game", "dailies", "tiempo"]
    assert [macro["id"] for macro in built["macros"]] == ["run", "stop"]
    assert [lock["id"] for lock in built["locks"]] == ["Daily", "Weekly"]
    assert [f["key"] for f in built["remote_settings"]["groups"][0]["fields"]] == ["fast"]
    assert built["remote_api"]["protocol"] == 1
    assert built["remote_api"]["pipe"].endswith(f"AutomatonWorks.{App.name}.remote")
    assert set(built["remote_api"]["ops"]) == {"accounts", "schema", "read", "write", "locks", "status", "hold",
                                               "stop", "login", "follow", "queueWait", "report", "launch", "macro"}


def test_ExportWritesTheBuiltManifestAtomically(monkeypatch, tmp_path):
    _PatchIdentity(monkeypatch)
    target = tmp_path / "App.manifest.json"
    monkeypatch.setattr(Manifest.FileHelper, "GetManifestFileLocation", staticmethod(lambda: str(target)))

    Manifest.Manifest.Export(LaunchOptions, MacroMenu, Lock)

    text = target.read_text(encoding="utf-8")
    assert json.loads(text) == Manifest.Manifest.Build(LaunchOptions, MacroMenu, Lock)
    assert "Niño" in text
    assert ": " not in text
    assert [entry.name for entry in tmp_path.iterdir()] == ["App.manifest.json"]


def test_ExportKeepsTheOldManifestWhenTheWriteFails(monkeypatch, tmp_path):
    _PatchIdentity(monkeypatch)
    target = tmp_path / "App.manifest.json"
    target.write_text("old", encoding="utf-8")
    monkeypatch.setattr(Manifest.FileHelper, "GetManifestFileLocation", staticmethod(lambda: str(target)))

    def Refuse(src, dst):
        raise PermissionError("locked")

    monkeypatch.setattr(Manifest.os, "replace", Refuse)

    Manifest.Manifest.Export(LaunchOptions, MacroMenu, Lock)

    assert target.read_text(encoding="utf-8") == "old"


def test_IsExportRunReadsTheFirstArgumentCaseInsensitively(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app.exe", "--EXPORT-MANIFEST"])
    assert Manifest.Manifest.IsExportRun()
    monkeypatch.setattr(sys, "argv", ["app.exe", "--other", "--export-manifest"])
    assert not Manifest.Manifest.IsExportRun()
    monkeypatch.setattr(sys, "argv", ["app.exe"])
    assert not Manifest.Manifest.IsExportRun()
