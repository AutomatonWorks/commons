"""The game side of the system report: the installed client's version and the log's report text."""

from __future__ import annotations

from automaton_commons.utils.diagnostics.SystemReport import ClientVersion, ReportText
from automaton_gui.runtime.Version import Components
from automaton_gui.system.SystemReport import Row, Section


def _GameExe(folder, configText: str | None) -> str:
    if configText is not None:
        (folder / "config.ini").write_text(configText, encoding="utf-8")
    return str(folder / "Game.exe")


def test_client_version_reads_hoyoplays_config_whatever_the_section_case(tmp_path):
    lower = tmp_path / "lower"
    upper = tmp_path / "upper"
    lower.mkdir()
    upper.mkdir()
    assert ClientVersion(_GameExe(lower, "[general]\nchannel=1\ngame_version=3.3.0\n")) == "3.3.0"
    assert ClientVersion(_GameExe(upper, '[General]\nuapc={"hyp":{"uapc":"%x"}}\ngame_version=7.2.0\n')) == "7.2.0"


def test_client_version_unknown_without_a_config(tmp_path):
    assert ClientVersion(_GameExe(tmp_path, None)) == "unknown"
    assert ClientVersion(_GameExe(tmp_path, "[General]\nchannel=1\n")) == "unknown"


def test_report_lists_the_libraries_and_skips_what_the_screen_report_has():
    sections = [Section("Display", [
        Row("Monitor 1", "2560x1440 @ 125%, HDR off", log="125%, HDR off"),
        Row("Night light", "off"),
        Row("Game window", "2560x1440 on Monitor 1", log=""),
    ])]
    text = ReportText(sections)
    libraries = ", ".join(f"{name} {version}" for name, version in Components()[1:])
    assert text.startswith(f"System report\n  Dependencies: {libraries}\n")
    assert "  Monitor 1: 125%, HDR off\n" in text
    assert "  Night light: off\n" in text
    assert "Game window" not in text
    assert "2560x1440" not in text
