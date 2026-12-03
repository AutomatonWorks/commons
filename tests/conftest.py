"""Pytest bootstrap for the commons tests: Qt headless, the fake game registered before any screen is imported."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from automaton_gui import Game
from automaton_gui.FakeGame import GameConf

Game.Register(GameConf)

from HostStubs import host  # noqa: F401
from RemoteFixtures import remote  # noqa: F401
from RemoteRunFixtures import runs  # noqa: F401

from automaton_gui.Testing import (  # noqa: F401
    destroyLeftoverWindows,
    fakeDpapiOffWindows,
    pytest_sessionfinish,
    qapp,
)
