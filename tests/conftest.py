"""Pytest bootstrap for the commons tests. They run against the ZZZ game, the
only game so far: importing it registers its conf."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import zzz_automaton  # noqa: E402,F401

from HostStubs import host  # noqa: E402,F401
from automaton_gui.Testing import destroyLeftoverWindows, pytest_sessionfinish, qapp  # noqa: E402,F401
