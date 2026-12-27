import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.launch import LaunchDisplay as Module
from automaton_commons.utils.launch import RememberedSize as RememberedModule
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay

MONITORS = {1: (0, 0, 3440, 1440), 2: (3440, 0, 5360, 1080), 3: (0, 1440, 1366, 2208)}


@pytest.fixture
def launch(monkeypatch):
    state = {"launch_resolution": "", "launch_display": "", "primary": 1, "remembered": None}
    monkeypatch.setattr(Module.Logger, "Log", classmethod(lambda cls, message, level=None: None))
    monkeypatch.setattr(Module, "MonitorGet", MONITORS.get)
    monkeypatch.setattr(Module, "MonitorGetPrimary", lambda: state["primary"])
    monkeypatch.setattr(Module, "RememberedSize", lambda: state["remembered"])
    monkeypatch.setattr(LaunchDisplay, "MonitorAt", classmethod(lambda cls, path: {"uw": 1, "fhd": 2}.get(path, 0)))
    monkeypatch.setattr(LaunchDisplay, "_Conf", staticmethod(lambda key, default: state.get(key, default)))
    monkeypatch.setattr(LaunchDisplay, "_armed", False)
    return state


@pytest.mark.parametrize("saved, display, primary, remembered, expected", [
    ("2560x1440", "", 1, (3440, 1440), (2560, 1440)),
    ("3440x1440", "", 2, (3440, 1440), (1920, 1080)),
    ("3440x1440", "", 2, None, (1920, 1080)),
    ("3440x1440", "fhd", 1, (1280, 720), (1280, 720)),
    ("3440x1440", "unplugged", 2, None, (1920, 1080)),
    ("", "", 1, (3440, 1440), None),
    ("", "", 1, None, None),
    ("", "", 2, (3440, 1440), (1920, 1080)),
    ("", "uw", 2, (3440, 1440), None),
    ("", "", 3, (3440, 1440), (1366, 768)),
], ids=["saved-fits", "saved-too-big", "saved-too-big-no-memory", "saved-too-big-memory-fits", "unplugged-uses-primary",
        "memory-fits", "nothing-known", "memory-too-big", "memory-fits-launch-display", "no-supported-size-fits"])
def test_TheGameNeverStartsBiggerThanItsMonitor(launch, saved, display, primary, remembered, expected):
    launch.update({"launch_resolution": saved, "launch_display": display, "primary": primary, "remembered": remembered})
    assert LaunchDisplay.Resolution() == expected


@pytest.mark.parametrize("display, primary, expected", [
    ("", 1, (3440, 1440)), ("", 3, (1366, 768)), ("fhd", 1, (1920, 1080)), ("unplugged", 1, (3440, 1440)),
])
def test_NativeIsTheMonitorsOwnSize(launch, display, primary, expected):
    launch.update({"launch_resolution": "native", "launch_display": display, "primary": primary, "remembered": (1280, 720)})
    assert LaunchDisplay.Resolution() == expected


def test_TheSizeThatFitsGoesOnTheCommandLine(launch):
    launch.update({"primary": 2, "remembered": (3440, 1440)})
    assert LaunchDisplay.Args() == "-screen-width 1920 -screen-height 1080"


class FakeKey:
    def __enter__(self):
        return self

    def __exit__(self, *_error):
        return False


def _Game(monkeypatch, tmp_path, values):
    """A game folder with its app.info; `values` is what its registry key holds."""
    opened = []
    monkeypatch.setattr(RememberedModule.FileHelper, "GetConfFileLocation", staticmethod(lambda: ""))
    monkeypatch.setattr(RememberedModule.SettingsCache, "Read", classmethod(lambda cls, *_key: str(tmp_path / "Game.exe")))

    def QueryValueEx(_key, name):
        if name not in values:
            raise FileNotFoundError(name)
        return values[name], 4

    monkeypatch.setattr(RememberedModule.winreg, "OpenKey", lambda _root, path: opened.append(path) or FakeKey())
    monkeypatch.setattr(RememberedModule.winreg, "QueryValueEx", QueryValueEx)
    (tmp_path / "Game_Data").mkdir()
    (tmp_path / "Game_Data" / "app.info").write_text("Company\nThe Game", encoding="utf-8")
    return opened


def test_TheRememberedSizeComesFromTheGamesOwnKey(host, monkeypatch, tmp_path):
    opened = _Game(monkeypatch, tmp_path, {RememberedModule.WIDTH_VALUE: 3440, RememberedModule.HEIGHT_VALUE: 1440})
    assert RememberedModule.RememberedSize() == (3440, 1440)
    assert opened == [r"Software\Company\The Game"]


def test_AGameThatNeverRanRemembersNothing(host, monkeypatch, tmp_path):
    _Game(monkeypatch, tmp_path, {})
    assert RememberedModule.RememberedSize() is None


def test_WithoutAGameFolderNothingIsRemembered(host, monkeypatch, tmp_path):
    _Game(monkeypatch, tmp_path, {})
    (tmp_path / "Game_Data" / "app.info").unlink()
    assert RememberedModule.RememberedSize() is None
