import logging

from automaton_commons.tools.BuildConsole import BuildTimer
from automaton_commons.tools.BuildProgress import PREPARE_STEP, BuildProgress


def _Record(level: int, message: str) -> logging.LogRecord:
    return logging.LogRecord("PyInstaller", level, __file__, 1, message, None, None)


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
