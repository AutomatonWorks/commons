"""Compiler: builds a game into one self-contained Windows exe with PyInstaller.

Run from the game repo's root, in its environment (PyInstaller is a dev dependency of the game):

    python -m automaton_commons.tools.Compiler              # .compiled\\<App.name>.exe, windowed, asks for admin
    python -m automaton_commons.tools.Compiler --console    # keeps a console window
    python -m automaton_commons.tools.Compiler --no-admin   # no UAC prompt at start

The exe unpacks itself to a temporary folder on every start and keeps its data (conf, accounts, sav, logs) next to
itself, like the AHK compiled build. The game comes from the pyproject's only [project.scripts] entry
("package.Module:Function") and its name from the game's Constants.App.name.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import shutil
import sys
import tomllib
from datetime import date
from pathlib import Path

SHARED_PACKAGES = ("automaton_commons", "automaton_gui", "yorha")
# Loaded by file path (automaton_gui.Inischema.FindSchema), so it must exist on disk inside the exe too
FILE_LOADED_MODULES = ("IniGenerator.py",)
THIRD_PARTY_DATA = ("rapidocr",)
# Pulled in by dependencies but never used by the automatons
EXCLUDED_MODULES = ("tkinter",)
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


def _EntryPoint(root: Path) -> tuple[str, str, str]:
    scripts = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    if len(scripts) != 1:
        raise SystemExit("pyproject.toml needs exactly one [project.scripts] entry, the game's entry point")
    target = next(iter(scripts.values()))
    module, function = target.split(":")
    return module.split(".")[0], module, function


def _PackageDir(package: str) -> Path:
    spec = importlib.util.find_spec(package)
    if (spec is None) or (not spec.submodule_search_locations):
        raise SystemExit(f"{package} is not installed in this environment")
    return Path(next(iter(spec.submodule_search_locations)))


def _Stage(packages: list[str], staging: Path) -> None:
    """Copies each package under its import name: PyInstaller cannot follow the editable installs' import hook."""
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    for package in packages:
        shutil.copytree(_PackageDir(package), staging / package,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _DataFiles(staging: Path, packages: list[str]) -> list[str]:
    arguments = []
    for package in packages:
        for path in (staging / package).rglob("*"):
            if path.is_file() and ((path.suffix != ".py") or (path.name in FILE_LOADED_MODULES)):
                target = path.parent.relative_to(staging).as_posix()
                arguments += ["--add-data", f"{path}{os.pathsep}{target}"]
    return arguments


def _HiddenImports(staging: Path, packages: list[str]) -> list[str]:
    """Every module of the packages, since some are only reached through lazy imports."""
    arguments = []
    for package in packages:
        for path in (staging / package).rglob("*.py"):
            parts = path.relative_to(staging).with_suffix("").parts
            if parts[-1] == "__init__":
                parts = parts[:-1]
            arguments += ["--hidden-import", ".".join(parts)]
    return arguments


def _VersionFile(root: Path, build: Path, name: str) -> Path:
    version = (root / "src" / "VERSION").read_text(encoding="utf-8").strip()
    numbers = [int(part) for part in version.split(".")[:4] if part.isdigit()]
    numbers += [0] * (4 - len(numbers))
    path = build / "version_info.txt"
    path.write_text(VERSION_INFO.format(numbers=", ".join(str(n) for n in numbers), company=COMPANY, name=name,
                                        version=version, year=date.today().year), encoding="utf-8")
    return path


def _Arguments(options: argparse.Namespace, root: Path, game: dict) -> list[str]:
    build = root / "build" / "compiler"
    staging = build / "staging"
    packages = [game["package"], *SHARED_PACKAGES]
    _Stage(packages, staging)
    launcher = build / f"{game['name']}.py"
    launcher.write_text(f"from {game['module']} import {game['function']}\n\nraise SystemExit({game['function']}())\n",
                        encoding="utf-8")
    arguments = [
        str(launcher), "--name", game["name"], "--onefile", "--noconfirm", "--clean",
        # UPX, when installed, breaks Qt and onnxruntime DLLs
        "--noupx",
        "--console" if options.console else "--windowed",
        "--icon", str(staging / game["package"] / ".img" / "game.ico"),
        "--version-file", str(_VersionFile(root, build, game["name"])),
        "--paths", str(staging),
        "--distpath", str(root / ".compiled"), "--workpath", str(build / "work"), "--specpath", str(build),
    ]
    if not options.noAdmin:
        arguments.append("--uac-admin")
    for package in THIRD_PARTY_DATA:
        arguments += ["--collect-data", package]
    for module in EXCLUDED_MODULES:
        arguments += ["--exclude-module", module]
    return arguments + _DataFiles(staging, packages) + _HiddenImports(staging, packages)


def Main() -> int:
    parser = argparse.ArgumentParser(description="Build the game in this folder into one Windows exe.")
    parser.add_argument("--console", action="store_true", help="keep a console window")
    parser.add_argument("--no-admin", dest="noAdmin", action="store_true", help="do not ask for admin at start")
    options = parser.parse_args()
    root = Path.cwd()
    package, module, function = _EntryPoint(root)
    name = importlib.import_module(f"{package}.Constants").App.name
    game = {"package": package, "module": module, "function": function, "name": name}
    from PyInstaller.__main__ import run

    run(_Arguments(options, root, game))
    print(f"Built {root / '.compiled' / (name + '.exe')}")
    return 0


if __name__ == "__main__":
    sys.exit(Main())
