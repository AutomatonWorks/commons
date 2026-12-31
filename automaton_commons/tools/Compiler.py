"""Compiler: builds a game into one self-contained Windows exe with PyInstaller.

Run from the game repo's root, in its environment (PyInstaller is a dev dependency of the game):

    python -m automaton_commons.tools.Compiler              # .compiled\\<App.name>.exe, windowed, asks for admin
    python -m automaton_commons.tools.Compiler --console    # keeps a console window
    python -m automaton_commons.tools.Compiler --no-admin   # no UAC prompt at start
    python -m automaton_commons.tools.Compiler --no-prompt  # no run/open folder dialog after the build
    python -m automaton_commons.tools.Compiler --onefile    # PyInstaller's own exe, unpacked on every start

The exe unpacks itself on its first start and runs from those files afterwards (launcher/LauncherExe.py). It keeps its
data (conf, accounts, sav, logs) next to itself, like the AHK compiled build. The game comes from the pyproject's
only [project.scripts] entry ("package.Module:Function") and its name from the game's Constants.App.name.

The exe is for players: it carries only the code the game imports, never the dev tools, the test fixtures or the
libraries only those use.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import re
import sys
import tomllib
import traceback
from datetime import date
from fnmatch import fnmatch
from pathlib import Path

from automaton_commons.tools.AfterBuildDialog import OfferAfterBuild
from automaton_commons.tools.BuildConsole import CYAN, GREEN, RED, BuildTimer, Colored, ColorLogging
from automaton_commons.tools.BuildProgress import PREPARE_STEP, BuildProgress
from automaton_commons.tools.launcher import LauncherExe

SHARED_PACKAGES = ("automaton_commons", "automaton_gui", "yorha")
# Loaded by file path (automaton_gui.config.Inischema.FindSchema), so it must exist on disk inside the exe too
FILE_LOADED_MODULES = ("IniGenerator.py",)

# Modules the exe never runs; excluded so no import, conditional or not, drags them in.
# Our own dev-only code: this compiler, the key recorder and the shared pytest fixtures
DEV_MODULES = ("automaton_commons.tools", "automaton_gui.preview.Testing", "automaton_gui.preview.Fakes", "automaton_gui.FakeGame")
# Test and build libraries
DEV_LIBRARIES = ("pytest", "_pytest", "pluggy", "PyInstaller", "setuptools", "pkg_resources", "pip", "pygments")
# The exe is Windows-only and reads text with Windows.Media.Ocr; the rapidocr backend is for other systems.
# A game that lists one of them in its own dependencies still ships it (GI's fishing bot uses cv2).
NON_WINDOWS_MODULES = ("automaton_commons.libs.OcrRapid", "rapidocr", "onnxruntime", "cv2")
# Distributions whose import name is not the distribution name
DISTRIBUTION_MODULES = {"opencv-python": "cv2", "opencv-python-headless": "cv2"}
UNUSED_STDLIB = ("tkinter", "_tkinter")
# What the libraries of the downloaded VisionPack import: PyInstaller never sees them, so it cannot find this out
VISION_PACK_IMPORTS = ("numpy.core.multiarray", "numpy.typing", "argparse", "contextlib", "copy", "ctypes", "enum",
                       "importlib.metadata", "importlib.util", "linecache", "platform", "socket", "subprocess", "warnings",
                       "weakref")

# Qt files the widgets never load (paths inside the exe). KeyNames loads the qtbase_*.qm translations, so they stay.
UNUSED_QT_FILES = (
    # the software OpenGL fallback; the widgets never draw through OpenGL
    "PySide6/opengl32sw.dll", "PySide6/Qt6OpenGL.dll",
    # the virtual keyboard input plugin, which drags in Qt Quick and QML
    "PySide6/plugins/platforminputcontexts/*", "PySide6/Qt6VirtualKeyboard.dll", "PySide6/Qt6Quick.dll",
    "PySide6/Qt6Qml*.dll",
    # image formats the app never reads: it ships png, ico and svg, and bmp is built into Qt
    "PySide6/plugins/imageformats/qgif.dll", "PySide6/plugins/imageformats/qicns.dll",
    "PySide6/plugins/imageformats/qjpeg.dll", "PySide6/plugins/imageformats/qpdf.dll", "PySide6/Qt6Pdf.dll",
    "PySide6/plugins/imageformats/qtga.dll", "PySide6/plugins/imageformats/qtiff.dll",
    "PySide6/plugins/imageformats/qwbmp.dll", "PySide6/plugins/imageformats/qwebp.dll",
    # platforms other than the Windows desktop one, touch input, and TLS: QtNetwork only serves the local
    # single-instance socket
    "PySide6/plugins/platforms/qdirect2d.dll", "PySide6/plugins/platforms/qminimal.dll",
    "PySide6/plugins/platforms/qoffscreen.dll", "PySide6/plugins/generic/*", "PySide6/plugins/tls/*",
    "PySide6/plugins/networkinformation/*",
    # Qt's other catalogs: Qt Help and the qt_* bundles
    "PySide6/translations/qt_*",
    # left behind by the excluded tkinter
    "tcl*.dll", "tk*.dll", "_tcl_data/*", "_tk_data/*",
)

SPEC = """\
from automaton_commons.tools.Compiler import ShippedOnly

a = Analysis({scripts!r}, pathex={pathex!r}, datas={datas!r}, excludes={excludes!r},
             hiddenimports={hiddenImports!r})
a.binaries = ShippedOnly(a.binaries)
a.datas = ShippedOnly(a.datas)
pyz = PYZ(a.pure)
"""
SPEC_ONEFILE = """\
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name={name!r}, console={console!r}, uac_admin={uacAdmin!r},
          icon={icon!r}, version={version!r},
          # UPX, when installed, breaks Qt DLLs
          upx=False)
"""
SPEC_LAUNCHER = """\
from automaton_commons.tools.launcher.LauncherExe import BuildLauncher

BuildLauncher(a, pyz, name={name!r}, icon={icon!r}, version={version!r}, uacAdmin={uacAdmin!r}, target={target!r})
"""

COMPANY = "AutomatonWorks"
VERSION_INFO = """\
VSVersionInfo(
    ffi=FixedFileInfo(filevers=({numbers}), prodvers=({numbers})),
    kids=[
        StringFileInfo([StringTable('040904B0', [
            StringStruct('CompanyName', '{company}'),
            StringStruct('FileDescription', '{name}'),
            StringStruct('FileVersion', '{version}'),
            StringStruct('InternalName', '{name}'),
            StringStruct('LegalCopyright', 'Copyright (C) {year} {company}'),
            StringStruct('OriginalFilename', '{name}.exe'),
            StringStruct('ProductName', '{name}'),
            StringStruct('ProductVersion', '{version}'),
        ])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])]),
    ],
)
"""


def ShippedOnly(entries: list[tuple]) -> list[tuple]:
    """Drops the UNUSED_QT_FILES from an Analysis TOC; the spec calls it on the binaries and the datas."""
    return [entry for entry in entries
            if not any(fnmatch(entry[0].replace("\\", "/"), pattern) for pattern in UNUSED_QT_FILES)]


def _EntryPoint(root: Path) -> tuple[str, str, str]:
    scripts = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    if len(scripts) != 1:
        raise SystemExit("pyproject.toml needs exactly one [project.scripts] entry, the game's entry point")
    target = next(iter(scripts.values()))
    module, function = target.split(":")
    return module.split(".")[0], module, function


def Excludes(root: Path) -> list[str]:
    """The modules kept out of the exe: NON_WINDOWS_MODULES minus the ones the game's pyproject depends on."""
    dependencies = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    names = [re.split(r"[\s<>=!~;\[]", dependency, maxsplit=1)[0].lower() for dependency in dependencies]
    gameModules = {DISTRIBUTION_MODULES.get(name, name.replace("-", "_")) for name in names}
    nonWindows = [module for module in NON_WINDOWS_MODULES if module not in gameModules]
    return [*DEV_MODULES, *DEV_LIBRARIES, *nonWindows, *UNUSED_STDLIB]


def _PackageDir(package: str) -> Path:
    spec = importlib.util.find_spec(package)
    if (spec is None) or (not spec.submodule_search_locations):
        raise SystemExit(f"{package} is not installed in this environment")
    return Path(next(iter(spec.submodule_search_locations)))


def _IsDevModule(relative: Path) -> bool:
    module = ".".join(relative.with_suffix("").parts)
    return any((module == dev) or module.startswith(f"{dev}.") for dev in DEV_MODULES)


# Excluding a module only stops its import: a dev package's files would still ship as data
def _DataFiles(packages: list[str]) -> list[tuple[str, str]]:
    datas = []
    for package in packages:
        packageDir = _PackageDir(package)
        for path in packageDir.rglob("*"):
            relative = path.relative_to(packageDir.parent)
            shipped = (path.suffix != ".py") or (path.name in FILE_LOADED_MODULES)
            if path.is_file() and shipped and ("__pycache__" not in relative.parts) and (not _IsDevModule(relative)):
                datas.append((str(path), relative.parent.as_posix()))
    return datas


def _VersionFile(root: Path, build: Path, game: dict) -> Path:
    version = (root / game["package"] / "VERSION").read_text(encoding="utf-8").strip()
    numbers = [int(part) for part in version.split(".")[:4] if part.isdigit()]
    numbers += [0] * (4 - len(numbers))
    path = build / "version_info.txt"
    path.write_text(VERSION_INFO.format(numbers=", ".join(str(n) for n in numbers), company=COMPANY,
                                        name=game["name"], version=version, year=date.today().year), encoding="utf-8")
    return path


def _BuildDir(options: argparse.Namespace, root: Path) -> Path:
    return root / "build" / ("compiler" if options.onefile else "launcher")


def _ExePath(root: Path, name: str) -> Path:
    return root / ".compiled" / f"{name}.exe"


def _WriteSpec(options: argparse.Namespace, root: Path, game: dict) -> Path:
    build = _BuildDir(options, root)
    build.mkdir(parents=True, exist_ok=True)
    packages = [game["package"], *SHARED_PACKAGES]
    launcher = build / f"{game['name']}.py"
    launcher.write_text(f"from {game['module']} import {game['function']}\n\nraise SystemExit({game['function']}())\n",
                        encoding="utf-8")
    spec = build / f"{game['name']}.spec"
    template = SPEC + (SPEC_ONEFILE if options.onefile else SPEC_LAUNCHER)
    spec.write_text(template.format(
        scripts=[str(launcher)], pathex=[], datas=_DataFiles(packages),
        excludes=Excludes(root), hiddenImports=list(VISION_PACK_IMPORTS),
        name=game["name"], console=options.console, uacAdmin=(not options.noAdmin),
        icon=str(_PackageDir(game["package"]) / ".img" / "game.ico"),
        version=str(_VersionFile(root, build, game)), target=str(_ExePath(root, game["name"])),
    ), encoding="utf-8")
    return spec


def _Build(options: argparse.Namespace, root: Path, timer: BuildTimer) -> str:
    """Builds the exe and returns the game's name; PyInstaller prints only its steps, warnings and errors."""
    package, module, function = _EntryPoint(root)
    name = importlib.import_module(f"{package}.Constants").App.name
    game = {"package": package, "module": module, "function": function, "name": name}
    print(Colored(f"Building {name}...", CYAN), flush=True)
    from PyInstaller.__main__ import run
    from PyInstaller.log import FORMAT

    ColorLogging(FORMAT)
    progress = BuildProgress(timer)
    progress.Attach()
    progress.Next(PREPARE_STEP)
    spec = _WriteSpec(options, root, game)
    if not options.onefile:
        LauncherExe.StartCompile(_BuildDir(options, root), name, options.console)
    run([str(spec), "--noconfirm", "--clean",
         "--distpath", str(root / ".compiled"), "--workpath", str(_BuildDir(options, root) / "work")])
    return name


def Main() -> int:
    parser = argparse.ArgumentParser(description="Build the game in this folder into one Windows exe.")
    parser.add_argument("--console", action="store_true", help="keep a console window")
    parser.add_argument("--no-admin", dest="noAdmin", action="store_true", help="do not ask for admin at start")
    parser.add_argument("--no-prompt", dest="noPrompt", action="store_true",
                        help="do not offer to run the exe or open its folder after the build")
    parser.add_argument("--onefile", action="store_true",
                        help="PyInstaller's own single exe, which unpacks itself on every start")
    options = parser.parse_args()
    root = Path.cwd()
    timer = BuildTimer()
    try:
        name = _Build(options, root, timer)
    except Exception:
        traceback.print_exc()
        print(Colored(f"Build FAILED after {timer.Elapsed()}", RED))
        return 1
    except SystemExit as failure:
        if failure.code not in (None, 0):
            print(Colored(f"Build FAILED after {timer.Elapsed()}: {failure.code}", RED))
            return 1
        raise
    exe = _ExePath(root, name)
    duration = timer.Elapsed()
    print(Colored(f"Build succeeded in {duration}: {exe}", GREEN))
    if not options.noPrompt:
        OfferAfterBuild(name, exe, root / f"{name}.conf", duration)
    return 0


if __name__ == "__main__":
    sys.exit(Main())
