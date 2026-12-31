import logging

from automaton_commons.tools.BuildConsole import BuildTimer
from automaton_commons.tools.BuildProgress import PREPARE_STEP, BuildProgress, ProgressLine


def _Record(level: int, message: str) -> logging.LogRecord:
    return logging.LogRecord("PyInstaller", level, __file__, 1, message, None, None)


def test_BarMatchesTheDisplayedStepAndFillsOnTheLastOne():
    for step, filled in enumerate((2, 5, 7, 10, 12, 15, 17, 20), start=1):
        line = ProgressLine(step, 8, "Building", "1s")
        assert f"[{'#' * filled}{'-' * (20 - filled)}]" in line
        assert f"{step}/8" in line


def test_InfoLinesAreHiddenAndStepMarkersAdvanceTheProgress(capsys):
    progress = BuildProgress(BuildTimer())
    progress.Next(PREPARE_STEP)
    assert not progress.filter(_Record(logging.INFO, "Initializing module dependency graph..."))
    assert not progress.filter(_Record(logging.INFO, "Processing standard module hook 'hook-encodings.py'"))
    output = capsys.readouterr().out
    assert "1/8 Preparing the sources" in output
    assert "2/8 Analyzing the standard library" in output
    assert "3/8" not in output


def test_WarningsAndErrorsStillReachTheTerminal():
    progress = BuildProgress(BuildTimer())
    assert progress.filter(_Record(logging.WARNING, "Hidden import not found"))
    assert progress.filter(_Record(logging.ERROR, "Build failed"))


def test_StepsOnlyAdvanceInBuildOrder(capsys):
    progress = BuildProgress(BuildTimer())
    progress.Next(PREPARE_STEP)
    progress.filter(_Record(logging.INFO, "Building PYZ (ZlibArchive) out.pyz"))
    assert "Packing" not in capsys.readouterr().out
