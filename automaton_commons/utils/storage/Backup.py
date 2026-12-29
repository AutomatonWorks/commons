"""Backups of the app's data files as one zip in the backups folder: create, check, restore and prune.
A zip holds backup.json (what it is and which file is which) and the files under their own names; a restore
writes each one to where this app keeps that file, never to a path taken from the zip."""

from __future__ import annotations

import datetime
import json
import os
import re
import zipfile

from automaton_commons.utils.config import IniUpdater as IniUpdaterModule
from automaton_commons.utils.config.IniFile import ReadBytes, ReplaceFiles
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_commons.utils.updates.AppVersion import AppVersion
from automaton_gui.config import BackupArchive, Inischema
from automaton_gui.config.BackupArchive import MANIFEST, MANIFEST_SCHEMA, MANIFEST_VERSION

AUTO = "auto"
MANUAL = "manual"
_STAMP_FORMAT = "%Y-%m-%d_%H%M%S"


def DataFiles() -> dict[str, str]:
    """kind (BackupArchive.DATA_KINDS) -> path of every file a backup can hold."""
    return {
        "conf": FileHelper.GetConfFileLocation(),
        "accounts": FileHelper.GetAccountFileLocation(),
        "sav": os.path.join(FileHelper.dataDir, FileHelperModule.Ini.Save.NAME + ".sav"),
        "locks": FileHelper.GetLocksFileLocation(),
    }


def Create(origin: str) -> str:
    """Writes a backup of every data file and returns its path."""
    folder = FileHelper.GetBackupFolder()
    os.makedirs(folder, exist_ok=True)
    now = datetime.datetime.now()
    sources = DataFiles()
    contents = {kind: ReadBytes(path) for kind, path in sources.items() if os.path.isfile(path)}
    manifest = {
        "version": MANIFEST_VERSION,
        "schema": MANIFEST_SCHEMA,
        "app": FileHelperModule.App.name,
        "appVersion": AppVersion.Get(),
        "created": now.isoformat(timespec="seconds"),
        "origin": origin,
        "files": {kind: os.path.basename(sources[kind]) for kind in contents},
    }
    path = _FreePath(folder, f"{FileHelperModule.App.name}-backup_{now.strftime(_STAMP_FORMAT)}_{origin}")
    temporary = path + ".tmp"
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MANIFEST, json.dumps(manifest, indent=2))
        for kind, content in contents.items():
            archive.writestr(manifest["files"][kind], content)
    os.replace(temporary, path)
    return path


def Validate(path: str) -> dict:
    """The zip's manifest when this app can restore it; BackupError otherwise."""
    iniFiles = Inischema.LoadSchema(IniUpdaterModule.SCHEMA_FILE).FILES
    return BackupArchive.Validate(path, FileHelperModule.App.name, iniFiles)


def Restore(path: str) -> None:
    """Replaces the data files with the zip's; a file the zip does not hold is left as it is."""
    manifest = Validate(path)
    targets = DataFiles()
    ReplaceFiles({targets[kind]: content for kind, content in BackupArchive.ReadFiles(path, manifest).items()})


def Prune(keep: int) -> list[str]:
    """Deletes the oldest automatic backups beyond `keep` and returns them; manual ones are never deleted."""
    autos = _Backups(AUTO)
    removed = []
    for _, path in autos[:max(len(autos) - keep, 0)]:
        os.remove(path)
        removed.append(path)
    return removed


def LastAuto() -> datetime.datetime | None:
    autos = _Backups(AUTO)
    if len(autos) == 0:
        return None
    return autos[-1][0]


# (time, path) of the backups of that origin in the folder, oldest first
def _Backups(origin: str) -> list[tuple[datetime.datetime, str]]:
    folder = FileHelper.GetBackupFolder()
    if not os.path.isdir(folder):
        return []
    pattern = re.compile(
        re.escape(FileHelperModule.App.name) + r"-backup_(\d{4}-\d{2}-\d{2}_\d{6})_" + origin + r"(-\d+)?\.zip")
    found = []
    for name in os.listdir(folder):
        match = pattern.fullmatch(name)
        if match is None:
            continue
        try:
            stamp = datetime.datetime.strptime(match.group(1), _STAMP_FORMAT)
        except ValueError:
            # a file renamed by hand to a date that does not exist
            continue
        found.append((stamp, os.path.join(folder, name)))
    return sorted(found)


# two backups in the same second get -2, -3... like the manager's
def _FreePath(folder: str, stem: str) -> str:
    path = os.path.join(folder, stem + ".zip")
    number = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{stem}-{number}.zip")
        number += 1
    return path
