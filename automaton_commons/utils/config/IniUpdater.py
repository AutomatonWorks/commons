"""IniUpdater: has automaton_gui/inischema.py bring the game's INI files in line
with the game's utils/config/IniGenerator.py (create, migrate, rewrite) before anything reads them."""

from __future__ import annotations

import traceback

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper

# @host: the game's IniGenerator.py path, assigned by the game's main.
SCHEMA_FILE = None


class IniUpdater:

    # files: dict of schema file name -> path, e.g. {"conf": CONF_FILE, "accounts": ...}
    @staticmethod
    def Update(files: dict) -> None:
        from automaton_gui.config import Inischema

        lines = []
        try:
            schemaFiles = Inischema.LoadSchema(SCHEMA_FILE).FILES
            for name, path in files.items():
                if name not in schemaFiles:
                    raise KeyError(f"{name} is not one of the schema's files: {', '.join(schemaFiles)}")
                message = Inischema.Update(schemaFiles[name], path, FileHelper.App.name)
                if message:
                    lines.append(message)
        except Exception:
            from automaton_commons.gui.GuiBridge import GuiBridge
            from automaton_commons.i18n.Locale import Locale
            text = traceback.format_exc().strip("\r\n ")
            Logger.Log("Updating the settings files failed:\n" + text, LogLevel.ERROR)
            GuiBridge.Alert(Locale.Get("settings.update_failed.message").replace("{details}", text),
                            Locale.Get("settings.update_failed.title"))
            raise SystemExit(1)
        for line in lines:
            if line != "":
                Logger.Log(line, LogLevel.INFO)
