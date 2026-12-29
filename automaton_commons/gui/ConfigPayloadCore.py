"""ConfigPayloadCore: the game-independent parts of the `config` block payload."""

from __future__ import annotations

import os

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.screen.ImageLoader import ImageLoader
from automaton_commons.utils.storage.FileHelper import FileHelper

# @host: the game's LaunchOption, StageDatabase, StageTypeDatabase and Lock classes, assigned by the game's main.
LaunchOption = None
StageDatabase = None
StageTypeDatabase = None
Lock = None


# The keys every game's config_block() sends; extras holds the game's own.
def ConfigBlockCore(repoName: str, extras: dict | None = None, onlyAvailableLocks: bool = False) -> dict:
    accountsFile = FileHelper.GetAccountFileLocation()

    block = {
        "conf_file": FileHelper.GetConfFileLocation(),
        "sav_file": FileHelper.GetSavFileLocation(),
        "accounts_file": accountsFile if os.path.exists(accountsFile) else "",
        "log_file": FileHelper.GetLogFileLocation(),
        "repo_url": "https://github.com/AutomatonWorks/" + repoName,
        "languages": _ConfigLanguagesJson(),
        "language_default": Locale.DEFAULT,
        "launch_modes": _ConfigLaunchModesJson(),
        "locks": Lock.CatalogJson(onlyAvailableLocks),
        "locks_file": FileHelper.GetLocksFileLocation(),
        "backups_dir": FileHelper.GetBackupFolder(),
        "strings": GuiBridge.Strings(),
    }
    block.update(extras or {})
    return block


_icons: dict[str, str] = {}


def StageIcon(imageName: str) -> str:
    if imageName not in _icons:
        icon = ""
        try:
            icon = ImageLoader.Get(imageName + ".png")
        except RuntimeError:
            pass
        _icons[imageName] = icon
    return _icons[imageName]


def StageTablesJson() -> dict:
    """{"types": [...], "stages": {"<typeId>": [...]}}: the stage DB as the picker reads it."""
    stageTypeDB = StageTypeDatabase.GetInstance()
    stageDB = StageDatabase.GetInstance()

    types = []
    stages = {}
    for typeEntry in stageTypeDB.GetAll():
        typeID = typeEntry.id
        types.append({"id": typeID, "name": typeEntry.name,
                      "presetAllowed": 1 if stageTypeDB.PresetAllowed(typeID) else 0,
                      **stageDB.EnergyTypeJson(typeID), **stageTypeDB.ExtraJson(typeEntry)})
        typeUnits = stageDB.UnitsPerRun(typeID)

        items = []
        for displayName in stageDB.GetAllNamesByTypeID(typeID):
            stage = stageDB.GetByNameAndType(displayName, typeID)
            icon = StageIcon(stage.image)
            items.append({"id": stage.id, "name": displayName, "icon": icon, **stageDB.ExtraJson(stage),
                          **stageDB.EnergyStageJson(typeID, stage.id, typeUnits)})
        stages[str(typeID)] = items

    return {"types": types, "stages": stages}


def _ConfigLanguagesJson() -> list[list[str]]:
    """[code, name] pairs: the conf stores the code, the dropdown shows the name."""
    return [[code, Locale.NAMES.get(code, code)] for code in Locale.Languages()]


# launchMode dropdown: the launch-GUI labels plus LAUNCH_GUI, the "ask every
# time" key the generated conf starts with.
def _ConfigLaunchModesJson() -> list[list]:
    choices = LaunchOption.Choices()
    choices.append([LaunchOption.LAUNCH_GUI, Locale.Get("launch.ask_every_time")])
    return choices
