import ast
import sys
from argparse import Namespace

import pytest

from automaton_commons.tools import Compiler
from automaton_commons.tools.Compiler import (
    SHARED_PACKAGES,
    Excludes,
    _DataFiles,
    _PackageDir,
)
from automaton_commons.tools.launcher import LauncherExe


def _Game(tmp_path, dependencies: str):
    (tmp_path / "pyproject.toml").write_text(f"[project]\ndependencies = [{dependencies}]\n", encoding="utf-8")
    return tmp_path


def test_AGameWithoutOpencvLeavesCv2OutOfTheExe(tmp_path):
    excludes = Excludes(_Game(tmp_path, '"automaton-commons>=2.16.0", "numpy>=2.0"'))
    assert "cv2" in excludes
    assert "rapidocr" in excludes


def test_AGameThatDependsOnOpencvShipsCv2(tmp_path):
    excludes = Excludes(_Game(tmp_path, '"numpy>=2.0", "opencv-python-headless>=4.10"'))
    assert "cv2" not in excludes
    assert "rapidocr" in excludes
    assert "pytest" in excludes


def _ImportedModules(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


def test_SharedCodeImportsNoLibraryTheExeLeavesOut(tmp_path):
    excludes = Excludes(_Game(tmp_path, '"automaton-commons>=2.16.0"'))
    libraries = {module for module in excludes if module.split(".")[0] not in SHARED_PACKAGES}
    missing = []
    for package in SHARED_PACKAGES:
        packageDir = _PackageDir(package)
        for path in packageDir.rglob("*.py"):
            module = ".".join(path.relative_to(packageDir.parent).with_suffix("").parts)
            if any((module == left) or module.startswith(f"{left}.") for left in excludes):
                continue
            missing += [(module, name) for name in _ImportedModules(path) if name.split(".")[0] in libraries]
    assert missing == []


def test_DevModulesShipNoDataFiles():
    shipped = [target for _source, target in _DataFiles(["automaton_gui"])]
    assert shipped
    assert not any(target.startswith("automaton_gui/FakeGame") for target in shipped)
    assert all(target.startswith("automaton_gui") for target in shipped)


GAME = {"package": "automaton_gui", "module": "automaton_gui.App", "function": "BuildApp", "name": "Game"}


def _Spec(tmp_path, monkeypatch, onefile: bool) -> str:
    monkeypatch.setattr(Compiler, "_DataFiles", lambda packages: [])
    monkeypatch.setattr(Compiler, "_VersionFile", lambda root, build, game: build / "version_info.txt")
    options = Namespace(onefile=onefile, console=False, noAdmin=False)
    return Compiler._WriteSpec(options, _Game(tmp_path, ""), GAME).read_text(encoding="utf-8")


def test_OnefileUsesPyInstallersOwnExe(tmp_path, monkeypatch):
    spec = _Spec(tmp_path, monkeypatch, onefile=True)
    assert "exe = EXE(" in spec
    assert "BuildLauncher" not in spec


def test_TheDefaultBuildUsesTheLauncher(tmp_path, monkeypatch):
    spec = _Spec(tmp_path, monkeypatch, onefile=False)
    assert "exe = EXE(" not in spec
    assert f"target={str(tmp_path / '.compiled' / 'Game.exe')!r}" in spec


@pytest.mark.parametrize("arguments", [[], ["--onefile"]])
def test_TheDialogAfterTheBuildOffersTheExeThatWasBuilt(tmp_path, monkeypatch, arguments):
    offered, modes = [], []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["Compiler", *arguments])
    monkeypatch.setattr(Compiler, "_Build", lambda options, root, timer: modes.append(options.onefile) or "Game")
    monkeypatch.setattr(Compiler, "OfferAfterBuild", lambda name, exe, conf, duration: offered.append(exe))
    assert Compiler.Main() == 0
    assert offered == [tmp_path / ".compiled" / "Game.exe"]
    assert modes == [bool(arguments)]


def test_NoPromptSkipsTheDialog(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["Compiler", "--no-prompt"])
    monkeypatch.setattr(Compiler, "_Build", lambda options, root, timer: "Game")
    monkeypatch.setattr(Compiler, "OfferAfterBuild", lambda *arguments: pytest.fail("the dialog was offered"))
    assert Compiler.Main() == 0


def test_PublishingReplacesThePreviousExe(tmp_path):
    unfinished, exe = tmp_path / "work.exe", tmp_path / ".compiled" / "Game.exe"
    exe.parent.mkdir()
    exe.write_text("old")
    unfinished.write_text("new")
    LauncherExe._Publish(unfinished, exe)
    assert exe.read_text() == "new"
    assert not unfinished.exists()


def test_UvInstalledWithPipIsFoundThroughItsPython(monkeypatch):
    monkeypatch.setattr(LauncherExe.shutil, "which", lambda tool: "C:/py/python.exe" if (tool == "python") else None)
    monkeypatch.setattr(LauncherExe.subprocess, "run", lambda command, **options: Namespace(returncode=0))
    assert LauncherExe._Uv() == ["C:/py/python.exe", "-m", "uv"]
