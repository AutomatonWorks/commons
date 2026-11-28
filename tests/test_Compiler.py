from automaton_commons.tools.Compiler import Excludes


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
