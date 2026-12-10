from automaton_commons.tools.Compiler import Excludes, _DataFiles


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


def test_DevModulesShipNoDataFiles():
    shipped = [target for _source, target in _DataFiles(["automaton_gui"])]
    assert shipped
    assert not any(target.startswith("automaton_gui/FakeGame") for target in shipped)
    assert all(target.startswith("automaton_gui") for target in shipped)
