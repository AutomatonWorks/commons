import json
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.launch import XxmiLaunchOptions as Module
from automaton_commons.utils.launch.XxmiLaunchOptions import XxmiLaunchOptions

FULL = {"launch_options": "-user", "use_launch_options": False, "window_mode": "Fullscreen"}


@pytest.fixture
def apply(tmp_path, monkeypatch):
    """apply(config, importer) runs on a launcher folder with that config and returns the config left there."""
    monkeypatch.setattr(Module.Logger, "Log", classmethod(lambda cls, message, level=None: None))
    monkeypatch.setattr(Module.LaunchDisplay, "Args", classmethod(lambda cls: "-screen-width 1920"))
    monkeypatch.setattr(Module.LaunchDisplay, "Borderless", classmethod(lambda cls: True))
    file = tmp_path / XxmiLaunchOptions.CONFIG_NAME

    def Apply(config, importer):
        file.write_text(json.dumps(config, indent=4), encoding="utf-8")
        XxmiLaunchOptions.Apply(str(tmp_path) + "\\Resources\\Bin\\XXMI Launcher.exe", importer)
        return json.loads(file.read_text(encoding="utf-8"))

    return Apply


def test_OnlyTheChosenImporterChanges(apply):
    config = {"Importers": {"GIMI": {"Importer": dict(FULL)}, "SRMI": {"Importer": dict(FULL)}}}
    left = apply(config, "GIMI")["Importers"]
    assert left["GIMI"]["Importer"] == {"launch_options": "-user -screen-width 1920", "use_launch_options": True,
                                        "window_mode": "BORDERLESS"}
    assert left["SRMI"]["Importer"] == FULL


@pytest.mark.parametrize("own", [{}, {"launch_options": "{", "use_launch_options": True}])
def test_WhatTheImporterLacksIsNeverTakenFromTheNextOne(apply, own):
    config = {"Importers": {"GIMI": {"Importer": own}, "SRMI": {"Importer": dict(FULL)}}}
    assert apply(config, "GIMI")["Importers"]["SRMI"]["Importer"] == FULL


def test_AnImporterThatIsOnlyAPackageIsNotFound(apply):
    config = {"Importers": {"SRMI": {"Importer": dict(FULL)}}, "Packages": {"GIMI": dict(FULL)}}
    assert apply(config, "GIMI") == config
