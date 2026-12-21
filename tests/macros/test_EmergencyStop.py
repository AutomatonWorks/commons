import sys
import threading

import pytest

# app_bootstrap reads its own process start time at import (OpenProcess)
if sys.platform != "win32":
    pytest.skip("app_bootstrap is Windows-only", allow_module_level=True)

from automaton_commons.utils.config.SettingsCache import SettingsCache  # noqa: E402
from automaton_commons.utils.diagnostics.DevMode import DevMode  # noqa: E402
from automaton_commons.utils.diagnostics.Logger import Logger  # noqa: E402
from automaton_commons.utils.launch.ModsToggle import ModsToggle  # noqa: E402
from automaton_commons.utils.lifecycle import AppBootstrap as AppBootstrapModule  # noqa: E402
from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap  # noqa: E402
from automaton_commons.utils.macros.MacroStack import MacroStack  # noqa: E402
from yorha import Sleep  # noqa: E402


def test_ReloadWithoutFullReloadStopsTheMacroAndKeepsTheProcess(monkeypatch):
    sent = []
    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, message, level: None))
    monkeypatch.setattr(DevMode, "FullReload", classmethod(lambda cls: False))
    monkeypatch.setattr(DevMode, "PerfMetrics", classmethod(lambda cls: False))
    monkeypatch.setattr(ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(ModsToggle, "End", classmethod(lambda cls: None))
    monkeypatch.setattr(SettingsCache, "Invalidate", classmethod(lambda cls: None))
    monkeypatch.setattr(AppBootstrapModule.GuiBridge, "Send", classmethod(lambda cls, type_, data=None: sent.append(type_)))
    monkeypatch.setattr(AppBootstrapModule, "RelaunchOverlapped", lambda argv: sent.append("relaunch"))
    started = threading.Event()

    def Endless():
        started.set()
        while True:
            Sleep(10)

    MacroStack.RunMacro("Endless", Endless)
    assert started.wait(2)
    AppBootstrap.Reload()
    assert MacroStack.WaitUntilStopped(3000)
    assert not MacroStack.Running()
    assert sent == ["close_windows"]
