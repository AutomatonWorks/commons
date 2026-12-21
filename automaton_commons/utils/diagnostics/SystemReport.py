"""The game side of the system report: what only commons knows (the game window, the OCR engine, the installed
client and the mods) for Help > About, and the report itself in the log right after the screen report."""

from __future__ import annotations

import configparser
import os

from automaton_commons.libs.Ocr import BACKEND_NAME, Backend
from automaton_commons.screen.capture.LibScreen import GetGameClientSize, GetGameMonitor, IsGameMinimized
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.runtime.I18n import T
from automaton_gui.runtime.Version import Components
from automaton_gui.system.SystemReport import GameFacts, OnOff, RegisterGameFacts, Section, Sections

# HoYoPlay writes the installed version into config.ini beside the game's exe
CLIENT_CONFIG_NAME = "config.ini"
CLIENT_VERSION_KEY = "game_version"


def ClientVersion(gameExe: str) -> str:
    """The game_version in the config.ini beside `gameExe`, "unknown" when there is none."""
    path = os.path.join(os.path.dirname(gameExe), CLIENT_CONFIG_NAME)
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error:
        return "unknown"
    for section in parser.sections():
        if parser.has_option(section, CLIENT_VERSION_KEY):
            return parser.get(section, CLIENT_VERSION_KEY)
    return "unknown"


def _GameExe() -> str:
    section = FileHelperModule.Ini.Config.Section.GENERAL
    return str(SettingsCache.Read(FileHelper.GetConfFileLocation(), section, "game_exe", ""))


def _Window(strings: dict | None) -> str:
    if not FileHelper.GetGamePID():
        return T(strings, "about.not_running", "not running")
    if IsGameMinimized():
        return T(strings, "about.minimized", "minimized")
    width, height = GetGameClientSize()
    return T(strings, "about.window_on_monitor", "{size} on Monitor {number}", size=f"{width}x{height}",
             number=GetGameMonitor())


def _ClientVersion(strings: dict | None) -> str:
    gameExe = _GameExe()
    if gameExe == "":
        return T(strings, "about.not_set", "not set")
    return ClientVersion(gameExe)


def _OcrLanguages(strings: dict | None) -> str:
    languages = Backend.Languages()
    if not languages:
        return T(strings, "about.ocr_model_languages", "built into the model")
    return ", ".join(languages)


def _Mods(strings: dict | None) -> str:
    if ModsToggle.LauncherPath() == "":
        return T(strings, "about.not_set", "not set")
    return OnOff(strings, ModsToggle.Enabled())


def CurrentGameFacts(strings: dict | None) -> GameFacts:
    return GameFacts(window=_Window(strings), ocrEngine=BACKEND_NAME, ocrLanguages=_OcrLanguages(strings),
                     clientVersion=_ClientVersion(strings), mods=_Mods(strings))


def ReportText(sections: list[Section]) -> str:
    """The log's system report: the libraries' versions (the welcome line has the game's), then every section
    with the rows the screen report above it does not already show."""
    libraries = ", ".join(f"{name} {version}" for name, version in Components()[1:])
    lines = ["System report", f"  Dependencies: {libraries}"]
    for section in sections:
        rows = [(row.label, row.value if (row.log is None) else row.log) for row in section.rows]
        lines.extend(f"  {label}: {value}" for label, value in rows if (value != ""))
    return "\n".join(lines) + "\n"


def RegisterWithGui() -> None:
    """Help > About lists the game side's facts from now on."""
    RegisterGameFacts(CurrentGameFacts)


def PrintSystemReport() -> None:
    Logger.Log(ReportText(Sections()), LogLevel.DEBUG)
