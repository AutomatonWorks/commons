"""Pytest bootstrap for the commons tests: Qt headless, the fake game registered before any screen is imported."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# offscreen Qt finds no fonts by itself, and its stand-in glyphs are three times too wide
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))

from automaton_gui.FakeGame import GameConf
from automaton_gui.runtime import Game

Game.Register(GameConf)

from HostStubs import host, macroReport  # noqa: F401
from RemoteFixtures import remote  # noqa: F401
from RemoteRunFixtures import runs  # noqa: F401

from automaton_gui.preview.Testing import destroyLeftoverWindows, fakeDpapiOffWindows, pytest_sessionfinish, qapp

MAX_WORKERS = 8


def pytest_xdist_auto_num_workers(config):
    """Whole folders run on up to 8 processes; named files stay in one, where starting workers costs more than it saves."""
    runsFolder = any(Path(argument).is_dir() for argument in config.args)
    return min(os.cpu_count() or 1, MAX_WORKERS) if runsFolder else 0
