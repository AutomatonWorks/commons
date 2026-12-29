"""XxmiLaunchOptions: puts LaunchDisplay's args into the XXMI importer's launchOptions in
"XXMI Launcher Config.json". XXMI's command line can't carry them: it forwards "-screen-width"
but drops the "1920" after it. The user's own launch options stay; only LaunchDisplay.FLAGS are
replaced. The json is patched as text so XXMI's formatting and key order survive.
XXMI rewrites its config while it runs, so call this only while it is closed.
"""

from __future__ import annotations

import ntpath
import os
import re

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.LaunchDisplay import LaunchDisplay


class XxmiLaunchOptions:
    CONFIG_NAME = "XXMI Launcher Config.json"

    # launcher_path is the conf's xxmi_exe (<root>\Resources\Bin\XXMI Launcher.exe), importer GIMI / SRMI / ZZMI.
    @classmethod
    def Apply(cls, launcherPath: str, importer: str) -> None:
        root = launcherPath
        for _ in range(3):
            root = ntpath.dirname(root)
        path = root + "\\" + cls.CONFIG_NAME
        if not os.path.exists(path):
            Logger.Log("XXMI config not found, launch display options not applied: " + path, LogLevel.WARN)
            return
        with open(path, encoding="utf-8-sig", newline="") as file:
            text = file.read()
        start = cls.ImporterStart(text, importer)
        if start is None:
            Logger.Log(f"XXMI config has no {importer} importer, launch display options not applied", LogLevel.WARN)
            return
        patched = cls._Patch(text, start, importer, LaunchDisplay.Args(), LaunchDisplay.Borderless())
        if patched != text:
            with open(path, "w", encoding="utf-8", newline="") as file:
                file.write(patched)
            Logger.Log(f"Wrote the launch display options into XXMI's {importer} launch options", LogLevel.DEBUG)

    # "Packages" also has a key per importer, so look under "Importers" only.
    # The 0-based index of the importer's object, None when it is missing.
    @staticmethod
    def ImporterStart(text: str, importer: str) -> int | None:
        importers = re.search(r'"Importers"\s*:\s*\{', text)
        if not importers:
            return None
        end = XxmiLaunchOptions._ObjectEnd(text, importers.start())
        found = re.compile('"' + re.escape(importer) + r'"\s*:\s*\{').search(text, importers.start(), end)
        return found.start() if found else None

    # The index after the closing brace of the first object at or after start.
    @staticmethod
    def _ObjectEnd(text: str, start: int) -> int:
        depth = 0
        for token in re.compile(r'"(?:[^"\\]|\\.)*"|[{}]').finditer(text, start):
            if token[0] == "{":
                depth += 1
            elif token[0] == "}":
                depth -= 1
                if depth == 0:
                    return token.end()
        return len(text)

    @classmethod
    def _Patch(cls, text: str, start: int, importer: str, args: str, borderless: bool) -> str:
        optionsPattern = re.compile(r'"launch_options"\s*:\s*"((?:[^"\\]|\\.)*)"')
        enabledPattern = re.compile(r'"use_launch_options"\s*:\s*(true|false)')
        end = cls._ObjectEnd(text, start)
        options = optionsPattern.search(text, start, end)
        enabled = enabledPattern.search(text, start, end)
        if (not options) or (not enabled):
            Logger.Log(f"XXMI's {importer} importer has no launch_options, launch display options not applied", LogLevel.WARN)
            return text
        newOptions = (cls._WithoutManagedFlags(options[1]) + " " + args).strip()
        text = text[:options.start(1)] + newOptions + text[options.end(1):]
        if (args != "") and (enabled[1] == "false"):
            enabled = enabledPattern.search(text, start, cls._ObjectEnd(text, start))
            text = text[:enabled.start(1)] + "true" + text[enabled.end(1):]
        # GIMI hands window_mode to its FPS unlocker, which would otherwise force fullscreen over -popupwindow
        mode = re.compile(r'"window_mode"\s*:\s*"(\w*)"').search(text, start, cls._ObjectEnd(text, start))
        if borderless and mode and (mode[1] != "BORDERLESS"):
            text = text[:mode.start(1)] + "BORDERLESS" + text[mode.end(1):]
        return text

    @staticmethod
    def _WithoutManagedFlags(options: str) -> str:
        for flag, takesValue in LaunchDisplay.FLAGS.items():
            pattern = r"(?<!\S)-" + re.escape(flag) + (r"\s+\S+" if takesValue else "") + r"(?!\S)"
            options = re.sub(pattern, "", options)
        return re.sub(r"\s{2,}", " ", options).strip()
