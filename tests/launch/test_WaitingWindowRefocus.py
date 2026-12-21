import threading

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.macros.MacroStack import MacroStack


class _PickerHost:
    """A GUI host whose picker stays open until the test answers it."""

    def __init__(self) -> None:
        self.reply = None
        self.opened = threading.Event()

    def Handle(self, message, reply) -> None:
        self.reply = reply
        self.opened.set()

    def ShownWindowHwnd(self) -> int:
        return 0


def _Quiet(monkeypatch) -> list[str]:
    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, message, level: None))
    monkeypatch.setattr(DevMode, "PerfMetrics", classmethod(lambda cls: False))
    monkeypatch.setattr(ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(ModsToggle, "End", classmethod(lambda cls: None))
    monkeypatch.setattr(SettingsCache, "Invalidate", classmethod(lambda cls: None))
    monkeypatch.setattr(GuiBridge, "_Post", classmethod(lambda cls, fn: fn()))
    monkeypatch.setattr(GuiBridge, "_GameHwnd", staticmethod(lambda: 0))
    activations = []
    monkeypatch.setattr(GuiBridge, "ActivateHostWindow", classmethod(lambda cls: activations.append("activate")))
    return activations


def test_PressingAMacroWhileItsPickerWaitsBringsThePickerBack(monkeypatch):
    activations = _Quiet(monkeypatch)
    host = _PickerHost()
    monkeypatch.setattr(GuiBridge, "_host", host)

    MacroStack.RunMacro("Full auto", lambda: GuiBridge.RequestWhileShown("show_stage_select"))
    assert host.opened.wait(2)
    MacroStack.RunMacro("Full auto", lambda: None)
    assert activations == ["activate"]
    host.reply("stage_cancelled", {})
    assert MacroStack.WaitUntilStopped(3000)
    assert not GuiBridge.WaitingOnWindow()


def test_PressingAMacroWhileAnotherRunsWithoutAWindowLeavesFocusAlone(monkeypatch):
    activations = _Quiet(monkeypatch)
    running = threading.Event()
    release = threading.Event()

    def Busy():
        running.set()
        release.wait(2)

    MacroStack.RunMacro("Busy", Busy)
    assert running.wait(2)
    MacroStack.RunMacro("Busy", lambda: None)
    release.set()
    assert MacroStack.WaitUntilStopped(3000)
    assert activations == []
