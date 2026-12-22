import ast

from automaton_commons.tools.Compiler import (
    SHARED_PACKAGES,
    Excludes,
    _DataFiles,
    _PackageDir,
)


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
