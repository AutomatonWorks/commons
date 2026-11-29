import json
import sys

from HostStubs import App

from automaton_commons.utils import AppVersion, FileHelper, Manifest


class LaunchOptions:
    @staticmethod
    def ManifestJson():
        return [{"key": "open_game", "id": 1}, {"key": "dailies", "id": 2}, {"key": "tiempo", "id": 3, "label": "Niño"}]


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


def test_ManifestListsModesMacrosAndLocks(monkeypatch):
    _PatchIdentity(monkeypatch)

    built = Manifest.Manifest.Build(LaunchOptions, MacroMenu, Lock)

    assert list(built) == ["manifest_version", "app", "app_version", "commons_version", "launch_modes", "macros", "locks"]
    assert built["manifest_version"] == 2
    assert (built["app"], built["app_version"], built["commons_version"]) == (App.name, "3.3.62", "1.91")
    assert [mode["key"] for mode in built["launch_modes"]] == ["open_game", "dailies", "tiempo"]
    assert [macro["id"] for macro in built["macros"]] == ["run", "stop"]
    assert [lock["id"] for lock in built["locks"]] == ["Daily", "Weekly"]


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
