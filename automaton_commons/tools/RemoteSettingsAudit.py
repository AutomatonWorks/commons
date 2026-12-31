"""Check a game's desktop account form against the schema it publishes to the Manager."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path


def CheckGame(package: str, dataDir: Path) -> None:
    # AssignHosts changes process globals, and FileHelper picks its data folder at import time.
    result = subprocess.run(
        [sys.executable, "-m", "automaton_commons.tools.RemoteSettingsAudit", package],
        env={**os.environ, "AUTOMATON_DATA_DIR": str(dataDir), "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, timeout=120, check=False,
    )
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout)


def CheckCoverage(settings: list, manifest: dict, extraKeys: set[str]) -> None:
    from automaton_commons.remote.RemoteSchema import IDENTITY_KEYS, Excluded

    fields = {field["key"]: field for group in manifest["groups"] for field in group["fields"]}
    required = set(extraKeys)
    forbidden = set(IDENTITY_KEYS)
    for setting in settings:
        keys = {setting.key}
        if setting.stageKey:
            keys.add(setting.stageKey)
        if Excluded(setting):
            forbidden.update(key.casefold() for key in keys)
        else:
            required.update(keys)

    missing = sorted(required - fields.keys())
    exposed = sorted(key for key in fields if key.casefold() in forbidden)
    unsupported = sorted(key for key, field in fields.items() if field.get("fallback", field["type"]) not in
                         {"bool", "number", "choice", "multi_choice", "stage"})
    problems = []
    if missing:
        problems.append(f"Missing Manager settings: {missing}. Map their control or declare them localOnly.")
    if exposed:
        problems.append(f"Local settings exposed to the Manager: {exposed}")
    if unsupported:
        problems.append(f"No generic Manager control for: {unsupported}")
    if problems:
        raise AssertionError("\n".join(problems))


def _ExtraKeys(conf, block: dict) -> set[str]:
    keys = {limit["key"] for limits in block.get("lock_limits", {}).values() for limit in limits}
    if conf.PRESET_TYPE_KEY and conf.PRESET_STAGE_KEY:
        keys.add("preset_stage")
    if teams := block.get("stage_teams"):
        if teams.get("default_key"):
            keys.add(teams["default_key"])
        for team in teams["teams"]:
            if not team.get("dev_only"):
                keys.update(team[name] for name in ("enabled_key", "slot_key", "mindscape_key") if team.get(name))
    return keys


def _CheckPublishedForm(package: str) -> None:
    main = importlib.import_module(f"{package}.Main")
    from automaton_commons.remote import RemoteSchema
    from automaton_commons.utils.launch import LaunchFlow
    from automaton_commons.utils.storage.FileHelper import FileHelper
    from automaton_gui.runtime import Game

    main.AssignHosts()
    FileHelper.GenerateFolderStructure()
    block = LaunchFlow.configBlock()
    conf = Game.Module()
    groups = conf.AccountSchema(block.get("dailies_areas", []), block.get("dailies_default", conf.DAILIES_AREA_DEFAULT),
                                strings=block["strings"])
    settings = [setting for group in groups for row in group.rows for setting in row]
    if hasattr(conf, "PresetRemoteSettings"):
        settings.extend(conf.PresetRemoteSettings(block["strings"]))
    CheckCoverage(settings, RemoteSchema.ManifestJson(), _ExtraKeys(conf, block))


if __name__ == "__main__":
    _CheckPublishedForm(sys.argv[1])
