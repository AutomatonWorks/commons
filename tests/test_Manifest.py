from HostStubs import App

from automaton_commons.utils import AppVersion, FileHelper, Manifest


class LaunchOptions:
    @staticmethod
    def ManifestJson():
        return [{"key": "open_game", "id": 1}]


class MacroMenu:
    @staticmethod
    def ManifestJson():
        return [{"id": "run"}]


class Lock:
    @staticmethod
    def CatalogJson():
        return [{"id": "Daily"}]


def test_ManifestListsModesMacrosAndLocks(monkeypatch):
    monkeypatch.setattr(FileHelper, "App", App)
    monkeypatch.setattr(AppVersion.AppVersion, "Get", classmethod(lambda cls: "3.3.62"))
    monkeypatch.setattr(AppVersion.AppVersion, "Commons", classmethod(lambda cls: "1.91"))

    built = Manifest.Manifest.Build(LaunchOptions, MacroMenu, Lock)

    assert list(built) == ["manifest_version", "app", "app_version", "commons_version", "launch_modes", "macros", "locks"]
    assert (built["app"], built["app_version"], built["commons_version"]) == (App.name, "3.3.62", "1.91")
    assert built["launch_modes"] == [{"key": "open_game", "id": 1}]
    assert built["macros"] == [{"id": "run"}]
    assert built["locks"] == [{"id": "Daily"}]
