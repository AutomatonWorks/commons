"""What one macro leaves in the report never reaches the next one's."""

import pytest

from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.macros.MacroStack import MacroStack


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(Logger, "Log", classmethod(lambda cls, message, level: None))
    monkeypatch.setattr(DevMode, "PerfMetrics", classmethod(lambda cls: False))
    monkeypatch.setattr(ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(ModsToggle, "End", classmethod(lambda cls: None))
    monkeypatch.setattr(SettingsCache, "Invalidate", classmethod(lambda cls: None))

    def Run(macro) -> None:
        MacroStack.RunMacro("Macro", macro)
        assert MacroStack.WaitUntilStopped(3000)

    return Run


def _Names(report) -> list[str]:
    return [item["name"] for item in report.message]


def test_AMacroStartsWithoutTheItemsOfTheOneBefore(run, macroReport):
    run(lambda: macroReport.AddItem("done", "Mail"))
    run(lambda: macroReport.AddItem("done", "Errands"))
    assert _Names(macroReport) == ["Errands"]


def test_AMacroInsideAnotherKeepsItsItems(run, macroReport):
    def Outer() -> None:
        macroReport.AddItem("done", "Errands")
        MacroStack.RunMacro("Inner", lambda: macroReport.AddItem("done", "Mail"))

    run(Outer)
    assert _Names(macroReport) == ["Errands", "Mail"]
