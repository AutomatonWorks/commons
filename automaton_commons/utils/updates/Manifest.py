"""Manifest: <App.name>.manifest.json next to the conf, the only place Ultra-Automaton
learns this automaton's launch modes, macros and the account settings it may change from. Written on
every start; started with EXPORT_ARG the automaton writes it and exits before anything else.
"""

from __future__ import annotations

import json
import os
import sys

from automaton_commons.remote import RemoteApi, RemoteSchema
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_commons.utils.updates.AppVersion import AppVersion


class Manifest:
    # Bump when the file's shape changes, Ultra compares it with the version it expects.
    VERSION = 5
    EXPORT_ARG = "--export-manifest"

    @classmethod
    def Build(cls, launchOptions, macroMenu, lockClass) -> dict:
        return {
            "manifest_version": cls.VERSION,
            "app": FileHelperModule.App.name,
            "app_version": AppVersion.Get(),
            "commons_version": AppVersion.Commons(),
            # the manager checks its latest release for a newer version
            "release_repo": FileHelperModule.App.releaseRepo,
            "launch_modes": launchOptions.ManifestJson(),
            "account_modes": AccountLaunch.Modes(),
            "macros": macroMenu.ManifestJson(),
            "locks": lockClass.CatalogJson(),
            "remote_settings": RemoteSchema.ManifestJson(),
            "remote_api": RemoteApi.ManifestJson(),
        }

    @classmethod
    def Export(cls, launchOptions, macroMenu, lockClass) -> None:
        text = json.dumps(cls.Build(launchOptions, macroMenu, lockClass), ensure_ascii=False, separators=(",", ":"))
        path = FileHelper.GetManifestFileLocation()
        # written aside and moved in, so Ultra never reads half a file
        try:
            with open(path + ".tmp", "w", encoding="utf-8", newline="") as tmpFile:
                tmpFile.write(text)
            os.replace(path + ".tmp", path)
        except OSError as e:
            Logger.Log("Could not write the manifest: " + str(e), LogLevel.WARN)

    @classmethod
    def IsExportRun(cls) -> bool:
        return (len(sys.argv) >= 2) and (sys.argv[1].lower() == cls.EXPORT_ARG)
