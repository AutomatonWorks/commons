"""The depth model and the two libraries it needs, downloaded the first time a macro asks for them.

The exe ships none of it. The files are pinned by checksum and unpacked in <data folder>/lib/<PACK>; a new set of files
needs a new PACK number, and the folders of older ones are removed.
"""

from __future__ import annotations

import importlib
import shutil
import sys
import threading
import zipfile
from pathlib import Path
from typing import NamedTuple

from automaton_commons.updates.FileDownload import Download, Open, OpenUrl
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper as FileHelperModule


class PackFile(NamedTuple):
    name: str
    url: str
    size: int
    sha256: str


PACK_PREFIX = "vision-"
PACK = PACK_PREFIX + "1"
MODEL = PackFile(
    "model.onnx",
    "https://huggingface.co/Rishabh12j/depth-anything-v2-metric-indoor-small-ONNX/resolve/"
    "9997d351b740748a0e9d6fa9ccd307a2d7553732/onnx/model.onnx",
    99124506, "c030d091f7bc81d6ae984b932f69cef5a28d1056f6b3993a5cfbd28c298a7ed5")
# Wheels are zip files; these two are for the Python the exe is built with
WHEELS = (
    PackFile(
        "onnxruntime.whl",
        "https://files.pythonhosted.org/packages/da/50/bcc038601b4c044f07925ac11dc04e8ad4bbea87db9b4b3a2ac0823c6ddb/"
        "onnxruntime-1.32.0-cp314-cp314-win_amd64.whl",
        17123630, "2b08ee990d00ab2ee129c5e039f7339963335a4d76f5bd22bfb4f896ae1cec0a"),
    PackFile(
        "opencv.whl",
        "https://files.pythonhosted.org/packages/26/d1/a52c8d8e1cecf86725930170dfba1c7c1f59674ac8f131e96583aa41433d/"
        "opencv_python_headless-5.1.0.95-cp37-abi3-win_amd64.whl",
        47789463, "2fd11ce2e88feb28869ad5762a31546ce0062e7c55c130c425ccd3918a19e4fa"),
)
# Written last: a folder without it is a download that was cut short
COMPLETE = "complete"


class LazyLibrary:
    """A library of the pack, imported on its first use, so that importing our modules never needs the pack."""

    def __init__(self, name: str) -> None:
        self._name = name

    def __getattr__(self, attribute: str):
        value = getattr(importlib.import_module(self._name), attribute)
        setattr(self, attribute, value)
        return value


class VisionPack:
    _lock = threading.Lock()

    @staticmethod
    def Folder() -> Path:
        return Path(FileHelperModule.FileHelper.dataDir) / "lib" / PACK

    @classmethod
    def ModelPath(cls) -> Path:
        return cls.Folder() / MODEL.name

    @classmethod
    def IsReady(cls) -> bool:
        return (cls.Folder() / COMPLETE).is_file()

    @classmethod
    def Ensure(cls, openUrl: OpenUrl = Open) -> None:
        """Downloads what is missing and makes the libraries importable. Blocking; raises OSError or ValueError."""
        with cls._lock:
            if not cls.IsReady():
                cls._Fetch(openUrl)
            folder = str(cls.Folder())
            # last, so a game that ships one of the libraries keeps its own
            if folder not in sys.path:
                sys.path.append(folder)
                importlib.invalidate_caches()

    @classmethod
    def _Fetch(cls, openUrl: OpenUrl) -> None:
        folder = cls.Folder()
        megabytes = sum(file.size for file in (MODEL, *WHEELS)) // 1_000_000
        Logger.Log(f"Downloading the vision pack ({megabytes} MB) to {folder}", LogLevel.INFO)
        # older packs, and what a cut download left of this one
        for old in folder.parent.glob(f"{PACK_PREFIX}*"):
            shutil.rmtree(old, ignore_errors=True)
        folder.mkdir(parents=True, exist_ok=True)
        for wheel in WHEELS:
            archive = folder / wheel.name
            Download(wheel.url, wheel.size, wheel.sha256, archive, openUrl)
            try:
                with zipfile.ZipFile(archive) as packed:
                    packed.extractall(folder)
            except zipfile.BadZipFile as error:
                raise ValueError(f"{wheel.name} cannot be unpacked: {error}") from error
            finally:
                archive.unlink(missing_ok=True)
        Download(MODEL.url, MODEL.size, MODEL.sha256, folder / MODEL.name, openUrl)
        (folder / COMPLETE).touch()
        Logger.Log("Vision pack ready", LogLevel.INFO)
